"""4단계 대본실 — 백코치 3단계 공식(호기심 훅 → 소구점 → 저장·댓글 CTA) 대본 생성.

무료 기본 엔진은 템플릿 규칙 기반, OpenAI/Gemini API 키가 있으면 LLM 으로 전환한다.
"""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from . import config


class ScriptError(RuntimeError):
    pass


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


def generate_script_free(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """백코치 3단계 공식 템플릿 대본."""
    f = detect_features(analysis, photos)
    region = f["region"]
    acom = f["accom_type"]
    lines: list[dict[str, str]] = []

    def add(kind: str, text: str) -> None:
        lines.append({"type": kind, "text": text})

    # ① 지역·숙소명 숨긴 호기심 훅
    if f["ocean"]:
        add("hook", "여기 어디인지 맞혀보세요. 바다가 통째로 보이는 숙소예요.")
    else:
        add("hook", "여기 어디인지 맞혀보세요. 아직 아무도 안 알려준 숨은 숙소예요.")
    add("hook", "지역도 숙소 이름도 아직은 비밀이에요.")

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

    # ③ 저장 · 댓글 유도 CTA
    if region:
        add("cta", f"정답은 바로 {region} {acom}! 저장해두고 댓글에 '{region}' 남겨주세요.")
    else:
        add("cta", f"정답은 {acom}! 나중에 가려면 저장해두고 댓글 남겨주세요.")

    # 해시태그
    tags: list[str] = ["#여행쇼츠", "#숙소추천"]
    if region:
        tags += [f"#{region}여행", f"#{region}숙소"]
    if f["pool"]:
        tags.append("#풀빌라추천" if "풀빌라" in acom else "#수영장숙소")
    if f["ocean"]:
        tags.append("#오션뷰숙소")
    if f["jacuzzi"]:
        tags.append("#자쿠지")
    if f["breakfast"]:
        tags.append("#조식포함")
    tags += ["#국내여행", "#힐링여행", "#커플여행"]
    seen: set[str] = set()
    hashtags = [t for t in tags if not (t in seen or seen.add(t))][:10]
    return {"lines": lines, "hashtags": hashtags}


_SYSTEM_PROMPT = (
    "너는 한국어 여행 숏폼(쇼츠/릴스) 대본 작가다. 조회수가 잘 나오는 '백코치 3단계 공식'을 따른다.\n"
    "① 지역·숙소명을 숨긴 호기심 훅 1~2문장 → ② 물·객실·시그니처(특징) 소구점 3~4문장 → ③ 저장·댓글 유도 CTA 1~2문장.\n"
    "규칙: 한 줄은 45자 이내의 말하듯 자연스러운 한국어 문장 하나. 이모지·해시태그·따옴표 강조 금지. 전체 7~8줄. "
    "지역과 숙소 이름은 CTA에서만 공개한다. 반드시 아래 JSON 형식만 출력한다.\n"
    '{"lines":[{"type":"hook","text":"..."},{"type":"body","text":"..."},{"type":"cta","text":"..."}],"hashtags":["#여행","#숙소"]}'
)


def _build_user_prompt(analysis: dict[str, Any], photos: list[dict[str, Any]] | None = None) -> str:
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
    }
    return "아래 숙소 정보로 쇼츠 대본 JSON을 만들어라.\n" + json.dumps(info, ensure_ascii=False, indent=2)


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
    return {"lines": lines, "hashtags": hashtags[:10]}


async def generate_script_llm(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                              settings: dict[str, Any]) -> dict[str, Any]:
    user_prompt = _build_user_prompt(analysis, photos)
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
        out = _parse_llm_json(content)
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
        out = _parse_llm_json(content)
        out["provider"] = "gemini"
        return out
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


async def generate_script(provider: str, analysis: dict[str, Any], photos: list[dict[str, Any]],
                          settings: dict[str, Any]) -> dict[str, Any]:
    if provider == "free":
        out = generate_script_free(analysis, photos)
        out["provider"] = "free"
        return out
    if provider in ("openai", "gemini"):
        return await generate_script_llm(provider, analysis, photos, settings)
    raise ScriptError(f"지원하지 않는 대본 제공자입니다: {provider}")


def script_full_text(lines: list[dict[str, Any]], hashtags: list[str] | None = None) -> str:
    body = "\n".join((ln.get("text") or "").strip() for ln in lines if (ln.get("text") or "").strip())
    if hashtags:
        body += "\n\n" + " ".join(hashtags)
    return body.strip()
