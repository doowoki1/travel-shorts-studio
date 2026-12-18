"""1단계 분석실: 숙소 URL 메타/이미지 추출 + 봇 차단 감지 + 업로드/샘플 사진 등록."""
from __future__ import annotations

import asyncio
import io
import ipaddress
import json
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image, ImageOps

from . import config, flow_helper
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


# --------------------------------------------------------------------------- #
# v1.4.0 리뷰·소구점 자동 추출 + AI 비전 사진 분류
# --------------------------------------------------------------------------- #
FEATURE_MARKERS: list[tuple[tuple[str, ...], str]] = [
    (("인피니티", "infinity"), "인피니티 수영장"),
    (("수영장", "pool", "풀장"), "수영장"),
    (("오션뷰", "바다뷰", "바다", "해변", "ocean view", "sea view"), "오션뷰"),
    (("자쿠지", "스파", "온천", "jacuzzi", "spa"), "자쿠지 스파"),
    (("조식", "브런치", "breakfast", "brunch"), "조식"),
    (("테라스", "terrace"), "테라스"),
    (("독채", "프라이빗", "private"), "프라이빗 독채"),
    (("바베큐", "바비큐", "bbq"), "바비큐"),
    (("루프탑", "rooftop"), "루프탑"),
    (("야경", "night view"), "야경"),
]
REVIEW_HINTS = ("review", "후기", "리뷰", "testimonial", "comment", "평점", "별점", "real guest", "이용 후기")
CLASSIFY_CATEGORY_MAP = {
    "water": "물", "물": "물", "pool": "물",
    "room": "객실", "객실": "객실",
    "signature": "시그니처", "시그니처": "시그니처",
    "other": "기타", "기타": "기타", "": "기타",
}
CLASSIFY_TO_CATEGORY = {"물": "water", "객실": "room", "시그니처": "signature", "기타": "other"}


def _clean_snippet(s: Any) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    t = re.sub(r"^(리뷰|후기|review|average rating)\s*[:\-]\s*", "", t, flags=re.I).strip()
    return t


def _walk_jsonld(node: Any, out: list[str]) -> None:
    if isinstance(node, list):
        for x in node:
            _walk_jsonld(x, out)
        return
    if not isinstance(node, dict):
        return
    desc = _clean_snippet(node.get("description"))
    if desc and 20 <= len(desc) <= 400:
        out.append(desc[:240])
    rev = node.get("review")
    if isinstance(rev, (dict, list)):
        for r in (rev if isinstance(rev, list) else [rev]):
            if isinstance(r, dict):
                body = _clean_snippet(r.get("reviewBody") or r.get("description") or r.get("text"))
                if body and 12 <= len(body) <= 300:
                    out.append(body[:240])
                elif _clean_snippet(r.get("name")):
                    out.append(_clean_snippet(r.get("name"))[:120])
    ag = node.get("aggregateRating")
    if isinstance(ag, dict):
        val = ag.get("ratingValue")
        cnt = ag.get("reviewCount") or ag.get("ratingCount")
        if val:
            out.append(f"평점 {val}" + (f" (리뷰 {cnt}개)" if cnt else ""))
    for key in ("@graph", "itemListElement", "item"):
        if key in node:
            _walk_jsonld(node[key], out)


def extract_review_snippets(soup: BeautifulSoup, raw_text: str = "", limit: int = 20) -> list[str]:
    """숙소 페이지에서 리뷰·후기·특징 문구를 수집한다(JSON-LD description/review + 본문 후기/특징)."""
    found: list[str] = []
    for sc in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        raw = sc.string or sc.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
            _walk_jsonld(data, found)
        except (json.JSONDecodeError, TypeError):
            for m in re.finditer(r'"(?:description|reviewBody)"\s*:\s*"((?:[^"\\]|\\.){20,400})"', raw):
                try:
                    found.append(_clean_snippet(json.loads('"' + m.group(1) + '"'))[:240])
                except json.JSONDecodeError:
                    continue
    # 본문 내 리뷰/후기 영역
    for el in soup.select("[class*=review], [id*=review], [class*=Review], [class*=후기], [class*=리뷰], "
                          "[class*=testimonial], [class*=comment], [class*=평점]"):
        for p in el.find_all(["p", "li", "span", "div"]):
            txt = _clean_snippet(p.get_text(" "))
            if 18 <= len(txt) <= 240:
                found.append(txt)
    # 본문 문단·목록 중 리뷰/특징 키워드가 있는 문구
    for p in soup.find_all(["p", "li", "blockquote"]):
        txt = _clean_snippet(p.get_text(" "))
        if not (18 <= len(txt) <= 220):
            continue
        low = txt.lower()
        if any(k in low for k in REVIEW_HINTS) or any(k in low for kws, _ in FEATURE_MARKERS for k in kws):
            found.append(txt)
    # 중복 제거 (정규화 기준) + 순서 유지
    out: list[str] = []
    seen: set[str] = set()
    for s in found:
        key = re.sub(r"\W+", "", s)[:120]
        if len(key) < 10 or key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _shorten(s: str, n: int = 64) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def build_selling_points_fallback(analysis: dict[str, Any], snippets: list[str] | None = None,
                                  max_lines: int = 5) -> str:
    """API 키가 없을 때 HTML 에서 뽑은 특징·리뷰 문구로 핵심 소구점 3~5줄을 조합한다."""
    snippets = [s for s in (snippets or []) if _clean_snippet(s)]
    blob = " ".join([str(analysis.get("title") or ""), str(analysis.get("description") or ""),
                     " ".join(snippets)]).lower()
    lines: list[str] = []
    used: set[str] = set()
    used_snips: set[str] = set()

    def _snip_key(s: str) -> str:
        return re.sub(r"\W+", "", _clean_snippet(s))[:70]

    def push(line: str) -> None:
        line = re.sub(r"[·•]", " ", _clean_snippet(line))
        line = re.sub(r"\s+", " ", line).strip(" ,;-—")
        key = re.sub(r"\W+", "", line)[:60]
        if len(key) < 4 or key in used or len(lines) >= max_lines:
            return
        used.add(key)
        lines.append(line)

    # 1) 페이지에서 감지한 특징 키워드별 소구점
    for kws, label in FEATURE_MARKERS:
        if len(lines) >= 3:
            break
        if not any(k in blob for k in kws):
            continue
        match = next((s for s in snippets if any(k in s.lower() for k in kws)
                      and _snip_key(s) not in used_snips), "")
        if match:
            used_snips.add(_snip_key(match))
            push(f"{label} — {_shorten(match, 52)}")
        else:
            push(label)
    # 2) 리뷰·후기 문구로 채우기
    for s in snippets:
        if len(lines) >= max_lines:
            break
        if _snip_key(s) in used_snips:
            continue
        used_snips.add(_snip_key(s))
        push(_shorten(s, 72))
    # 3) 그래도 부족하면 소개·제목으로 3줄 최소 보장
    if len(lines) < 3:
        desc = _clean_snippet(analysis.get("description"))
        if desc:
            push(_shorten(desc, 72))
        for part in re.split(r"[,/\n]|(?<=[.!?])\s+", desc):
            if len(lines) >= 3:
                break
            if len(part.strip()) >= 6:
                push(_shorten(part, 60))
        title = _clean_snippet(analysis.get("title"))
        if title and len(lines) < 3:
            push(f"{title} 핵심 소구점")
    return "\n".join(f"• {ln}" for ln in lines[:max_lines])


async def summarize_selling_points(analysis: dict[str, Any], snippets: list[str],
                                   settings: dict[str, Any] | None) -> tuple[str, str]:
    """리뷰·소개 문구를 LLM 으로 요약해 숙소 특징 메모용 핵심 소구점 3~5줄을 만든다.

    반환: (memo 텍스트, source: openai|gemini|html)
    """
    fallback = build_selling_points_fallback(analysis, snippets)
    provider = flow_helper.available_llm_provider(settings or {})
    if not provider:
        return fallback, "html"
    info = {
        "숙소명": analysis.get("title") or "",
        "사이트": analysis.get("site_name") or "",
        "소개": analysis.get("description") or "",
        "리뷰_후기_문구": snippets[:14],
    }
    prompt = (
        "아래 숙소 페이지 정보(소개·리뷰·후기 문구)만 근거로, 여행 쇼츠 대본에 바로 쓸 수 있는 "
        "한국어 핵심 소구점을 3~5줄로 요약해라.\n"
        "규칙: 각 줄은 짧고 구체적인 사실 한 가지(시설·전망·가격·조식·위치·분위기·후기 포인트), "
        "과장·지어내기 금지, 페이지에 없는 내용은 쓰지 말 것, 한 줄은 32자 이내.\n"
        "반드시 JSON 으로만 답한다: {\"selling_points\": [\"...\", \"...\", \"...\"]}\n"
        + json.dumps(info, ensure_ascii=False, indent=2)
    )
    system = ("너는 한국 여행 숙소 쇼츠 기획자다. 페이지에 실제로 있는 사실만 골라 읽는 사람이 저장하고 싶어지는 "
              "핵심 소구점 한 줄들을 만든다. JSON 외의 텍스트는 출력하지 않는다.")
    try:
        text, used = await flow_helper.vision_call(settings or {}, prompt, [], system, temperature=0.3)
        data = flow_helper._parse_json_object(text)
        raw = data.get("selling_points") or data.get("points") or []
        if isinstance(raw, str):
            raw = [x for x in raw.splitlines() if x.strip()]
        lines: list[str] = []
        for x in raw if isinstance(raw, list) else []:
            t = re.sub(r"^[•\-\d.)\s]+", "", _clean_snippet(x)).strip()
            if t:
                lines.append(t[:60])
            if len(lines) >= 5:
                break
        if len(lines) < 3:
            return fallback, "html"
        return "\n".join(f"• {ln}" for ln in lines), used
    except Exception:  # noqa: BLE001
        return fallback, "html"


VISION_CLASSIFY_SYSTEM = (
    "You are an expert hotel/resort photo classifier for Korean travel shorts. "
    "Look at each photo carefully and classify it by its ACTUAL visual content. "
    "Return JSON only: {\"items\": [{\"index\": 1, \"category\": \"water\", \"scene_type\": \"...\", "
    "\"caption_hint\": \"...\"}]}"
)


def _vision_classify_prompt(n: int, names: list[str]) -> str:
    scenes = ", ".join(config.SCENE_TYPES)
    return (
        f"There are {n} images attached in order (Image 1 .. Image {n}). "
        f"File hints (may be meaningless): {json.dumps(names, ensure_ascii=False)}\n"
        "For EVERY image, from its actual visible content, choose:\n"
        "- category: one of water | room | signature | other\n"
        "  water = pool, indoor heated pool, ocean/sea/beach view, jacuzzi/SPA, bathtub with view; "
        "  room = bedroom, living room, suite interior, bathroom interior; "
        "  signature = breakfast, terrace, exterior/night view, rooftop, photo spot, lounge;"
        "  other = anything you cannot confidently place in the three above.\n"
        f"- scene_type: EXACTLY one of [{scenes}]\n"
        "- caption_hint: a very short Korean phrase describing what is actually visible (8~22 chars), "
        "e.g. '바다가 보이는 인피니티풀', '고래 벽화 실내 온수풀'. Do not invent things not visible.\n"
        "Do not force a 3-2-2 split — honesty matters more. Return all items in one JSON object."
    )


def apply_vision_classification(photos: list[dict[str, Any]], data: dict[str, Any]) -> int:
    """LLM 비전 분류 JSON 결과를 사진 dict 에 적용한다(태그·category·scene_type·caption_hint)."""
    items = data.get("items") or data.get("photos") or data.get("results") or []
    if not isinstance(items, list) or not photos:
        return 0
    idxs: list[int] = []
    for it in items:
        if isinstance(it, dict):
            try:
                idxs.append(int(it.get("index", it.get("id", 0))))
            except (TypeError, ValueError):
                idxs.append(0)
    zero_based = bool(idxs) and min(idxs) == 0 and max(idxs) < len(photos)
    applied = 0
    for pos, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        try:
            idx = int(it.get("index", it.get("id", pos + 1)))
        except (TypeError, ValueError):
            idx = pos + 1
        if zero_based:
            idx += 1
        if idx < 1 or idx > len(photos):
            idx = pos + 1
        if idx < 1 or idx > len(photos):
            continue
        ph = photos[idx - 1]
        cat_raw = str(it.get("category") or it.get("tag") or "").strip().lower()
        tag = CLASSIFY_CATEGORY_MAP.get(cat_raw, "기타")
        ph["tag"] = tag
        ph["category"] = CLASSIFY_TO_CATEGORY.get(tag, "other")
        scene = str(it.get("scene_type") or "").strip()
        ph["scene_type"] = scene if scene in config.SCENE_TYPES else "기타"
        hint = re.sub(r"\s+", " ", str(it.get("caption_hint") or "")).strip()
        if hint:
            ph["caption_hint"] = hint[:40]
        ph["ai_classified"] = True
        applied += 1
    return applied


async def classify_photos_vision(project_dir: Path, photos: list[dict[str, Any]],
                                 settings: dict[str, Any] | None) -> dict[str, Any]:
    """수집·업로드된 사진 전체를 비전 API 로 한 번에 분류한다(키가 없으면 아무것도 하지 않음)."""
    provider = flow_helper.available_llm_provider(settings or {})
    if not provider or not photos:
        return {"classified": 0, "provider": "", "error": ""}
    targets: list[dict[str, Any]] = []
    images: list[tuple[str, str]] = []
    names: list[str] = []
    for ph in photos:
        rel = ph.get("thumb") if ph.get("kind") == "video" and ph.get("thumb") else ph.get("file")
        part = flow_helper.image_b64(project_dir / str(rel or ""), max_side=512) if rel else None
        if not part:
            continue
        targets.append(ph)
        images.append(part)
        names.append(str(ph.get("name") or ""))
    if not images:
        return {"classified": 0, "provider": provider, "error": "분석할 이미지가 없습니다."}
    prompt = _vision_classify_prompt(len(images), names)
    try:
        text, used = await flow_helper.vision_call(settings or {}, prompt, images,
                                                   VISION_CLASSIFY_SYSTEM, temperature=0.15)
        data = flow_helper._parse_json_object(text)
        applied = apply_vision_classification(targets, data)
        return {"classified": applied, "provider": used, "error": ""}
    except Exception as exc:  # noqa: BLE001
        return {"classified": 0, "provider": provider, "error": str(exc)}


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


def _extract_alt_map(soup: BeautifulSoup, base_url: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for img in soup.find_all("img"):
        alt = re.sub(r"\s+", " ", str(img.get("alt") or "")).strip()
        if not alt:
            continue
        for attr in ("src", "data-src", "data-lazy-src", "data-original", "data-url"):
            u = img.get(attr)
            if u:
                key = urljoin(base_url, str(u).strip())
                out[key] = alt
    return out


async def analyze_url(url: str, memo: str, project_dir: Path, max_images: int = MAX_IMAGES,
                      settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """URL 페이지를 분석한다.

    반환: {status: ok|blocked|empty|error, url, site_name, title, description, message, photos: [photo dict],
          review_snippets: [...], selling_points: str, memo_source: str, classify: {...}}
    """
    url = normalize_url(url)
    # v1 주소 -> v2 로 리다이렉트되는 사이트가 있어 /v2/ 로 보정
    result: dict[str, Any] = {
        "status": "ok", "url": url, "site_name": "", "title": "", "description": "",
        "blocked": False, "message": "", "photos": [], "review_snippets": [],
        "selling_points": "", "memo_source": "", "classify": {},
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
            snippets = extract_review_snippets(soup, text)
            result["review_snippets"] = snippets

            candidates = _extract_image_candidates(soup, final_url)
            alt_map = _extract_alt_map(soup, final_url)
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
                        alt = alt_map.get(u, "")
                        # alt 텍스트 매칭 (후보 url 로 태그 추정)
                        try:
                            rel, name = save_image_bytes(data, project_dir, Path(urlparse(u).path).name or "photo.jpg")
                        except AnalyzeError:
                            continue
                        # v1.4.0: 단서가 있을 때만 분류하고, 모르면 억지로 라벨을 붙이지 않는다(기타 유지)
                        tag = guess_tag(alt + " " + u + " " + name)
                        order = len(photos) + 1
                        photos.append(make_photo(rel, name, tag=tag, order=order, selected=len(photos) < 9,
                                                 added_by="url"))

            result["photos"] = photos
            # v1.4.0: 리뷰·특징 → 핵심 소구점 3~5줄 자동 생성 (키 있으면 LLM 요약, 없으면 HTML 조합)
            if not block and (result["title"] or result["description"] or snippets):
                try:
                    sp, src = await summarize_selling_points(result, snippets, settings)
                    result["selling_points"] = sp
                    result["memo_source"] = src
                except Exception:  # noqa: BLE001
                    result["selling_points"] = build_selling_points_fallback(result, snippets)
                    result["memo_source"] = "html"
            # v1.4.0: 사진이 있으면 비전 API 로 실제 내용 기반 분류(키가 있을 때만)
            if photos and not block and flow_helper.available_llm_provider(settings or {}):
                result["classify"] = await classify_photos_vision(project_dir, photos, settings)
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
    # v1.4.0: 파일명 단서가 없으면 억지로 3-2-2 배정하지 않고 기타(미분류)로 둔다
    tag = guess_tag(name)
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
