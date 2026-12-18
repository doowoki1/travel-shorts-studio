"""4단계 대본실 — 백코치 3단계 공식(호기심 훅 → 소구점 → 저장·댓글 CTA) 대본 생성.

무료 기본 엔진은 템플릿 규칙 기반, OpenAI/Gemini API 키가 있으면 LLM 으로 전환한다.

100만 뷰 바이럴 공식 반영:
- 5가지 바이럴 훅 스타일 프리셋(호기심 갭 · POV 시점 · 숫자·가성비 · 공감·감성 · 반전·주의)
- 선택한 훅 스타일에 맞춰 오프닝 타이틀(15자 이내) · 3단계 대본 · 댓글/저장 CTA 생성
- 플랫폼별 업로드 캡션(인스타그램 릴스 / 틱톡 / 유튜브 쇼츠) + 핵심 해시태그 6~8개 생성
"""
from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageOps

from . import config


class ScriptError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# 5가지 바이럴 훅 스타일 프리셋 (단순 질문형보다 호기심 갭·공감·POV·숫자·반전이 고조회수)
# --------------------------------------------------------------------------- #
HOOK_STYLES: list[dict[str, Any]] = [
    {
        "id": "curiosity",
        "label": "호기심 갭",
        "icon": "🤫",
        "desc": "지역·숙소명을 숨겨 끝까지 보게 만듭니다 (호기심 갭 = 조회수 상승폭 큼)",
        "examples": ["한국 맞나 싶은 오션뷰 숙소", "여기 어디인지 아직 모른다면"],
    },
    {
        "id": "pov",
        "label": "POV 시점",
        "icon": "👀",
        "desc": "보는 사람을 그 순간에 데려다 놓는 1인칭 시점 훅",
        "examples": ["POV: 문 열자마자 바다가 펼쳐질 때"],
    },
    {
        "id": "number",
        "label": "숫자·가성비",
        "icon": "💰",
        "desc": "가격·숫자로 이득을 직관적으로 보여 줍니다",
        "examples": ["1박 이 가격에 인피니티풀까지?"],
    },
    {
        "id": "emotion",
        "label": "공감·감성",
        "icon": "🌊",
        "desc": "휴식·힐링 감정을 건드려 저장과 공유를 부릅니다",
        "examples": ["아무 생각 없이 물멍하고 싶은 날"],
    },
    {
        "id": "twist",
        "label": "반전·주의",
        "icon": "⚠️",
        "desc": "'예약 전 꼭 알아야 할 점'으로 시선을 붙잡습니다",
        "examples": ["이 숙소 예약 전 꼭 알아야 할 점"],
    },
]
HOOK_STYLE_IDS: list[str] = [h["id"] for h in HOOK_STYLES]


def hook_style_meta(style: str | None) -> dict[str, Any]:
    for h in HOOK_STYLES:
        if h["id"] == style:
            return h
    return HOOK_STYLES[0]


REGION_NAMES = [
    "여수", "부산", "제주", "서귀포", "강릉", "속초", "양양", "경주", "통영", "거제", "포항", "울산", "태안",
    "보령", "인천", "가평", "춘천", "원주", "단양", "전주", "군산", "목포", "순천", "남해", "완도", "신안",
    "후쿠오카", "오사카", "도쿄", "교토", "오키나와", "다낭", "푸꾸옥", "호이안", "나트랑", "발리", "세부",
    "보라카이", "방콕", "치앙마이", "푸켓", "싱가포르", "파리", "로마", "바르셀로나", "하와이", "괌", "사이판",
]

ACCOM_TYPES = ["오션뷰 풀빌라", "풀빌라", "프라이빗 풀빌라", "펜션", "리조트", "호텔", "스테이", "독채", "콘도"]


def detect_region(analysis: dict[str, Any]) -> str:
    explicit = (analysis.get("region") or "").strip()
    if explicit:
        return explicit
    blob = " ".join(str(analysis.get(k) or "") for k in ("title", "description", "memo"))
    for name in REGION_NAMES:
        if name in blob:
            return name
    return ""


def detect_accom_type(analysis: dict[str, Any]) -> str:
    blob = " ".join(str(analysis.get(k) or "") for k in ("title", "description", "memo"))
    for t in ACCOM_TYPES:
        if t in blob:
            return t
    if "풀빌라" in blob:
        return "풀빌라"
    if "숙소" in blob:
        return "숙소"
    return "숙소"


def detect_features(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    blob = " ".join(str(analysis.get(k) or "") for k in ("title", "description", "memo")).lower()
    tags = [p.get("tag") for p in (photos or [])]
    has = lambda *kws: any(k in blob for k in kws)  # noqa: E731
    price_m = re.search(r"(\d+(?:\.\d+)?)\s*만\s*원", blob)
    return {
        "region": detect_region(analysis),
        "accom_type": detect_accom_type(analysis),
        "pool": has("수영장", "인피니티", "풀 ") or "pool" in blob or has("풀빌라"),
        "infinity": has("인피니티", "infinity"),
        "ocean": has("오션뷰", "바다뷰", "바다가", "바다 전망", "해변", "오션", "ocean") or "물" in tags,
        "jacuzzi": has("자쿠지", "스파", "온천", "사우나", "jacuzzi", "spa"),
        "breakfast": has("조식", "브런치", "breakfast", "brunch"),
        "private": has("독채", "프라이빗", "private"),
        "bbq": has("바베큐", "바비큐", "bbq", "그릴"),
        "terrace": has("테라스", "terrace"),
        "price": price_m.group(0).replace(" ", "") if price_m else "",
    }


def _clean_title(s: str) -> str:
    s = re.sub(r"\(샘플\)|샘플|\[.*?\]", "", s or "")
    return re.sub(r"\s+", " ", s).strip()


# --------------------------------------------------------------------------- #
# 오프닝 후킹 타이틀 (15자 이내) · 해시태그(6~8개) · 플랫폼별 캡션
# --------------------------------------------------------------------------- #
def fit_hook_title(text: str, limit: int = config.HOOK_TITLE_MAX) -> str:
    """오프닝 훅 타이틀을 15자 이내로 다듬는다(공백 포함). 단어 경계에서 자른다."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= limit:
        return text
    words = text.split(" ")
    out = ""
    for w in words:
        cand = w if not out else f"{out} {w}"
        if len(cand) <= limit:
            out = cand
        else:
            break
    if not out:
        out = text[:limit]
    return out.strip(" ,·-")


def build_hook_title(f: dict[str, Any], style: str | None = None) -> str:
    """기숙소 특징 + 훅 스타일로 15자 이내 오프닝 타이틀을 자동 생성한다."""
    style = style if style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    ocean, pool, infinity = f["ocean"], f["pool"], f["infinity"]
    jacuzzi, price = f["jacuzzi"], f["price"]
    if style == "pov":
        if infinity:
            cand = ["POV: 눈 뜨니 인피니티풀", "POV: 문 열자마자 오션뷰"]
        elif ocean:
            cand = ["POV: 문 열자마자 오션뷰", "POV: 침대에서 바다 직행"]
        elif pool:
            cand = ["POV: 문 열면 바로 풀장", "POV: 여기서 하루만"]
        elif jacuzzi:
            cand = ["POV: 밤에 자쿠지 직행", "POV: 여기서 하루만"]
        else:
            cand = ["POV: 아무도 모르는 숙소", "POV: 여기서 하루만"]
    elif style == "number":
        if price and infinity:
            cand = [f"1박 {price}에 인피니티풀?"]
        elif price and ocean:
            cand = [f"1박 {price}에 오션뷰까지?"]
        elif price:
            cand = [f"1박 {price}, 말이 돼요?", "1박 이 가격에 이 퀄리티?"]
        elif infinity:
            cand = ["1박 이 가격에 인피니티풀?"]
        elif ocean:
            cand = ["1박 이 가격에 오션뷰까지?"]
        else:
            cand = ["이 가격에 이 정도 퀄리티?"]
    elif style == "emotion":
        if ocean:
            cand = ["아무 생각 없이 물멍하는 곳"]
        elif pool:
            cand = ["물에 푹 빠지고 싶은 날"]
        elif jacuzzi:
            cand = ["온천에 몸을 맡기고 싶은 밤"]
        else:
            cand = ["아무것도 안 하고 싶은 날"]
    elif style == "twist":
        if price:
            cand = ["예약 전 꼭 알아야 할 점", "이 조건 모르면 손해"]
        else:
            cand = ["예약 전 꼭 알아야 할 점", "예약 전 꼭 확인하세요"]
    else:  # curiosity
        if ocean and infinity:
            cand = ["한국 맞나 싶은 오션뷰 숙소"]
        elif ocean:
            cand = ["한국 맞나 싶은 오션뷰 숙소", "여기 어디인지 아직 모른다면"]
        elif pool:
            cand = ["여기 어디인지 아직 모른다면", "아직 안 유명한 숨은 숙소"]
        else:
            cand = ["여기 어디인지 아직 모른다면", "아직 안 유명한 숨은 숙소"]
    for c in cand:
        out = fit_hook_title(c)
        if out:
            return out
    return "여기 어디인지 아직 모른다면"


def _pad_hashtags(tags: list[str], f: dict[str, Any] | None = None) -> list[str]:
    """핵심 해시태그를 6~8개로 맞춘다."""
    seen: set[str] = set()
    out: list[str] = []
    for t in tags or []:
        t = str(t).strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t.replace(" ", "")
        if t not in seen:
            seen.add(t)
            out.append(t)
    pads = ["#여행쇼츠", "#숙소추천", "#국내여행", "#힐링여행", "#커플여행", "#여행스타그램", "#가성비숙소", "#가족여행"]
    if f and f.get("region"):
        pads = [f"#{f['region']}여행", f"#{f['region']}숙소"] + pads
    for p in pads:
        if len(out) >= 6:
            break
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out[:8]


def _build_hashtags(f: dict[str, Any]) -> list[str]:
    tags: list[str] = ["#여행쇼츠", "#숙소추천"]
    if f["region"]:
        tags += [f"#{f['region']}여행", f"#{f['region']}숙소"]
    if f["pool"]:
        tags.append("#풀빌라추천" if "풀빌라" in f["accom_type"] else "#수영장숙소")
    if f["ocean"]:
        tags.append("#오션뷰숙소")
    if f["jacuzzi"]:
        tags.append("#자쿠지")
    if f["breakfast"]:
        tags.append("#조식포함")
    tags += ["#국내여행", "#힐링여행", "#커플여행", "#가성비숙소"]
    return _pad_hashtags(tags, f)


def build_captions(f: dict[str, Any], hook_title: str, hashtags: list[str],
                   style: str | None = None) -> dict[str, dict[str, Any]]:
    """플랫폼별 업로드 캡션 + 핵심 해시태그 6~8개."""
    region, acom = f["region"], f["accom_type"]
    place = f"{region} {acom}".strip() if region else acom
    title = hook_title or build_hook_title(f, style)
    core = _pad_hashtags(list(hashtags or []) or _build_hashtags(f), f)
    comment_cta = (f"댓글에 '{region}' 남겨주시면 정답 알려드려요!" if region else "댓글 남겨주시면 정답 알려드려요!")
    style = style if style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    if style == "twist":
        lead = f"{title}\n\n{place} 예약 전에 꼭 확인해야 할 포인트를 짚어봤어요 ⚠️"
    elif style == "number":
        lead = f"{title}\n\n{place}, 가격 대비 만족도로 따지면 꽤 괜찮아요 💰"
    elif style == "emotion":
        lead = f"{title}\n\n{place}에서 아무 생각 없이 보낸 하루 🌊"
    elif style == "pov":
        lead = f"{title}\n\n{place}에서의 순간을 그대로 담아봤어요 👀"
    else:
        lead = f"{title}\n\n{place}에서의 하루를 담았어요 🌊"
    ig_caption = f"{lead}\n{comment_cta}\n저장해두고 다음 여행 리스트에 넣어두세요 📌"
    ig_tags = _pad_hashtags(core + ["#릴스", "#여행릴스"], f)[:8]
    tt_caption = f"{title} 👀 {place} 저장각! {comment_cta}"
    tt_tags = _pad_hashtags(core[:6] + ["#틱톡추천", "#여행추천"], f)[:8]
    yt_caption = f"{title} | {place} 여행 숏츠"
    yt_tags = _pad_hashtags(core[:6] + ["#Shorts"], f)[:8]
    return {
        "instagram": {"label": "인스타그램 릴스", "caption": ig_caption, "hashtags": ig_tags},
        "tiktok": {"label": "틱톡", "caption": tt_caption, "hashtags": tt_tags},
        "shorts": {"label": "유튜브 쇼츠", "caption": yt_caption, "hashtags": yt_tags},
    }


# --------------------------------------------------------------------------- #
# v1.2.0 화면-자막 1:1 동기화 — 컷(사진/동영상)별 대본 줄 생성
# --------------------------------------------------------------------------- #
def _selected_photos(photos: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    sel = [p for p in (photos or []) if p.get("selected") and not p.get("excluded")]
    return sorted(sel, key=lambda p: (p.get("order") or 0, p.get("name") or ""))


def _has_batchim(word: str) -> bool:
    s = (word or "").strip()
    if not s:
        return False
    ch = s[-1]
    code = ord(ch)
    if 0xAC00 <= code <= 0xD7A3:
        return (code - 0xAC00) % 28 != 0
    if ch.isdigit():
        return ch in "013678"   # 영·일·삼·육·칠·팔
    return False


def josa(word: str, with_batchim: str, without_batchim: str) -> str:
    return with_batchim if _has_batchim(word) else without_batchim


def parse_memo_clauses(memo: str | None) -> list[str]:
    """숙소 특징 메모를 짧은 문구들로 쪼갠다 — 모든 문구가 본문 대본에 그대로 포함된다."""
    text = re.sub(r"\s+", " ", str(memo or "").strip())
    if not text:
        return []
    parts = re.split(r"(?:[\n\r]+|[·•/;|]|(?<=[.!?])\s+|,\s*|\s+-\s+)", text)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        c = p.strip(" -·•.,!?~")
        c = re.sub(r"^\d+[).]\s*", "", c).strip()
        if not c or len(re.sub(r"\s+", "", c)) < 2:
            continue
        key = re.sub(r"\s+", "", c)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def cut_phrase(cut: dict[str, Any] | None) -> str:
    """그 컷 화면을 가장 잘 설명하는 한 마디 — 컷 한 줄 메모 → 장면 태그 순."""
    cut = cut or {}
    hint = re.sub(r"\s+", " ", str(cut.get("caption_hint") or "")).strip()
    st = str(cut.get("scene_type") or "").strip()
    if hint:
        return hint
    if st and st != "기타":
        return st
    return ""


def _hook_line_for_cut(f: dict[str, Any], style: str, cut: dict[str, Any] | None) -> str:
    """1번 컷 화면에 맞는 훅 한 줄(픽스텔릿의 고정 '오션뷰' 문구를 쓰지 않는다)."""
    s = cut_phrase(cut)
    price = f.get("price") or ""
    if style == "pov":
        if s:
            return f"POV: 눈앞에 {s}{josa(s, '이', '가')} 펼쳐질 때."
        return "POV: 아무도 모르는 숙소에서 하루를 보낼 때."
    if style == "number":
        if price and s:
            return f"1박 {price}에 {s}까지 가능하다고?"
        if price:
            return f"1박 {price}에 이 정도라니, 말이 되요?"
        if s:
            return f"이 가격에 {s}{josa(s, '이라니', '라니')}, 말이 되요?"
        return "이 가격에 이 정도 퀄리티, 흔하지 않아요."
    if style == "emotion":
        if s:
            return f"{s}에서 아무 생각 없이 쉬고 싶은 날."
        return "아무것도 안 하고 싶은 날, 딱 맞는 숙소예요."
    if style == "twist":
        return "잠깐! 이 숙소 예약 전에 꼭 알아야 할 점이 있어요."
    # curiosity
    if s:
        return f"여기 어디인지 맞혀보세요. {s}부터 보여드릴게요."
    return "여기 어디인지 맞혀보세요. 아직 아무도 안 알려준 숨은 숙소예요."


def _body_line_for_cut(cut: dict[str, Any], clauses: list[str], idx: int) -> str:
    """가운데 컷 하나당 본문 한 줄 — 그 컷의 화면 설명 + 배정된 숙소 특징 메모 문구."""
    s = cut_phrase(cut)
    memo = ", ".join(c for c in clauses if c)
    if memo and s:
        if s in memo or memo in s:
            return f"여기 {memo}."
        if idx % 2 == 1:
            return f"여기 {s}, {memo}."
        return f"{memo}! 여기 {s}{josa(s, '이에요', '예요')}."
    if memo:
        return f"여기 {memo}."
    if s:
        if idx % 3 == 0:
            return f"여기 {s}, 그대로 담아봤어요."
        if idx % 3 == 1:
            return f"이어서 보여드릴 곳은 {s}{josa(s, '이에요', '예요')}."
        return f"다음은 {s} 차례예요."
    return "이 공간도 사진으로 담아봤어요."


def _legacy_lines(f: dict[str, Any], style: str) -> list[dict[str, Any]]:
    """사진 목록 없이 호출된 구버전 호환 템플릿."""
    lines: list[dict[str, Any]] = []
    for h in _hook_lines(f, style):
        lines.append({"type": "hook", "text": h, "photo_id": None})
    if f["pool"]:
        pool_name = "인피니티 수영장" if f["infinity"] else "수영장"
        lines.append({"type": "body", "text": f"눈앞에 펼쳐진 {pool_name}, 물빛이 진짜 예술이에요.", "photo_id": None})
    if f["ocean"]:
        lines.append({"type": "body", "text": "노을 질 땐 바다가 그대로 한 폭의 풍경이 되요.", "photo_id": None})
    lines.append({"type": "body", "text": "객실에 누우면 정면으로 오션뷰가 펼쳐져요." if f["ocean"] else "객실은 깔끔하고 아늑해서 푹 쉬어지터라고요.", "photo_id": None})
    lines.append({"type": "cta", "text": _cta_line(f, style), "photo_id": None})
    return lines


def generate_script_free(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None,
                         hook_style: str | None = None) -> dict[str, Any]:
    """선택한 컷 수·순서에 1:1 로 맞춘 대본 + 오프닝 타이틀 + 플랫폼 캐션.

    - 1번 컷 = 훜/오프닝, 2~N-1번 컷 = 각 컷의 scene_type·caption_hint + 숙소 특징 메모 문구(순서대로),
      마지막 컷 = CTA. 모든 대본 줄에는 해당 컷 photo_id 가 연결된다.
    """
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    f = detect_features(analysis, photos)
    cuts = _selected_photos(photos)
    clauses = parse_memo_clauses(analysis.get("memo") or "")
    title = build_hook_title(f, style)
    hashtags = _build_hashtags(f)
    captions = build_captions(f, title, hashtags, style)
    lines: list[dict[str, Any]] = []
    n = len(cuts)
    if n == 0:
        lines = _legacy_lines(f, style)
    else:
        alloc: dict[int, list[str]] = {i: [] for i in range(n)}
        mid = list(range(1, n - 1)) if n >= 3 else []
        if clauses and mid:
            m = len(mid)
            for j, cl in enumerate(clauses):
                gi = j if len(clauses) <= m else min(j * m // len(clauses), m - 1)
                alloc[mid[gi]].append(cl)
        elif clauses:
            # 1~2컷이면 훜 한 줄에 메모 문구를 모두 포함
            alloc[0] = list(clauses)
        if n == 1:
            memo_t = ", ".join(alloc[0])
            text = " ".join(x for x in ((memo_t + "!") if memo_t else "", _cta_line(f, style)) if x)
            lines.append({"type": "cta", "text": text, "photo_id": cuts[0]["id"]})
        else:
            hook_t = _hook_line_for_cut(f, style, cuts[0])
            if n == 2 and alloc[0]:
                hook_t = hook_t.rstrip(".") + ". " + ", ".join(alloc[0]) + "."
            lines.append({"type": "hook", "text": hook_t, "photo_id": cuts[0]["id"]})
            for i in mid:
                lines.append({"type": "body", "text": _body_line_for_cut(cuts[i], alloc[i], i),
                              "photo_id": cuts[i]["id"]})
            lines.append({"type": "cta", "text": _cta_line(f, style), "photo_id": cuts[-1]["id"]})
    return {
        "lines": lines,
        "hashtags": hashtags,
        "hook_title": title,
        "hook_style": style,
        "captions": captions,
    }


def _hook_lines(f: dict[str, Any], style: str) -> list[str]:
    ocean, pool, infinity, price = f["ocean"], f["pool"], f["infinity"], f["price"]
    if style == "pov":
        if ocean:
            first = "POV: 문 열자마자 바다가 펼쳐질 때."
        elif pool:
            first = "POV: 방에서 한 걸음, 바로 수영장일 때."
        else:
            first = "POV: 아무도 모르는 숙소에서 하루를 보낼 때."
        return [first, "그 순간을 그대로 담아봤어요."]
    if style == "number":
        if price and infinity:
            first = f"1박 {price}에 인피니티풀이라니, 믿기나 해요?"
        elif infinity:
            first = "1박 이 가격에 인피니티풀까지 가능하다고요?"
        elif price:
            first = f"1박 {price}에 이 정도 오션뷰라니, 말이 돼요?"
        elif ocean:
            first = "1박 이 가격에 오션뷰까지, 말이 돼요?"
        else:
            first = "이 가격에 이 정도 퀄리티, 흔하지 않아요."
        return [first, "숫자로 보면 더 놀라워요."]
    if style == "emotion":
        if ocean:
            first = "아무 생각 없이 물멍하고 싶은 날, 있잖아요."
        elif pool:
            first = "그냥 물에 푹 빠지고 싶은 날, 있잖아요."
        else:
            first = "아무것도 안 하고 싶은 날, 딱 맞는 숙소예요."
        return [first, "그런 날을 위한 숙소를 찾았어요."]
    if style == "twist":
        return ["잠깐! 이 숙소 예약 전에 꼭 알아야 할 점이 있어요.", "알고 예약해야 후회 안 해요."]
    # curiosity (기본)
    if ocean:
        first = "여기 어디인지 맞혀보세요. 바다가 통째로 보이는 숙소예요."
    else:
        first = "여기 어디인지 맞혀보세요. 아직 아무도 안 알려준 숨은 숙소예요."
    return [first, "지역도 숙소 이름도 아직은 비밀이에요."]


def _cta_line(f: dict[str, Any], style: str) -> str:
    region, acom = f["region"], f["accom_type"]
    if region:
        if style == "twist":
            return f"예약 전 꼭 저장해두세요! 정답은 {region} {acom}, 댓글에 '{region}' 남겨주세요."
        if style == "number":
            return f"가성비 확인하고 싶다면 저장! 정답은 {region} {acom}, 댓글에 '{region}' 남겨주세요."
        if style == "pov":
            return f"여기는 바로 {region} {acom}! 저장해두고 댓글에 '{region}' 남겨주세요."
        if style == "emotion":
            return f"오늘 같은 날 떠나고 싶다면 저장! 정답은 {region} {acom}, 댓글에 '{region}' 남겨주세요."
        return f"정답은 바로 {region} {acom}! 저장해두고 댓글에 '{region}' 남겨주세요."
    if style == "twist":
        return f"예약 전 꼭 저장해두세요! 정답은 {acom}, 댓글 남겨주세요."
    if style == "number":
        return f"가성비 확인하고 싶다면 저장! 정답은 {acom}, 댓글 남겨주세요."
    return f"정답은 {acom}! 나중에 가려면 저장해두고 댓글 남겨주세요."


_SYSTEM_PROMPT = (
    "너는 한국어 여행 숏폼(쇼츠/릴스/틱톡) 대본 작가다. 조회수가 잘 나오는 '백코치 3단계 공식'을 따른다.\n"
    "① 지역·숙소명을 숨긴 훜 1문장 → ② 각 컷 화면에 실제로 보이는 것 + 숙소 특징 메모 소구점 → ③ 저장·댓글 유도 CTA 1문장.\n"
    "가장 중요한 규칙: 사용자가 고른 컷 수와 lines 배열 길이가 정확히 같아야 하며, i번째 줄은 첨부된 i번째 컷 이미지와 1:1 로 대응한다. "
    "각 컷 이미지를 실제로 보고, 그 화면에 보이는 것과 그 컷의 장면 태그·컷 한 줄 메모만 묘사하라. 보이지 않는 시설·풍경을 지어내지 말라.\n"
    "‘특징 메모 핵심 문구’로 주어진 문구는 빠짐없이 본문 줄들에 그대로(문구 그대로) 포함하라.\n"
    "규칙: 한 줄은 45자 이내의 말하듯 자연스러운 한국어 문장 하나. 이모지·해시태그·따옴표 강조 금지. "
    "지역과 숙소 이름은 CTA에서만 공개한다.\n"
    "훜 스타일을 반드시 따르라 — 호기심 갭(curiosity): 정체·지역을 숨겨 궁금증 유발 / POV(pov): 'POV:' 1인칭 시점 / "
    "숫자·가성비(number): 가격·숫자 강조 / 공감·감성(emotion): 휴식·힐링 감정 자극 / 반전·주의(twist): 예약 전 주의점.\n"
    "hook_title 은 화면에 크게 띄울 오프닝 훜 타이틀로, 공백 포함 15자 이내의 짧고 강한 문구다.\n"
    "hashtags 는 핵심 해시태그 6~8개, captions 는 인스타그램 릴스·틱톡·유튜브 쇼츠에 그대로 붙여넣을 업로드 캡션이다.\n"
    "반드시 아래 JSON 형식만 출력한다.\n"
    '{"hook_title":"15자 이내 훜 타이틀","lines":[{"type":"hook","text":"..."},{"type":"body","text":"..."},'
    '{"type":"cta","text":"..."}],"hashtags":["#여행","#숙소"],'
    '"captions":{"instagram":"캡션 문장","tiktok":"캡션 문장","shorts":"캡션 문장"}}'
)


def _build_user_prompt(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None,
                       hook_style: str | None = None) -> str:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    meta = hook_style_meta(style)
    f = detect_features(analysis, photos)
    cuts = _selected_photos(photos)
    clauses = parse_memo_clauses(analysis.get("memo") or "")
    cut_info = []
    for i, c in enumerate(cuts, 1):
        flow_on = bool(str(c.get("flow_video_path") or "").strip())
        attached = f"컷 {i} 이미지"
        if flow_on:
            attached += " + Flow 영상 앞/중간 프레임 2장"
        elif c.get("kind") == "video":
            attached += " + 동영상 앞/중간 프레임 2장"
        cut_info.append({
            "컷": i,
            "종류": ("동영상 클립" if c.get("kind") == "video" else "사진") + (" (Flow 영상 연결됨)" if flow_on else ""),
            "장면 태그": c.get("scene_type") or "기타",
            "컷 한 줄 메모": c.get("caption_hint") or "",
            "첨부": attached,
        })
    info = {
        "숙소명(참고용, 훜에서는 숨김)": _clean_title(analysis.get("title") or ""),
        "지역(CTA에서만 공개)": f["region"] or "미상",
        "소개": analysis.get("description") or "",
        "숙소 특징 메모": analysis.get("memo") or "",
        "특징 메모 핵심 문구(반드시 본문 대본에 그대로 포함)": clauses,
        "선택한 컷 구성(화면 순서 = 대본 줄 순서, 1:1)": cut_info,
        "선택한 훜 스타일": {"id": style, "label": meta["label"], "설명": meta["desc"], "예시": meta["examples"]},
    }
    n = len(cuts)
    return (
        f"아래 숙소 정보로 쇼츠 대본 JSON을 만들어라.\n"
        f"매우 중요: 선택한 컷은 총 {n}개이고, lines 배열은 정확히 {n}줄이어야 한다. i번째 줄은 첨부된 i번째 컷 이미지와 1:1 로 대응한다.\n"
        f"- 1번째 줄(type=hook): 1번째 컷 이미지에 맞는 훜. 지역·숙소명은 숨긴다.\n"
        f"- 2번째~{max(n - 1, 1)}번째 줄(type=body): 해당 컷 이미지에 실제로 보이는 것만 묘사하고 그 컷의 장면 태그·컷 한 줄 메모를 반영한다.\n"
        "- 동영상 클립이나 Flow 영상이 연결된 컷은 첨부된 '앞/중간 프레임'의 실제 장면(움직임·배치·분위기)까지 보고 자막을 써라.\n"
        f"- 마지막 줄(type=cta): 저장·댓글 유도와 지역·숙소 공개.\n"
        "- ‘특징 메모 핵심 문구’는 빠짐없이 본문 줄들에 문구 그대로 포함한다.\n"
        "- hook_title 은 15자 이내, captions 는 플랫폼별 업로드용 캡션으로 써라.\n"
        + json.dumps(info, ensure_ascii=False, indent=2)
    )


def _is_video_cut(cut: dict[str, Any]) -> bool:
    """동영상 클립이거나 Google Flow 결과 동영상이 연결된 컷인지."""
    return cut.get("kind") == "video" or bool(str(cut.get("flow_video_path") or "").strip())


def _image_file_part(p: Path) -> tuple[str, str] | None:
    try:
        if not p.exists():
            return None
        im = Image.open(p)
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((768, 768), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=78)
        return "image/jpeg", base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


def _cut_image_part(project_dir: Path | str | None, cut: dict[str, Any]) -> tuple[str, str] | None:
    """선택한 컷의 실제 이미지(동영상이면 추출 썸네일)를 멀티모달 입력용 JPEG base64 로 만든다."""
    if not project_dir:
        return None
    rel = cut.get("thumb") if cut.get("kind") == "video" and cut.get("thumb") else cut.get("file")
    if not rel:
        return None
    try:
        root = Path(project_dir).resolve()
        p = (Path(project_dir) / rel).resolve()
        if root not in p.parents or not p.exists():
            return None
        return _image_file_part(p)
    except Exception:  # noqa: BLE001
        return None


def _video_frame_parts(project_dir: Path | str | None, video_rel: str,
                       cut_id: str) -> list[tuple[str, str]]:
    """동영상(또는 Flow 결과 영상)에서 앞/중간 프레임 2장을 ffmpeg 로 추출해 비전 입력으로 만든다."""
    if not project_dir or not video_rel:
        return []
    try:
        root = Path(project_dir).resolve()
        src = (Path(project_dir) / video_rel).resolve()
        if root not in src.parents or not src.exists():
            return []
    except Exception:  # noqa: BLE001
        return []
    from .ffmpeg_utils import probe_media, run_ffmpeg
    try:
        dur = float(probe_media(src).get("duration") or 0.0)
    except Exception:  # noqa: BLE001
        dur = 0.0
    times = [max(dur * 0.20, 0.05), max(dur * 0.55, 0.15)] if dur > 0.5 else [0.05]
    work = Path(project_dir) / "work"
    work.mkdir(parents=True, exist_ok=True)
    parts: list[tuple[str, str]] = []
    for j, t in enumerate(times, 1):
        out = work / f"cutframe_{cut_id}_{j}.jpg"
        try:
            run_ffmpeg(["-y", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1",
                        "-vf", "scale='min(768,iw)':-2", "-q:v", "3", str(out)], timeout=60)
            part = _image_file_part(out)
            if part:
                parts.append(part)
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                out.unlink(missing_ok=True)
            except OSError:
                pass
    return parts


def _cut_image_parts(project_dir: Path | str | None, cut: dict[str, Any]) -> list[tuple[str, str, str]]:
    """컷 하나의 비전 입력 목록: [(라벨, mime, base64)] — 동영상/Flow 컷은 추가로 앞·중간 프레임 2장."""
    out: list[tuple[str, str, str]] = []
    part = _cut_image_part(project_dir, cut)
    if part:
        out.append(("대표 이미지", part[0], part[1]))
    flow_rel = str(cut.get("flow_video_path") or "").strip()
    if flow_rel:
        labels = ["Flow 영상 앞 프레임", "Flow 영상 중간 프레임"]
        frames = _video_frame_parts(project_dir, flow_rel, str(cut.get("id") or "cut"))
        for k, fp in enumerate(frames):
            out.append((labels[k] if k < len(labels) else f"Flow 영상 프레임 {k + 1}", fp[0], fp[1]))
    elif cut.get("kind") == "video" and cut.get("file"):
        labels = ["동영상 앞 프레임", "동영상 중간 프레임"]
        frames = _video_frame_parts(project_dir, str(cut["file"]), str(cut.get("id") or "cut"))
        for k, fp in enumerate(frames):
            out.append((labels[k] if k < len(labels) else f"동영상 프레임 {k + 1}", fp[0], fp[1]))
    return out


def _parse_llm_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ScriptError("LLM 응답에서 JSON을 찾지 못했습니다.")
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            raise ScriptError(f"LLM 응답 JSON 파싱 실패: {exc}") from exc
    raw_lines = data.get("lines") or []
    lines: list[dict[str, str]] = []
    for i, ln in enumerate(raw_lines[:15]):
        if isinstance(ln, str):
            t, txt = ("hook" if i == 0 else "cta" if i == len(raw_lines) - 1 else "body"), ln
        elif isinstance(ln, dict):
            t = ln.get("type") if ln.get("type") in ("hook", "body", "cta") else "body"
            txt = str(ln.get("text") or "").strip()
        else:
            continue
        txt = re.sub(r"\s+", " ", txt).strip()
        if txt:
            lines.append({"type": t, "text": txt})
    if not lines:
        raise ScriptError("LLM이 빈 대본을 반환했습니다.")
    tags = data.get("hashtags") or []
    hashtags = []
    for t in tags:
        t = str(t).strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t.replace(" ", "")
        hashtags.append(t)
    caps = data.get("captions") if isinstance(data.get("captions"), dict) else {}
    return {
        "lines": lines,
        "hashtags": hashtags[:8],
        "hook_title": str(data.get("hook_title") or "").strip(),
        "captions": caps,
    }


def _align_lines_to_cuts(llm_lines: list[dict[str, Any]], analysis: dict[str, Any],
                         photos: list[dict[str, Any]] | None, style: str) -> list[dict[str, Any]]:
    """LLM 대본 줄을 선택한 컷 수·순서에 1:1 로 맞춘다(photo_id 연결 · 부족분 보충)."""
    cuts = _selected_photos(photos)
    n = len(cuts)
    if n == 0:
        return llm_lines
    backup = generate_script_free(analysis, photos, style)["lines"]
    lines = [dict(ln) for ln in llm_lines if (ln.get("text") or "").strip()]
    if len(lines) > n:
        head = lines[:n - 1]
        tail = lines[n - 1:]
        last = dict(tail[-1])
        extra = " ".join(str(l.get("text") or "").strip() for l in tail[:-1] if l.get("text"))
        if extra and len(head) >= 2:
            head[-1] = dict(head[-1])
            head[-1]["text"] = (str(head[-1].get("text") or "").rstrip(" .") + " " + extra).strip()[:200]
        lines = head + [last]
    elif len(lines) < n:
        for i in range(len(lines), n):
            lines.append(dict(backup[i]))
    out: list[dict[str, Any]] = []
    for i, ln in enumerate(lines[:n]):
        t = "hook" if i == 0 else ("cta" if i == n - 1 else "body")
        out.append({"type": t, "text": re.sub(r"\s+", " ", str(ln.get("text") or "")).strip(),
                    "photo_id": cuts[i]["id"]})
    return out


def _ensure_memo_in_lines(lines: list[dict[str, Any]], clauses: list[str]) -> None:
    """특징 메모 핵심 문구가 빠짐없이 본문 줄에 직접 포함되게 보장한다."""
    if not clauses or not lines:
        return
    mids = lines[1:-1] if len(lines) >= 3 else lines
    if not mids:
        mids = lines
    for cl in clauses:
        norm_cl = re.sub(r"\s+", "", cl)
        joined = re.sub(r"\s+", "", " ".join(str(l.get("text") or "") for l in mids))
        if norm_cl in joined:
            continue
        tgt = min(mids, key=lambda l: len(str(l.get("text") or "")))
        txt = str(tgt.get("text") or "").rstrip(" .!")
        tgt["text"] = re.sub(r"\s+", " ", f"{txt}, {cl}.").strip()[:200]


def _finalize_script(out: dict[str, Any], analysis: dict[str, Any], photos: list[dict[str, Any]] | None,
                     hook_style: str | None) -> dict[str, Any]:
    """LLM/무료 결과 모두 1:1 컷 정렬 · hook_title(15자) · hashtags(6~8개) · captions 구조를 보장한다."""
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    f = detect_features(analysis, photos)
    if out.get("lines") and _selected_photos(photos):
        out["lines"] = _align_lines_to_cuts(out.get("lines") or [], analysis, photos, style)
        _ensure_memo_in_lines(out["lines"], parse_memo_clauses(analysis.get("memo") or ""))
    title = fit_hook_title(out.get("hook_title") or "") or build_hook_title(f, style)
    hashtags = _pad_hashtags(out.get("hashtags") or _build_hashtags(f), f)
    raw_caps = out.get("captions") if isinstance(out.get("captions"), dict) else {}
    free_caps = build_captions(f, title, hashtags, style)
    caps: dict[str, dict[str, Any]] = {}
    for key in ("instagram", "tiktok", "shorts"):
        base = free_caps[key]
        rc = raw_caps.get(key)
        cap_text, extra_tags = "", []
        if isinstance(rc, dict):
            cap_text = str(rc.get("caption") or "").strip()
            extra_tags = [str(t) for t in (rc.get("hashtags") or []) if str(t).strip()]
        elif isinstance(rc, str):
            cap_text = rc.strip()
        if not cap_text:
            cap_text = base["caption"]
        tags = extra_tags or base["hashtags"]
        tags = [t if t.startswith("#") else "#" + t.replace(" ", "") for t in tags if t][:8]
        tags = _pad_hashtags(tags, f)
        caps[key] = {"label": base["label"], "caption": cap_text, "hashtags": tags}
    out["hashtags"] = hashtags
    out["hook_title"] = title
    out["hook_style"] = style
    out["captions"] = caps
    return out


def gemini_model_candidates(configured: str | None) -> list[str]:
    """설정에 입력된 모델을 우선으로 하고, 404 폴백 후보를 중복 없이 뒤에 붙인다."""
    first = (configured or "").strip() or config.GEMINI_MODEL_FALLBACKS[0]
    out = [first]
    for m in config.GEMINI_MODEL_FALLBACKS:
        if m not in out:
            out.append(m)
    return out


def _is_gemini_model_unavailable(status_code: int, text: str) -> bool:
    """Google AI Studio 신규 키에서 폐기된 모델을 요청했을 때 오는 오류인지 판별한다."""
    if status_code == 404:
        return True
    low = (text or "").lower()
    if status_code == 400:
        return any(k in low for k in ("is no longer available", "no longer available to new users",
                                      "not found", "not exist", "not supported"))
    return False


async def _gemini_post_json(url: str, key: str, body: dict[str, Any]) -> httpx.Response:
    """Gemini generateContent POST (테스트에서 monkeypatch 할 수 있게 분리)."""
    async with httpx.AsyncClient(timeout=120) as client:
        return await client.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json=body)


async def _gemini_generate_with_fallback(key: str, models: list[str], body: dict[str, Any]) -> tuple[httpx.Response, str]:
    """models 순서대로 호출하고, 모델이 없을 때(HTTP 404)만 다음 후보로 폴백 재시도한다."""
    last_resp: httpx.Response | None = None
    last_model = models[0]
    for i, model in enumerate(models):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            r = await _gemini_post_json(url, key, body)
        except httpx.HTTPError as exc:
            raise ScriptError(f"Gemini 요청 실패: {exc}") from exc
        last_resp, last_model = r, model
        if r.status_code < 400:
            return r, model
        if _is_gemini_model_unavailable(r.status_code, r.text) and i < len(models) - 1:
            continue
        raise ScriptError(f"Gemini 오류 (HTTP {r.status_code}, 모델 {model}): {r.text[:300]}")
    if last_resp is None:
        raise ScriptError("Gemini 요청을 보내지 못했습니다.")
    raise ScriptError(f"Gemini 오류 (HTTP {last_resp.status_code}, 모델 {last_model}): {last_resp.text[:300]}")


async def generate_script_llm(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                              settings: dict[str, Any], hook_style: str | None = None,
                              project_dir: Path | str | None = None) -> dict[str, Any]:
    user_prompt = _build_user_prompt(analysis, photos, hook_style)
    cuts = _selected_photos(photos)
    images: list[tuple[int, str, str, str]] = []
    for i, cut in enumerate(cuts, 1):
        for label, mime, b64 in _cut_image_parts(project_dir, cut):
            images.append((i, label, mime, b64))
    if provider == "openai":
        key = config.get_api_key("openai", settings)
        if not key:
            raise ScriptError("OpenAI API 키가 설정되어 있지 않습니다. 설정 화면에서 입력하거나 무료 백코치 공식을 선택해 주세요.")
        model = settings.get("openai_model") or "gpt-4o-mini"
        if images:
            blocks: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
            for ci, label, mime, b64 in images:
                blocks.append({"type": "text", "text": f"컷 {ci} {label}"})
                blocks.append({"type": "image_url",
                               "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "low"}})
            user_content: Any = blocks
        else:
            user_content = user_prompt
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "temperature": 0.85,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": _SYSTEM_PROMPT},
                            {"role": "user", "content": user_content},
                        ],
                    },
                )
        except httpx.HTTPError as exc:
            raise ScriptError(f"OpenAI 요청 실패: {exc}") from exc
        if r.status_code >= 400:
            raise ScriptError(f"OpenAI 오류 (HTTP {r.status_code}): {r.text[:300]}")
        content = (((r.json().get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        out = _finalize_script(_parse_llm_json(content), analysis, photos, hook_style)
        out["provider"] = "openai"
        return out
    if provider == "gemini":
        key = config.get_api_key("gemini", settings)
        if not key:
            raise ScriptError("Gemini API 키가 설정되어 있지 않습니다. 설정 화면에서 입력하거나 무료 백코치 공식을 선택해 주세요.")
        models = gemini_model_candidates(settings.get("gemini_model"))
        parts: list[dict[str, Any]] = [{"text": user_prompt}]
        for ci, label, mime, b64 in images:
            parts.append({"text": f"컷 {ci} {label}"})
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})
        body = {
            "system_instruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
        }
        r, used_model = await _gemini_generate_with_fallback(key, models, body)
        data = r.json()
        try:
            rparts = data["candidates"][0]["content"]["parts"]
            content = "".join(p.get("text", "") for p in rparts)
        except (KeyError, IndexError) as exc:
            raise ScriptError(f"Gemini 응답 형식이 예상과 다릅니다: {str(data)[:200]}") from exc
        out = _finalize_script(_parse_llm_json(content), analysis, photos, hook_style)
        out["provider"] = "gemini"
        out["model"] = used_model
        return out
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


async def generate_script(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                          settings: dict[str, Any], hook_style: str | None = None,
                          project_dir: Path | str | None = None) -> dict[str, Any]:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    if provider == "free":
        out = generate_script_free(analysis, photos, style)
        out["provider"] = "free"
        return out
    if provider in ("openai", "gemini"):
        return await generate_script_llm(provider, analysis, photos, settings, style, project_dir=project_dir)
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


def script_full_text(lines: list[dict[str, Any]], hashtags: list[str] | None = None) -> str:
    body = "\n".join((ln.get("text") or "").strip() for ln in lines if (ln.get("text") or "").strip())
    if hashtags:
        body += "\n\n" + " ".join(hashtags)
    return body.strip()
