"""v1.4.0 Google Flow(Veo) 연동 도우미.

- 컷 이미지를 OpenAI GPT / Gemini 비전 API 로 보내 **Google Flow Image-to-Video 에 바로 붙여넣는
  영문 모션 프롬프트**를 생성한다. (키가 없으면 장면 태그·컷 메모 기반 기본 영문 프롬프트 + 키 연결 안내)
- 분석실의 AI 비전 사진 분류·리뷰 소구점 요약에서도 같은 비전 호출(`vision_call`)을 재사용한다.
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

from . import config, script_engine


class FlowHelperError(RuntimeError):
    pass


# 장면 태그별 기본 영문 모션 묘사 (키가 없을 때도 붙여넣기 좋은 고퀄 프롬프트가 나오도록)
SCENE_MOTION_EN: dict[str, tuple[str, str]] = {
    "야외 수영장": (
        "A serene outdoor infinity pool overlooking the sea, turquoise water meeting the horizon",
        "gentle ripples spread across the pool surface as sunlight shimmers and sparkles on the water, "
        "a soft breeze stirs the palm leaves in the background",
    ),
    "실내 온수풀": (
        "A cozy indoor heated pool with warm water and soft ambient lighting",
        "delicate steam rises and drifts slowly above the warm water, light ripples move across the surface, "
        "subtle reflections dance on the ceiling and walls",
    ),
    "객실/침실": (
        "A cozy resort bedroom with a plush bed and a large window opening to the view",
        "sheer curtains sway softly in the breeze, warm morning sunlight slowly shifts across the bedding, "
        "gentle dust motes float in the sunbeam",
    ),
    "오션뷰/전망": (
        "A breathtaking ocean view from a resort terrace, blue sea stretching to the horizon",
        "ocean waves roll gently toward the shore, soft clouds drift across the sky, "
        "sunlight glitters on the water as the breeze moves through the scene",
    ),
    "자쿠지/스파": (
        "A private open-air jacuzzi/spa at a luxury resort at dusk",
        "warm steam curls upward from the water, tiny ripples shimmer with reflected evening light, "
        "a gentle breeze rustles nearby foliage",
    ),
    "테라스/조식": (
        "A sunlit resort terrace table set with a fresh breakfast and coffee",
        "a light breeze moves the tablecloth and napkins, steam rises softly from the coffee cup, "
        "dappled sunlight shifts through the leaves overhead",
    ),
    "외관/야경": (
        "The elegant exterior of a resort villa glowing at night",
        "warm lights twinkle softly, reflections shimmer on the water, a gentle breeze moves the trees, "
        "the sky glows with a rich twilight gradient",
    ),
    "기타": (
        "A beautiful travel accommodation scene captured in natural light",
        "subtle natural motion in the breeze and soft shifting sunlight bring the still frame to life",
    ),
}

CAMERA_PROMPT_EN: dict[str, str] = {
    "zoom_in": "slow cinematic push in",
    "zoom_out": "slow cinematic pull back",
    "pan_lr": "smooth horizontal pan",
    "drone_up": "rising crane/drone shot",
    "handheld_walk": "handheld walking shot with gentle natural shake",
}

FLOW_PROMPT_SYSTEM = (
    "You are an expert cinematographer and prompt engineer for Google Flow (Veo) Image-to-Video. "
    "Given a reference image of a travel-shorts cut, write ONE ready-to-paste English motion prompt "
    "that animates the still image into a realistic 9:16 vertical vacation video. "
    "Describe subject movement, water ripples, light shimmer, curtain or steam movement as appropriate, "
    "and a cinematic camera move. Output JSON only: {\"prompt\": \"...\"}"
)

FLOW_PROMPT_USER = (
    "Write a Google Flow (Veo) image-to-video prompt for this cut of a Korean travel short.\n"
    "Rules:\n"
    "- English only, one paragraph, 45-90 words, no markdown, no quotes around it.\n"
    "- Start by describing what is actually visible in the reference image (do not invent facilities).\n"
    "- Include subject motion, ambient motion (water ripples, shimmering light, swaying curtains, rising steam), "
    "a cinematic camera move, and vertical 9:16 framing.\n"
    "- Mention mood/lighting and 'photorealistic', end with 'no text, no watermark'.\n"
    "Cut info: {info}\n"
    "Return JSON: {{\"prompt\": \"...\"}}"
)


def available_llm_provider(settings: dict[str, Any] | None) -> str:
    """설정에서 사용할 수 있는 비전 LLM 제공자(openai → gemini 우선순위)를 고른다."""
    s = settings or {}
    pref = str(s.get("llm_provider") or "").strip()
    has_o = bool(config.get_api_key("openai", s))
    has_g = bool(config.get_api_key("gemini", s))
    if pref == "openai" and has_o:
        return "openai"
    if pref == "gemini" and has_g:
        return "gemini"
    if has_o:
        return "openai"
    if has_g:
        return "gemini"
    return ""


def image_b64(path: Path | str, max_side: int = 768) -> tuple[str, str] | None:
    """이미지 파일 → 비전 입력용 (mime, base64) JPEG."""
    try:
        p = Path(path)
        if not p.exists():
            return None
        im = Image.open(p)
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_side, max_side), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=78)
        return "image/jpeg", base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


async def vision_call(settings: dict[str, Any], prompt: str, images: list[tuple[str, str]],
                      system: str | None = None, *, temperature: float = 0.7) -> tuple[str, str]:
    """OpenAI/Gemini 비전 호출(공통). 반환: (응답 텍스트, 사용한 provider)."""
    provider = available_llm_provider(settings)
    if not provider:
        raise FlowHelperError("API 키가 없습니다.")
    if provider == "openai":
        key = config.get_api_key("openai", settings)
        model = str(settings.get("openai_model") or "gpt-4o-mini")
        blocks: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for mime, b64 in images:
            blocks.append({"type": "image_url",
                           "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "low"}})
        messages: list[dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": blocks})
        body: dict[str, Any] = {"model": model, "temperature": temperature, "messages": messages}
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                r = await client.post("https://api.openai.com/v1/chat/completions",
                                      headers={"Authorization": f"Bearer {key}",
                                               "Content-Type": "application/json"}, json=body)
        except httpx.HTTPError as exc:
            raise FlowHelperError(f"OpenAI 요청 실패: {exc}") from exc
        if r.status_code >= 400:
            raise FlowHelperError(f"OpenAI 오류 (HTTP {r.status_code}): {r.text[:240]}")
        content = (((r.json().get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        return content, "openai"
    # Gemini (모델 404 시 script_engine 의 폴백 후보를 순서대로 재시도)
    key = config.get_api_key("gemini", settings)
    models = script_engine.gemini_model_candidates(settings.get("gemini_model"))
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for mime, b64 in images:
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})
    body_g: dict[str, Any] = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": temperature},
    }
    if system:
        body_g["system_instruction"] = {"parts": [{"text": system}]}
    try:
        r, _used = await script_engine._gemini_generate_with_fallback(key, models, body_g)
    except script_engine.ScriptError as exc:
        raise FlowHelperError(str(exc)) from exc
    try:
        data = r.json()
        rparts = data["candidates"][0]["content"]["parts"]
        content = "".join(p.get("text", "") for p in rparts)
    except (KeyError, IndexError, ValueError) as exc:
        raise FlowHelperError("Gemini 응답 형식이 예상과 다릅니다.") from exc
    return content, "gemini"


def _parse_json_object(text: str) -> dict[str, Any]:
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    try:
        data = json.loads(t)
        return data if isinstance(data, dict) else {"value": data}
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
                return data if isinstance(data, dict) else {"value": data}
            except json.JSONDecodeError:
                pass
    return {}


def _clean_flow_text(s: str) -> str:
    s = re.sub(r"^```[a-zA-Z]*\s*", "", str(s or "").strip())
    s = re.sub(r"\s*```$", "", s).strip().strip('"').strip()
    s = re.sub(r"\s+", " ", s)
    return s[:900]


def build_template_flow_prompt(photo: dict[str, Any], analysis: dict[str, Any] | None = None) -> str:
    """API 키가 없을 때도 장면 태그·컷 메모·카메라 무빙으로 만드는 기본 영문 Google Flow 프롬프트."""
    scene = str(photo.get("scene_type") or "기타")
    if scene not in SCENE_MOTION_EN:
        scene = "기타"
    subject, motion = SCENE_MOTION_EN[scene]
    cam = CAMERA_PROMPT_EN.get(str(photo.get("camera") or "zoom_in"), "slow cinematic push in")
    mood = ""
    analysis = analysis or {}
    title = str(analysis.get("title") or "").strip()
    if title and re.search(r"[A-Za-z]", title):
        mood = f" Setting: {title}."
    hint = str(photo.get("caption_hint") or "").strip()
    hint_en = f" ({hint})" if hint and re.search(r"[A-Za-z]", hint) else ""
    return (
        f"{subject}{hint_en}.{mood} {motion}. Camera: {cam}, smooth and steady, vertical 9:16 framing. "
        "Warm cinematic golden-hour lighting, gentle breeze, soft shimmering light, shallow depth of field, "
        "photorealistic, high detail, 24fps film look. Keep the composition faithful to the reference image. "
        "No text, no watermark."
    )


async def generate_flow_prompt(photo: dict[str, Any], analysis: dict[str, Any] | None,
                               settings: dict[str, Any], project_dir: Path | str,
                               cut_index: int | None = None) -> dict[str, Any]:
    """컷 1개의 Google Flow 프롬프트를 생성한다. 반환: {prompt, source, notice}."""
    settings = settings or {}
    analysis = analysis or {}
    provider = available_llm_provider(settings)
    template = build_template_flow_prompt(photo, analysis)
    if not provider:
        return {
            "prompt": template,
            "source": "template",
            "notice": ("OpenAI/Gemini API 키가 없어 장면 태그·컷 메모 기반 기본 프롬프트로 만들었어요. "
                       "설정에서 키를 연결하면 사진을 직접 보고 훨씬 정교한 Flow 프롬프트를 만들어요."),
            "provider": "",
        }
    # 참조 이미지: Flow 영상이 연결돼 있으면 그 썸네일, 아니면 원본 사진
    root = Path(project_dir)
    img_rel = ""
    if photo.get("flow_video_thumb") and (root / str(photo["flow_video_thumb"])).exists():
        img_rel = str(photo["flow_video_thumb"])
    elif photo.get("kind") == "video" and photo.get("thumb"):
        img_rel = str(photo["thumb"])
    else:
        img_rel = str(photo.get("file") or "")
    part = image_b64(root / img_rel) if img_rel else None
    images = [part] if part else []
    info = {
        "cut": (cut_index + 1) if isinstance(cut_index, int) else None,
        "scene_type": photo.get("scene_type") or "기타",
        "caption_hint": photo.get("caption_hint") or "",
        "category": photo.get("tag") or "",
        "camera_move": photo.get("camera") or "zoom_in",
        "accommodation": str(analysis.get("title") or ""),
    }
    prompt = FLOW_PROMPT_USER.format(info=json.dumps(info, ensure_ascii=False))
    try:
        text, used = await vision_call(settings, prompt, images, FLOW_PROMPT_SYSTEM, temperature=0.6)
        data = _parse_json_object(text)
        out = _clean_flow_text(str(data.get("prompt") or ""))
        if not out:
            out = _clean_flow_text(text)
        if len(out) < 25:
            raise FlowHelperError("LLM이 빈 프롬프트를 반환했습니다.")
        return {"prompt": out, "source": used, "notice": "", "provider": used}
    except Exception as exc:  # noqa: BLE001
        return {
            "prompt": template,
            "source": "template-fallback",
            "notice": (f"AI 프롬프트 생성에 실패해 기본 프롬프트로 대체했어요 ({exc}). "
                       "설정의 OpenAI/Gemini 키와 모델을 확인해 주세요."),
            "provider": provider,
        }
