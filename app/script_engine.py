"""4단계 대본실 — 백코치 3단계 공식(호기심 훅 → 소구점 → 저장·댓글 CTA) 대본 생성.

무료 기본 엔진은 템플릿 규칙 기반, OpenAI/Gemini API 키가 있으면 LLM 으로 전환한다.

100만 뷰 바이럴 공식 반영:
- 5가지 바이럴 훅 스타일 프리셋(호기심 갭 · POV 시점 · 숫자·가성비 · 공감·감성 · 반전·주의)
- 선택한 훅 스타일에 맞춰 오프닝 타이틀(15자 이내) · 3단계 대본 · 댓글/저장 CTA 생성
- 플랫폼별 업로드 캡션(인스타그램 릴스 / 틱톡 / 유튜브 쇼츠) + 핵심 해시태그 6~8개 생성
"""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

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
# 무료 대본 엔진 (훅 스타일별 3단계 공식)
# --------------------------------------------------------------------------- #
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


def generate_script_free(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None,
                         hook_style: str | None = None) -> dict[str, Any]:
    """훅 스타일별 백코치 3단계 공식 템플릿 대본 + 오프닝 타이틀 + 플랫폼 캡션."""
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    f = detect_features(analysis, photos)
    lines: list[dict[str, str]] = []

    def add(kind: str, text: str) -> None:
        lines.append({"type": kind, "text": text})

    # ① 훅 (선택한 바이럴 훅 스타일)
    for h in _hook_lines(f, style):
        add("hook", h)

    # ② 물 · 객실 · 특징 소구점
    if f["pool"]:
        pool_name = "인피니티 수영장" if f["infinity"] else "수영장"
        add("body", f"눈앞에 펼쳐진 {pool_name}, 물빛이 진짜 예술이에요.")
    if f["ocean"]:
        add("body", "노을 질 땐 바다가 그대로 한 폭의 풍경이 돼요.")
    add("body", "객실에 누우면 정면으로 오션뷰가 펼쳐져요." if f["ocean"] else "객실은 깔끔하고 아늑해서 푹 쉬어지더라고요.")
    if f["jacuzzi"] and f["breakfast"]:
        add("body", "밤엔 야외 자쿠지에 몸을 담그고, 아침엔 테라스에서 조식을 즐겨요.")
    elif f["jacuzzi"]:
        add("body", "밤엔 야외 자쿠지에 몸을 담그면 피로가 싹 풀려요.")
    elif f["breakfast"]:
        add("body", "아침엔 테라스에서 조식 한 상, 여유가 그대로 느껴져요.")
    elif f["bbq"]:
        add("body", "저녁엔 바베큐 파티까지, 하루가 짧게 느껴져요.")
    elif f["private"]:
        add("body", "독채라 우리끼리 온전히 쉴 수 있어요.")
    if style == "number" and f["price"]:
        add("body", f"주말 1박 {f['price']}대면 가성비는 거의 최고예요.")
    if style == "twist":
        if f["price"]:
            add("body", f"특히 성수기 주말 {f['price']} 요금은 조기 마감되니 예약 전 꼭 확인하세요.")
        else:
            add("body", "특히 성수기 주말은 조기 마감되니 예약 전 날짜와 조건 꼭 확인하세요.")

    # ③ 저장 · 댓글 유도 CTA
    add("cta", _cta_line(f, style))

    title = build_hook_title(f, style)
    hashtags = _build_hashtags(f)
    captions = build_captions(f, title, hashtags, style)
    return {
        "lines": lines,
        "hashtags": hashtags,
        "hook_title": title,
        "hook_style": style,
        "captions": captions,
    }


_SYSTEM_PROMPT = (
    "너는 한국어 여행 숏폼(쇼츠/릴스/틱톡) 대본 작가다. 조회수가 잘 나오는 '백코치 3단계 공식'을 따른다.\n"
    "① 지역·숙소명을 숨긴 훅 1~2문장 → ② 물·객실·시그니처(특징) 소구점 3~4문장 → ③ 저장·댓글 유도 CTA 1~2문장.\n"
    "규칙: 한 줄은 45자 이내의 말하듯 자연스러운 한국어 문장 하나. 이모지·해시태그·따옴표 강조 금지. 전체 7~8줄. "
    "지역과 숙소 이름은 CTA에서만 공개한다.\n"
    "훅 스타일을 반드시 따르라 — 호기심 갭(curiosity): 정체·지역을 숨겨 궁금증 유발 / POV(pov): 'POV:' 1인칭 시점 / "
    "숫자·가성비(number): 가격·숫자 강조 / 공감·감성(emotion): 휴식·힐링 감정 자극 / 반전·주의(twist): 예약 전 주의점.\n"
    "hook_title 은 화면에 크게 띄울 오프닝 훅 타이틀로, 공백 포함 15자 이내의 짧고 강한 문구다.\n"
    "hashtags 는 핵심 해시태그 6~8개, captions 는 인스타그램 릴스·틱톡·유튜브 쇼츠에 그대로 붙여넣을 업로드 캡션이다.\n"
    "반드시 아래 JSON 형식만 출력한다.\n"
    '{"hook_title":"15자 이내 훅 타이틀","lines":[{"type":"hook","text":"..."},{"type":"body","text":"..."},'
    '{"type":"cta","text":"..."}],"hashtags":["#여행","#숙소"],'
    '"captions":{"instagram":"캡션 문장","tiktok":"캡션 문장","shorts":"캡션 문장"}}'
)


def _build_user_prompt(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None,
                       hook_style: str | None = None) -> str:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    meta = hook_style_meta(style)
    f = detect_features(analysis, photos)
    tag_counts: dict[str, int] = {}
    for p in photos or []:
        if p.get("selected") and not p.get("excluded"):
            tag_counts[p.get("tag", "기타")] = tag_counts.get(p.get("tag", "기타"), 0) + 1
    info = {
        "숙소명(참고용, 훅에서는 숨김)": _clean_title(analysis.get("title") or ""),
        "지역(CTA에서만 공개)": f["region"] or "미상",
        "소개": analysis.get("description") or "",
        "숙소 특징 메모": analysis.get("memo") or "",
        "사진 구성": tag_counts,
        "추정 특징": {k: f[k] for k in ("pool", "infinity", "ocean", "jacuzzi", "breakfast", "private", "bbq", "price") if f[k]},
        "선택한 훅 스타일": {"id": style, "label": meta["label"], "설명": meta["desc"], "예시": meta["examples"]},
    }
    return ("아래 숙소 정보와 훅 스타일로 쇼츠 대본 JSON을 만들어라. "
            "hook_title 은 15자 이내, captions 는 플랫폼별 업로드용 캡션으로 써라.\n"
            + json.dumps(info, ensure_ascii=False, indent=2))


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


def _finalize_script(out: dict[str, Any], analysis: dict[str, Any], photos: list[dict[str, Any]] | None,
                     hook_style: str | None) -> dict[str, Any]:
    """LLM/무료 결과 모두 hook_title(15자) · hashtags(6~8개) · captions 구조를 보장한다."""
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    f = detect_features(analysis, photos)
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


async def generate_script_llm(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                              settings: dict[str, Any], hook_style: str | None = None) -> dict[str, Any]:
    user_prompt = _build_user_prompt(analysis, photos, hook_style)
    if provider == "openai":
        key = config.get_api_key("openai", settings)
        if not key:
            raise ScriptError("OpenAI API 키가 설정되어 있지 않습니다. 설정 화면에서 입력하거나 무료 백코치 공식을 선택해 주세요.")
        model = settings.get("openai_model") or "gpt-4o-mini"
        try:
            async with httpx.AsyncClient(timeout=90) as client:
                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "temperature": 0.85,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": _SYSTEM_PROMPT},
                            {"role": "user", "content": user_prompt},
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
        model = settings.get("gemini_model") or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
        }
        try:
            async with httpx.AsyncClient(timeout=90) as client:
                r = await client.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json=body)
        except httpx.HTTPError as exc:
            raise ScriptError(f"Gemini 요청 실패: {exc}") from exc
        if r.status_code >= 400:
            raise ScriptError(f"Gemini 오류 (HTTP {r.status_code}): {r.text[:300]}")
        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            content = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError) as exc:
            raise ScriptError(f"Gemini 응답 형식이 예상과 다릅니다: {str(data)[:200]}") from exc
        out = _finalize_script(_parse_llm_json(content), analysis, photos, hook_style)
        out["provider"] = "gemini"
        return out
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


async def generate_script(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                          settings: dict[str, Any], hook_style: str | None = None) -> dict[str, Any]:
    style = hook_style if hook_style in HOOK_STYLE_IDS else config.DEFAULT_HOOK_STYLE
    if provider == "free":
        out = generate_script_free(analysis, photos, style)
        out["provider"] = "free"
        return out
    if provider in ("openai", "gemini"):
        return await generate_script_llm(provider, analysis, photos, settings, style)
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


def script_full_text(lines: list[dict[str, Any]], hashtags: list[str] | None = None) -> str:
    body = "\n".join((ln.get("text") or "").strip() for ln in lines if (ln.get("text") or "").strip())
    if hashtags:
        body += "\n\n" + " ".join(hashtags)
    return body.strip()
