"""1단계 분석실: 숙소 URL 메타/이미지 추출 + 봇 차단 감지 + 업로드/샘플 사진 등록."""
from __future__ import annotations

import asyncio
import io
import ipaddress
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image, ImageOps

from . import config
from .ffmpeg_utils import FFmpegRunError, probe_media, run_ffmpeg
from .store import new_id

MAX_IMAGES = 9
MAX_IMAGE_BYTES = 15 * 1024 * 1024

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
}

# 쿠팡 트래블처럼 외부 자동 접속을 막거나 앱/로그인에서만 사진이 보이는 곳
KNOWN_BLOCK_HOSTS = (
    "coupang.com", "coupangtravel.com", "booking.com", "agoda.com", "trip.com", "airbnb.com",
    "airbnb.co.kr", "yanolja.com", "goodchoice.kr", "hotelscombined.com", "expedia.com",
    "hotels.com", "interpark.com", "nol.com", "yeogi.com", "microsite.trip.com",
)

STRONG_BLOCK_PATTERNS = (
    "access denied", "you don't have permission to access", "cf-challenge", "challenge-platform",
    "verify you are human", "just a moment...", "attention required!", "robot check", "are you a robot",
    "비정상적인 접근", "로봇이 아닙니다", "자동입력 방지", "px-captcha", "perimeterx",
)
# 페이지가 매우 얇을 때만(캡차/보안 페이지) 차단으로 판단하는 약한 신호 — 정상 페이지 본문에
# 'captcha' 같은 단어가 들어가는 경우(예: 위키백과 스크립트 설정)를 오탐하지 않기 위해 분리
WEAK_BLOCK_PATTERNS = (
    "captcha", "자동화된 요청", "보안 확인", "접근이 제한", "incapsula", "akamai bot manager",
    "ddos protection",
)

TAG_KEYWORDS = {
    "물": ["pool", "수영", "수영장", "인피니티", "infinity", "자쿠지", "jacuzzi", "스파", "spa", "온천",
           "욕조", "bathtub", "bath", "ocean", "sea", "바다", "해변", "beach", "sunset", "노을", "일몰",
           "물놀이", "워터", "wave", "파도", "리조트풀"],
    "객실": ["room", "객실", "bed", "침대", "bedroom", "침실", "living", "거실", "interior", "인테리어",
             "suite", "스위트", "객실내", "숙소내부", "호텔룸"],
    "시그니처": ["breakfast", "조식", "brunch", "브런치", "terrace", "테라스", "view", "뷰", "bbq", "바베큐",
                 "바비큐", "dinner", "디너", "night", "야경", "밤", "rooftop", "루프탑", "카페", "스팟",
                 "photo", "포토", "감성"],
}

TAG_ORDER = ["물", "객실", "시그니처"]
DEFAULT_CAMERAS = ["zoom_in", "pan_lr", "zoom_out", "drone_up"]
CAMERA_IDS = {"zoom_in", "zoom_out", "pan_lr", "drone_up"}
EFFECT_IDS = {"none", "mist", "sparkle"}

FILENAME_TAG_HINTS = [
    ("01_pool", "물", "pan_lr", "none"),
    ("02_room", "객실", "zoom_in", "none"),
    ("03_living", "객실", "pan_lr", "none"),
    ("04_couple", "시그니처", "zoom_out", "none"),
    ("05_jacuzzi", "물", "zoom_in", "mist"),
    ("06_bathtub", "객실", "zoom_out", "none"),
    ("07_breakfast", "시그니처", "pan_lr", "none"),
    ("08_pool_night", "물", "drone_up", "sparkle"),
]

# v1.2.0 컷 장면 태그 기본값 추론 — 파일명에 명확한 단서가 있을 때만 붙인다
# (엉뚱한 '오션뷰/조식' 단어를 파일명만으로 억지로 붙이지 않는다)
SCENE_INFER_RULES: list[tuple[tuple[str, ...], str]] = [
    (("indoor_pool", "indoor-pool", "heated", "실내풀", "실내온수", "온수풀", "온천"), "실내 온수풀"),
    (("jacuzzi", "spa", "자쿠지", "스파"), "자쿠지/스파"),
    (("breakfast", "brunch", "조식", "brunch", "테라스", "terrace"), "테라스/조식"),
    (("exterior", "facade", "building", "외관", "야경", "rooftop", "루프탑"), "외관/야경"),
    (("pool", "수영", "수영장", "infinity", "인피니티"), "야외 수영장"),
    (("oceanview", "ocean_view", "ocean", "seaview", "sea_view", "view", "오션", "바다", "전망", "시티뷰", "cityview"), "오션뷰/전망"),
    (("room", "bed", "bedroom", "living", "suite", "bath", "bathtub", "객실", "침실", "거실", "욕조", "호텔룸"), "객실/침실"),
]
# 파일명에서 바로 읽히는 컷 한 줄 메모(명확한 토큰만; 일반 파일명 IMG_1234.jpg 는 빈 값)
HINT_INFER_RULES: list[tuple[tuple[str, ...], str]] = [
    (("indoor_pool", "indoor-pool", "실내풀", "온수풀", "고래", "whale"), "실내 온수풀"),
    (("pool_night", "night_pool", "야간수영", "야간풀"), "야간 수영장"),
    (("pool_sunset", "sunset_pool", "노을풀"), "노을 인피니티풀"),
    (("pool", "수영", "수영장"), "수영장"),
    (("jacuzzi", "자쿠지"), "자쿠지"),
    (("bathtub", "욕조"), "오션뷰 욕조"),
    (("breakfast", "brunch", "조식"), "테라스 조식"),
    (("room_oceanview", "oceanview", "오션뷰"), "오션뷰 객실"),
    (("room", "bedroom", "bed", "객실", "침실"), "객실"),
    (("living", "거실"), "거실"),
    (("terrace", "테라스"), "테라스"),
    (("rooftop", "루프탑"), "루프탑"),
    (("couple", "커플"), ""),
    (("exterior", "외관"), "외관"),
]
# 샘플 이미지 8장 — filename prefix → (장면 태그, 컷 한 줄 메모)
SAMPLE_SCENE_HINTS: dict[str, tuple[str, str]] = {
    "01_pool_sunset": ("야외 수영장", "노을 인피니티풀"),
    "02_room_oceanview": ("객실/침실", "오션뷰 침실"),
    "03_living_pool": ("객실/침실", "풀과 이어진 거실"),
    "04_couple_sunset": ("오션뷰/전망", "노을 지는 테라스"),
    "05_jacuzzi_dusk": ("자쿠지/스파", "노천 자쿠지"),
    "06_bathtub_view": ("객실/침실", "오션뷰 욕조"),
    "07_breakfast_terrace": ("테라스/조식", "테라스 조식"),
    "08_pool_night": ("야외 수영장", "야간 수영장"),
}


def infer_scene_type(name: str) -> str:
    low = (name or "").lower()
    for kws, scene in SCENE_INFER_RULES:
        if any(k in low for k in kws):
            return scene
    return "기타"


def infer_caption_hint(name: str) -> str:
    low = (name or "").lower()
    for kws, hint in HINT_INFER_RULES:
        if any(k in low for k in kws):
            return hint
    return ""


SAMPLE_TITLE = "여수 오션뷰 풀빌라 (샘플)"
SAMPLE_DESCRIPTION = "바다가 정면으로 보이는 인피니티 풀빌라 — 프라이빗 수영장, 야외 자쿠지, 조식 포함"
SAMPLE_MEMO = (
    "여수 바다가 정면으로 보이는 인피니티 풀빌라. 2층 독채 구조에 프라이빗 수영장, 야외 자쿠지, 조식 포함. "
    "서울에서 KTX 3시간. 성수기 주말 1박 35만원대. 커플·가족 여행 추천."
)


class AnalyzeError(RuntimeError):
    pass


def guess_tag(text: str) -> str:
    low = (text or "").lower()
    # 객실 키워드를 먼저 본다 (예: 'room_oceanview' → 객실)
    for tag in ("객실", "물", "시그니처"):
        for kw in TAG_KEYWORDS[tag]:
            if kw in low:
                return tag
    return "기타"


def next_tag_by_pattern(index: int) -> str:
    pattern = ["물", "물", "물", "객실", "객실", "시그니처", "시그니처"]
    return pattern[index % len(pattern)]


def make_photo(file_rel: str, name: str, *, tag: str = "기타", order: int = 1, selected: bool = False,
               camera: str | None = None, effect: str = "none", people: bool = False,
               duration: float = config.SAMPLE_DURATION, added_by: str = "upload",
               kind: str = "image", thumb: str = "", scene_type: str | None = None,
               caption_hint: str | None = None, clip_engine: str = "",
               src_duration: float | None = None) -> dict[str, Any]:
    scene = scene_type if scene_type in config.SCENE_TYPES else infer_scene_type(name)
    hint = caption_hint if caption_hint is not None else infer_caption_hint(name)
    ph: dict[str, Any] = {
        "id": new_id(8),
        "file": file_rel,
        "name": name,
        "kind": "video" if kind == "video" else "image",
        "thumb": thumb,
        "tag": tag,
        "selected": selected,
        "order": order,
        "camera": camera or DEFAULT_CAMERAS[(max(order, 1) - 1) % len(DEFAULT_CAMERAS)],
        "effect": effect if effect in EFFECT_IDS else "none",
        "people": bool(people),
        "excluded": False,
        "duration": float(min(max(duration, config.MIN_CUT_DURATION), config.MAX_CUT_DURATION)),
        "added_by": added_by,
        "scene_type": scene,
        "caption_hint": re.sub(r"\s+", " ", str(hint or "")).strip()[:40],
        "clip_engine": clip_engine if clip_engine in config.CLIP_ENGINES else "",
    }
    if src_duration is not None:
        ph["src_duration"] = round(float(src_duration), 3)
    return ph


def _clean_filename(name: str) -> str:
    name = Path(name or "photo").name
    name = re.sub(r"[^A-Za-z0-9가-힣._-]+", "_", name).strip("._") or "photo"
    return name[:60]


def save_image_bytes(data: bytes, project_dir: Path, orig_name: str = "photo.jpg") -> tuple[str, str]:
    """이미지 검증 후 RGB JPEG 로 정규화해 source/ 에 저장. (상대경로, 원본이름)"""
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as exc:  # noqa: BLE001
        raise AnalyzeError(f"이미지 파일을 읽을 수 없습니다: {exc}") from exc
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        rgba = im.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    # 너무 큰 이미지는 2160px 폭 기준으로 축소 (4K 원본은 9:16 쇼츠에 과함)
    if im.width > 2400 or im.height > 2400:
        im.thumbnail((2160, 3840), Image.LANCZOS)
    rel = f"source/{new_id(10)}.jpg"
    out = project_dir / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=92, optimize=True)
    return rel, _clean_filename(orig_name)


def _is_private_host(host: str) -> bool:
    if not host:
        return True
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return True
    return False


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise AnalyzeError("숙소 URL을 입력해 주세요.")
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AnalyzeError("올바른 http/https 주소가 아닙니다.")
    if _is_private_host(parsed.hostname or ""):
        raise AnalyzeError("로컬/사설 네트워크 주소는 분석할 수 없습니다.")
    return url


def _extract_image_candidates(soup: BeautifulSoup, base_url: str) -> list[str]:
    urls: list[str] = []

    def add(u: str | None) -> None:
        if not u:
            return
        u = u.strip().strip('"').strip("'")
        if not u or u.startswith("data:") or u.lower().endswith(".svg"):
            return
        full = urljoin(base_url, u)
        if not re.match(r"^https?://", full, re.I):
            return
        low = full.lower()
        if any(x in low for x in ("logo", "icon", "sprite", "favicon", "pixel", "tracking", "kakao", "facebook",
                                  "sns_", "btn_", "button", "banner_ad", "advert", "1x1", "blank.gif")):
            return
        if full not in urls:
            urls.append(full)

    for meta in soup.find_all("meta"):
        prop = (meta.get("property") or meta.get("name") or "").lower()
        if prop in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"):
            add(meta.get("content"))
    for link in soup.find_all("link", rel=True):
        rel = " ".join(link.get("rel") or []).lower()
        if "image_src" in rel:
            add(link.get("href"))
    for img in soup.find_all("img"):
        for attr in ("src", "data-src", "data-lazy-src", "data-original", "data-url"):
            add(img.get(attr))
        srcset = img.get("srcset") or img.get("data-srcset")
        if srcset:
            best = None
            best_w = -1
            for part in srcset.split(","):
                bits = part.strip().split()
                if not bits:
                    continue
                w = 0
                if len(bits) > 1 and bits[1].endswith("w") and bits[1][:-1].isdigit():
                    w = int(bits[1][:-1])
                if w >= best_w:
                    best, best_w = bits[0], w
            add(best)
    return urls[:40]


def detect_block(status: int, text: str, host: str) -> str | None:
    raw = text or ""
    low = raw.lower()[:60000]
    if status in (401, 403, 429, 451, 503):
        return f"사이트가 자동 접속을 거부했습니다 (HTTP {status})."
    for pat in STRONG_BLOCK_PATTERNS:
        if pat in low:
            return "사이트가 봇/자동 수집을 차단하고 있습니다 (보안 확인·캡차 페이지)."
    if len(raw) < 120_000:
        for pat in WEAK_BLOCK_PATTERNS:
            if pat in low:
                return "사이트가 봇/자동 수집을 차단하고 있습니다 (보안 확인·캡차 페이지)."
    host = host.lower()
    if any(host == h or host.endswith("." + h) for h in KNOWN_BLOCK_HOSTS):
        return "이 사이트는 외부 자동 접속을 차단하거나 앱·로그인에서만 사진을 볼 수 있습니다."
    return None


async def _download_candidate(client: httpx.AsyncClient, url: str) -> bytes | None:
    try:
        async with client.stream("GET", url, headers={**BROWSER_HEADERS, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
                                                     "Referer": url}, timeout=12) as r:
            if r.status_code != 200:
                return None
            ctype = (r.headers.get("content-type") or "").lower()
            if ctype and not ctype.startswith("image/"):
                return None
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf.extend(chunk)
                if len(buf) > MAX_IMAGE_BYTES:
                    return None
            return bytes(buf)
    except (httpx.HTTPError, OSError):
        return None


def _valid_image_size(data: bytes) -> tuple[int, int] | None:
    try:
        im = Image.open(io.BytesIO(data))
        w, h = im.size
        if min(w, h) < 280:
            return None
        return w, h
    except Exception:  # noqa: BLE001
        return None


async def analyze_url(url: str, memo: str, project_dir: Path, max_images: int = MAX_IMAGES) -> dict[str, Any]:
    """URL 페이지를 분석한다.

    반환: {status: ok|blocked|empty|error, url, site_name, title, description, message, photos: [photo dict]}
    """
    url = normalize_url(url)
    # v1 주소 -> v2 로 리다이렉트되는 사이트가 있어 /v2/ 로 보정
    result: dict[str, Any] = {
        "status": "ok", "url": url, "site_name": "", "title": "", "description": "",
        "blocked": False, "message": "", "photos": [],
    }
    host = (urlparse(url).hostname or "").lower()
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=15, headers=BROWSER_HEADERS, verify=False) as client:
            try:
                resp = await client.get(url)
            except httpx.TimeoutException:
                result.update(status="blocked", blocked=True,
                              message="응답이 없습니다(시간 초과). 사이트가 자동 접속을 막고 있을 수 있어요.")
                return result
            except httpx.HTTPError as exc:
                result.update(status="error", message=f"페이지에 접속하지 못했습니다: {exc}")
                return result

            final_url = str(resp.url)
            result["url"] = final_url
            text = resp.text or ""
            block = detect_block(resp.status_code, text, host)
            soup = BeautifulSoup(text, "html.parser")

            def meta(prop: str) -> str:
                tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
                return (tag.get("content") or "").strip() if tag else ""

            result["site_name"] = meta("og:site_name") or host
            result["title"] = (meta("og:title") or (soup.title.string.strip() if soup.title and soup.title.string else "")
                               or result["site_name"])
            result["description"] = meta("og:description") or meta("description")

            candidates = _extract_image_candidates(soup, final_url)
            photos: list[dict[str, Any]] = []
            if not block:
                sem = asyncio.Semaphore(4)

                async def fetch(u: str) -> bytes | None:
                    async with sem:
                        return await _download_candidate(client, u)

                # 후보를 앞에서부터(og:image 우선) 받아 유효한 것만 최대 9장
                idx = 0
                while idx < len(candidates) and len(photos) < max_images:
                    batch = candidates[idx: idx + 6]
                    idx += 6
                    datas = await asyncio.gather(*(fetch(u) for u in batch))
                    for u, data in zip(batch, datas):
                        if not data or len(photos) >= max_images:
                            continue
                        if not _valid_image_size(data):
                            continue
                        alt = ""
                        # alt 텍스트 매칭 (후보 url 로 태그 추정)
                        try:
                            rel, name = save_image_bytes(data, project_dir, Path(urlparse(u).path).name or "photo.jpg")
                        except AnalyzeError:
                            continue
                        tag = guess_tag(alt + " " + u + " " + name)
                        if tag == "기타":
                            tag = next_tag_by_pattern(len(photos))
                        order = len(photos) + 1
                        photos.append(make_photo(rel, name, tag=tag, order=order, selected=len(photos) < 9,
                                                 added_by="url"))

            result["photos"] = photos
            if block:
                result.update(
                    status="blocked", blocked=True,
                    message=(
                        f"{block} 아래에 숙소 사진을 직접 드래그앤드롭하거나, [샘플 여수 오션뷰 풀빌라로 바로 테스트]로 "
                        "흐름을 바로 체험해 보세요. 숙소 특징 메모를 함께 적으면 대본 품질이 올라갑니다."
                    ),
                )
            elif not photos:
                result.update(
                    status="empty",
                    message="페이지에서 내려받을 수 있는 사진을 찾지 못했습니다(자바스크립트 전용 페이지일 수 있음). "
                            "사진을 직접 업로드하고 숙소 특징을 메모해 주세요.",
                )
            elif not result["title"]:
                result["title"] = host
            return result
    except AnalyzeError:
        raise
    except Exception as exc:  # noqa: BLE001
        result.update(status="error", message=f"분석 중 오류가 발생했습니다: {exc}")
        return result


def is_video_filename(filename: str) -> bool:
    return Path(filename or "").suffix.lower() in config.VIDEO_EXTENSIONS


def upload_photo(filename: str, data: bytes, project_dir: Path, order: int) -> dict[str, Any]:
    if not data:
        raise AnalyzeError("빈 파일입니다.")
    if len(data) > 30 * 1024 * 1024:
        raise AnalyzeError("사진 한 장은 30MB 이하만 업로드할 수 있습니다.")
    rel, name = save_image_bytes(data, project_dir, filename)
    tag = guess_tag(name)
    if tag == "기타":
        tag = next_tag_by_pattern(max(order - 1, 0))
    return make_photo(rel, name, tag=tag, order=order, selected=True, added_by="upload")


def extract_video_thumb(src: Path, dst: Path) -> bool:
    """동영상 첫 프레임을 썸네일 JPEG 로 추출한다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        run_ffmpeg(["-y", "-i", str(src), "-frames:v", "1",
                    "-vf", "scale='min(720,iw)':-2", "-q:v", "3", str(dst)], timeout=60)
        return dst.exists() and dst.stat().st_size > 500
    except FFmpegRunError:
        return False


def upload_video(filename: str, data: bytes, project_dir: Path, order: int) -> dict[str, Any]:
    """짧은 동영상 클립(.mp4/.mov/.webm) 업로드 — 첫 프레임 썸네일 추출 + 메타 저장."""
    if not data:
        raise AnalyzeError("빈 파일입니다.")
    ext = Path(filename or "").suffix.lower()
    if ext not in config.VIDEO_EXTENSIONS:
        raise AnalyzeError("동영상은 .mp4 / .mov / .webm 파일만 업로드할 수 있습니다.")
    if len(data) > config.VIDEO_MAX_BYTES:
        raise AnalyzeError("동영상 클립은 120MB 이하만 업로드할 수 있습니다.")
    base = new_id(10)
    rel = f"source/{base}{ext}"
    out = project_dir / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    info = probe_media(out)
    if not info.get("has_video"):
        try:
            out.unlink(missing_ok=True)
        except OSError:
            pass
        raise AnalyzeError("동영상 파일을 재생할 수 없습니다(비디오 스트림 없음).")
    thumb_rel = f"source/{base}_thumb.jpg"
    thumb_ok = extract_video_thumb(out, project_dir / thumb_rel)
    name = _clean_filename(filename)
    tag = guess_tag(name)
    if tag == "기타":
        tag = next_tag_by_pattern(max(order - 1, 0))
    src_dur = float(info.get("duration") or 0.0)
    ph = make_photo(rel, name, tag=tag, order=order, selected=True, added_by="upload",
                    kind="video", thumb=thumb_rel if thumb_ok else "", effect="none",
                    duration=min(max(src_dur if src_dur > 0 else config.SAMPLE_DURATION,
                                     config.MIN_CUT_DURATION), config.MAX_CUT_DURATION),
                    src_duration=src_dur)
    # 동영상은 카메라 무빙·효과 대신 9:16 세로 크롭/배속 처리
    ph["camera"] = "zoom_in"
    ph["effect"] = "none"
    ph["people"] = False
    return ph


def create_sample_project_data(project_dir: Path) -> dict[str, Any]:
    """assets/samples 의 샘플 이미지 8장을 프로젝트로 복사하고 추천 설정을 입힌다."""
    src_dir = config.SAMPLES_DIR
    files = sorted([p for p in src_dir.glob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")])
    if not files:
        raise AnalyzeError("샘플 이미지가 없습니다. assets/samples 폴더를 확인해 주세요.")
    photos: list[dict[str, Any]] = []
    for i, p in enumerate(files[:8]):
        data = p.read_bytes()
        rel, name = save_image_bytes(data, project_dir, p.name)
        preset = None
        for prefix, tag, cam, eff in FILENAME_TAG_HINTS:
            if p.stem.startswith(prefix):
                preset = (tag, cam, eff)
                break
        if preset:
            tag, cam, eff = preset
        else:
            tag, cam, eff = next_tag_by_pattern(i), DEFAULT_CAMERAS[i % 4], "none"
        selected = p.stem.startswith(("01", "02", "03", "04", "05", "07", "08"))
        scene_type, caption_hint = SAMPLE_SCENE_HINTS.get(p.stem, (None, None))
        photos.append(make_photo(
            rel, p.name, tag=tag, order=i + 1, selected=selected, camera=cam, effect=eff,
            people=False, duration=config.SAMPLE_DURATION, added_by="sample",
            scene_type=scene_type, caption_hint=caption_hint,
        ))
    return {
        "analysis": {
            "source": "sample",
            "url": "",
            "site_name": "샘플 팩 · 여수 오션뷰 풀빌라",
            "title": SAMPLE_TITLE,
            "description": SAMPLE_DESCRIPTION,
            "memo": SAMPLE_MEMO,
            "region": "여수",
            "blocked": False,
            "message": "샘플 여수 오션뷰 풀빌라 8장이 준비되었습니다. 7장이 추천 공식(물 3 → 객실 2 → 시그니처 2)에 맞춰 선택되어 있어요.",
            "warnings": [],
        },
        "photos": photos,
    }
