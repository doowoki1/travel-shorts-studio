"""AI 여행 쇼츠 스튜디오 — FastAPI 백엔드 + 정적 SPA.

실행: uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import asyncio
import copy
import re
import time
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, analyzer, composer, config, overlays, script_engine, store, tts_engine, video_adapters, video_engine
from .ffmpeg_utils import FFmpegNotFoundError, find_ffmpeg, find_ffprobe

config.PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
config.CACHE_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="AI 여행 쇼츠 스튜디오", version=__version__)


# --------------------------------------------------------------------------- #
# 응답 직렬화 도우미
# --------------------------------------------------------------------------- #
def _media_url(pid: str, rel: str | None) -> str | None:
    if not rel:
        return None
    try:
        p = store.project_dir(pid) / rel
        v = int(p.stat().st_mtime) if p.exists() else 0
    except (ValueError, OSError):
        v = 0
    return f"/media/{pid}/{rel}?v={v}"


def project_public(project: dict[str, Any]) -> dict[str, Any]:
    pid = project["id"]
    p = copy.deepcopy(project)
    for ph in p.get("photos") or []:
        ph["url"] = _media_url(pid, ph.get("file"))
    v = p.get("video") or {}
    for c in v.get("clips") or []:
        c["url"] = _media_url(pid, c.get("file"))
    t = p.get("tts") or {}
    t["audio_url"] = _media_url(pid, t.get("audio_file"))
    t["audio_preview_url"] = _media_url(pid, t.get("audio_preview"))
    if p.get("final"):
        p["final"]["url"] = _media_url(pid, p["final"].get("file"))
    p["urls"] = {
        "download_final": f"/api/projects/{pid}/final/download",
        "srt": f"/api/projects/{pid}/subs/srt",
        "ass": f"/api/projects/{pid}/subs/ass",
    }
    p["texts"] = {
        "script": script_engine.script_full_text(p.get("script", {}).get("lines") or [],
                                                 p.get("script", {}).get("hashtags") or []),
        "hashtags": " ".join(p.get("script", {}).get("hashtags") or []),
    }
    return p


def _load(pid: str) -> dict[str, Any]:
    p = store.load_project(pid)
    if not p:
        raise HTTPException(status_code=404, detail="프로젝트를 찾을 수 없습니다.")
    return p


def _safe_name(s: str) -> str:
    return re.sub(r"[^\w가-힣-]+", "_", s or "shorts")[:40] or "shorts"


# --------------------------------------------------------------------------- #
# 기본 페이지 / 상태
# --------------------------------------------------------------------------- #
@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    ff, ff_src = find_ffmpeg()
    fp, fp_src = find_ffprobe()
    font = overlays.find_font_path()
    return {
        "ok": bool(ff),
        "version": __version__,
        "ffmpeg": {"found": bool(ff), "path": ff or "", "source": ff_src},
        "ffprobe": {"found": bool(fp), "path": fp or "", "source": fp_src},
        "font": str(font) if font else "",
        "data_dir": str(config.DATA_DIR),
        "video": {"width": config.VIDEO_W, "height": config.VIDEO_H, "fps": config.FPS},
        "sample_count": len(list(config.SAMPLES_DIR.glob("*.png"))) if config.SAMPLES_DIR.exists() else 0,
    }


# --------------------------------------------------------------------------- #
# 설정 (API 키)
# --------------------------------------------------------------------------- #
class SettingsPatch(BaseModel):
    video_provider: str | None = None
    llm_provider: str | None = None
    tts_provider: str | None = None
    openai_model: str | None = None
    gemini_model: str | None = None
    veo_model: str | None = None
    default_voice: str | None = None
    default_rate: float | None = None
    remove_silence: bool | None = None
    max_chars: int | None = None
    api_keys: dict[str, str] | None = None
    clear_keys: list[str] | None = None


@app.get("/api/settings")
async def get_settings():
    return config.public_settings()


@app.put("/api/settings")
async def put_settings(patch: SettingsPatch):
    data = patch.model_dump(exclude_none=True)
    keys = data.pop("api_keys", None) or {}
    clear = data.pop("clear_keys", None) or []
    # 빈 문자열로 들어온 키는 "변경 없음"으로 취급
    keys = {k: v for k, v in keys.items() if v is not None and str(v).strip() != ""}
    if "video_provider" in data and data["video_provider"] not in ("free", "veo", "kling", "runway"):
        raise HTTPException(status_code=400, detail="알 수 없는 영상 제공자입니다.")
    if "llm_provider" in data and data["llm_provider"] not in ("free", "openai", "gemini"):
        raise HTTPException(status_code=400, detail="알 수 없는 대본 제공자입니다.")
    if "tts_provider" in data and data["tts_provider"] not in config.TTS_PROVIDERS:
        raise HTTPException(status_code=400, detail="알 수 없는 TTS 제공자입니다.")
    if "max_chars" in data:
        data["max_chars"] = int(min(max(int(data["max_chars"]), 8), 22))
    if "default_rate" in data:
        data["default_rate"] = float(min(max(float(data["default_rate"]), 0.7), 1.8))
    if keys:
        config.save_settings({"api_keys": keys})
    if data:
        config.save_settings(data)
    if clear:
        config.clear_api_keys(clear)
        config.save_settings({"api_keys": {c: "" for c in clear if c in config.API_KEY_FIELDS}})
    return config.public_settings()


# --------------------------------------------------------------------------- #
# 프로젝트 CRUD
# --------------------------------------------------------------------------- #
class ProjectCreate(BaseModel):
    title: str | None = None


class ProjectPatch(BaseModel):
    title: str | None = None
    memo: str | None = None


@app.get("/api/projects")
async def api_list_projects():
    return {"projects": store.list_projects()}


@app.post("/api/projects")
async def api_create_project(payload: ProjectCreate | None = Body(default=None)):
    title = (payload.title if payload else None) or "새 여행 쇼츠"
    p = store.new_project(title)
    return project_public(p)


@app.post("/api/projects/sample")
async def api_sample_project():
    p = store.new_project(analyzer.SAMPLE_TITLE)
    d = store.project_dir(p["id"])
    try:
        data = analyzer.create_sample_project_data(d)
    except analyzer.AnalyzeError as exc:
        store.delete_project(p["id"])
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    p["analysis"] = data["analysis"]
    p["photos"] = data["photos"]
    p["stage"] = "photos"
    store.save_project(p)
    return {"project": project_public(p)}


@app.get("/api/projects/{pid}")
async def api_get_project(pid: str):
    return {"project": project_public(_load(pid))}


@app.patch("/api/projects/{pid}")
async def api_patch_project(pid: str, payload: ProjectPatch):
    p = _load(pid)
    if payload.title is not None:
        t = payload.title.strip()
        p["title"] = t[:80] or p["title"]
    if payload.memo is not None:
        p["analysis"]["memo"] = payload.memo.strip()[:2000]
    store.save_project(p)
    return {"project": project_public(p)}


@app.delete("/api/projects/{pid}")
async def api_delete_project(pid: str):
    _load(pid)
    store.delete_project(pid)
    return {"ok": True}


# --------------------------------------------------------------------------- #
# 1단계 분석실
# --------------------------------------------------------------------------- #
class AnalyzeRequest(BaseModel):
    url: str = ""
    memo: str | None = None


@app.post("/api/projects/{pid}/analyze")
async def api_analyze(pid: str, payload: AnalyzeRequest):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    if payload.memo is not None:
        p["analysis"]["memo"] = payload.memo.strip()[:2000]
    try:
        res = await analyzer.analyze_url(payload.url, p["analysis"].get("memo", ""), project_dir)
    except analyzer.AnalyzeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    a = p["analysis"]
    a["warnings"] = a.get("warnings") or []
    if res.get("blocked"):
        a["blocked"] = True
        a["message"] = res.get("message", "")
        a["url"] = res.get("url") or payload.url
        store.save_project(p)
        return {"project": project_public(p), "result": res}
    if res["status"] in ("ok", "empty"):
        a["blocked"] = False
        a["url"] = res.get("url") or payload.url
        a["site_name"] = res.get("site_name") or a.get("site_name") or ""
        a["title"] = res.get("title") or a.get("title") or _default_title(pid)
        if res.get("description"):
            a["description"] = res["description"]
        a["source"] = "url" if res.get("photos") else a.get("source")
        a["message"] = res.get("message") or ""
        a["region"] = script_engine.detect_region(a)
        existing = p.get("photos") or []
        new_photos = res.get("photos") or []
        start_order = len(existing)
        for i, ph in enumerate(new_photos):
            ph["order"] = start_order + i + 1
            existing.append(ph)
        p["photos"] = existing
        if existing:
            p["stage"] = "photos"
        if not p["title"] or p["title"] == "새 여행 쇼츠":
            p["title"] = a.get("title") or p["title"]
        store.save_project(p)
    return {"project": project_public(p), "result": res}


def _default_title(pid: str) -> str:
    return "여행 숙소 쇼츠"


@app.post("/api/projects/{pid}/upload")
async def api_upload(pid: str, files: list[UploadFile] = File(...), memo: str | None = Form(default=None)):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    if memo is not None:
        p["analysis"]["memo"] = memo.strip()[:2000]
    photos = p.get("photos") or []
    if len(photos) + len(files) > 20:
        raise HTTPException(status_code=400, detail="사진은 프로젝트당 최대 20장까지 보관할 수 있습니다.")
    added = 0
    for f in files:
        data = await f.read()
        if not data:
            continue
        try:
            ph = analyzer.upload_photo(f.filename or "photo.jpg", data, project_dir, len(photos) + 1)
        except analyzer.AnalyzeError as exc:
            raise HTTPException(status_code=400, detail=f"{f.filename}: {exc}") from exc
        photos.append(ph)
        added += 1
    p["photos"] = photos
    a = p["analysis"]
    if added:
        if not a.get("source"):
            a["source"] = "upload"
        a["blocked"] = False
        a["message"] = f"사진 {added}장이 추가되었습니다. 사진방에서 순서와 컷 옵션을 정해 보세요."
        if not p["title"] or p["title"] == "새 여행 쇼츠":
            p["title"] = "여행 숙소 쇼츠"
        a["region"] = script_engine.detect_region(a)
        p["stage"] = "photos"
    store.save_project(p)
    return {"project": project_public(p), "added": added}


# --------------------------------------------------------------------------- #
# 2단계 사진방
# --------------------------------------------------------------------------- #
class PhotosPatch(BaseModel):
    photos: list[dict[str, Any]]
    memo: str | None = None


PHOTO_FIELDS = ("tag", "selected", "camera", "effect", "people", "excluded", "duration")


@app.patch("/api/projects/{pid}/photos")
async def api_patch_photos(pid: str, payload: PhotosPatch):
    p = _load(pid)
    if payload.memo is not None:
        p["analysis"]["memo"] = payload.memo.strip()[:2000]
    by_id = {ph["id"]: ph for ph in p.get("photos") or []}
    ordered: list[dict[str, Any]] = []
    for idx, incoming in enumerate(payload.photos, 1):
        cur = by_id.get(str(incoming.get("id")))
        if not cur:
            continue
        for f in PHOTO_FIELDS:
            if f in incoming:
                cur[f] = incoming[f]
        cur["tag"] = cur.get("tag") if cur.get("tag") in ("물", "객실", "시그니처", "기타") else "기타"
        cur["camera"] = cur.get("camera") if cur.get("camera") in video_engine.CAMERA_MOVES else "zoom_in"
        cur["effect"] = cur.get("effect") if cur.get("effect") in video_engine.EFFECTS else "none"
        cur["people"] = bool(cur.get("people"))
        cur["excluded"] = bool(cur.get("excluded"))
        cur["selected"] = bool(cur.get("selected")) and not cur["excluded"]
        cur["order"] = idx
        try:
            cur["duration"] = video_engine.clamp_duration(float(cur.get("duration", config.SAMPLE_DURATION)))
        except (TypeError, ValueError):
            cur["duration"] = config.SAMPLE_DURATION
        ordered.append(cur)
    # payload 에 언급되지 않은 사진(있다면)은 뒤에 붙임
    seen = {ph["id"] for ph in ordered}
    for ph in p.get("photos") or []:
        if ph["id"] not in seen:
            ph["order"] = len(ordered) + 1
            ordered.append(ph)
    p["photos"] = ordered
    p["analysis"]["region"] = script_engine.detect_region(p["analysis"])
    # 사진 옵션이 바뀌면 기존 클립은 오래된 것 → 다음 생성에서 갱신됨
    store.save_project(p)
    return {"project": project_public(p)}


@app.post("/api/projects/{pid}/photos/confirm")
async def api_confirm_photos(pid: str):
    p = _load(pid)
    photos = composer.selected_photos(p)
    if len(photos) == 0:
        raise HTTPException(status_code=400, detail="최소 1장 이상 선택해 주세요. 추천은 물 3장 → 객실 2장 → 시그니처 2장(총 7장)입니다.")
    if len(photos) > 9:
        raise HTTPException(status_code=400, detail=f"한 번에 최대 9컷까지 선택할 수 있습니다. (현재 {len(photos)}컷 선택됨)")
    if len(photos) < 3:
        raise HTTPException(status_code=400, detail="쇼츠를 만들려면 최소 3컷이 필요합니다. 추천은 7~9컷이에요.")
    p["stage"] = "video"
    store.save_project(p)
    warning = ""
    if len(photos) < 7:
        warning = f"{len(photos)}컷이 선택되었습니다. 추천 공식은 물 3 → 객실 2 → 시그니처 2 (총 7컷)입니다."
    return {"project": project_public(p), "selected": len(photos), "warning": warning}


# --------------------------------------------------------------------------- #
# 3단계 영상실
# --------------------------------------------------------------------------- #
class VideoGenerateRequest(BaseModel):
    provider: str | None = None


def _generate_free_clips(project: dict[str, Any], project_dir: Path) -> dict[str, Any]:
    photos = composer.selected_photos(project)
    if not photos:
        raise HTTPException(status_code=400, detail="선택된 사진이 없습니다.")
    clips: list[dict[str, Any]] = []
    log: list[str] = []
    for i, ph in enumerate(photos):
        out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
        try:
            rec = video_engine.render_clip(project_dir, ph, out, duration=ph.get("duration", config.SAMPLE_DURATION),
                                           index=i, log=log)
        except FFmpegNotFoundError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"{i + 1}번째 컷 렌더링 실패: {exc}") from exc
        rec["order"] = i + 1
        clips.append(rec)
    total = sum(float(c["duration"]) for c in clips) - max(len(clips) - 1, 0) * config.CROSSFADE
    return {
        "provider": "free",
        "clips": clips,
        "duration": round(max(total, 0), 3),
        "generated_at": store.now_iso(),
        "log": log,
    }


async def _generate_paid_clips(project: dict[str, Any], project_dir: Path, provider: str,
                               settings: dict[str, Any]) -> dict[str, Any]:
    try:
        adapter = video_adapters.get_adapter(provider, settings)
        adapter.check()
    except video_adapters.VideoProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    photos = composer.selected_photos(project)
    if not photos:
        raise HTTPException(status_code=400, detail="선택된 사진이 없습니다.")
    clips: list[dict[str, Any]] = []
    for i, ph in enumerate(photos):
        out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
        src = project_dir / ph["file"]
        prompt = video_engine.build_prompt_for_photo(ph, project.get("analysis") or {})
        try:
            res = await adapter.generate(src, prompt, float(ph.get("duration", 3.0)), out)
        except video_adapters.VideoProviderError as exc:
            raise HTTPException(status_code=502, detail=f"{i + 1}번째 컷({provider}) 생성 실패: {exc}") from exc
        clips.append({
            "photo_id": ph["id"],
            "file": str(out.relative_to(project_dir)).replace("\\", "/"),
            "duration": round(float(res.get("duration") or 5.0), 3),
            "camera": ph.get("camera"),
            "effect": ph.get("effect"),
            "people": bool(ph.get("people")),
            "provider": provider,
            "order": i + 1,
        })
    total = sum(float(c["duration"]) for c in clips) - max(len(clips) - 1, 0) * config.CROSSFADE
    return {"provider": provider, "clips": clips, "duration": round(max(total, 0), 3),
            "generated_at": store.now_iso(), "log": []}


@app.post("/api/projects/{pid}/video/generate")
async def api_generate_video(pid: str, payload: VideoGenerateRequest | None = Body(default=None)):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    settings = config.load_settings()
    provider = ((payload.provider if payload else None) or (p.get("video") or {}).get("provider") or "free").strip()
    if provider == "free":
        try:
            res = await asyncio.to_thread(_generate_free_clips, p, project_dir)
        except FFmpegNotFoundError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
    elif provider in ("veo", "kling", "runway"):
        res = await _generate_paid_clips(p, project_dir, provider, settings)
    else:
        raise HTTPException(status_code=400, detail="알 수 없는 영상 제공자입니다.")
    if provider != "free":
        # 유료 클립은 길이가 달라질 수 있어 사진별 duration 은 저장하지 않음
        pass
    p["video"] = res
    p["stage"] = "video"
    store.save_project(p)
    return {"project": project_public(p)}


# --------------------------------------------------------------------------- #
# 4단계 대본실
# --------------------------------------------------------------------------- #
class ScriptGenerateRequest(BaseModel):
    provider: str | None = None


class TtsPatch(BaseModel):
    provider: str | None = None
    voice: str | None = None
    rate: float | None = None
    remove_silence: bool | None = None
    max_chars: int | None = None


class ScriptUpdateRequest(BaseModel):
    lines: list[dict[str, Any]] | None = None
    hashtags: list[str] | None = None
    tts: TtsPatch | None = None


def _norm_tts_patch(tts: dict[str, Any], patch: TtsPatch | None) -> None:
    if not patch:
        return
    if patch.provider is not None:
        if patch.provider not in config.TTS_PROVIDERS:
            raise HTTPException(status_code=400, detail="알 수 없는 TTS 제공자입니다.")
        tts["provider"] = patch.provider
    if patch.voice is not None and patch.voice.strip():
        tts["voice"] = patch.voice.strip()
    if patch.rate is not None:
        tts["rate"] = round(float(min(max(patch.rate, 0.6), 2.0)), 2)
    if patch.remove_silence is not None:
        tts["remove_silence"] = bool(patch.remove_silence)
    if patch.max_chars is not None:
        tts["max_chars"] = int(min(max(int(patch.max_chars), 8), 22))


@app.post("/api/projects/{pid}/script/generate")
async def api_generate_script(pid: str, payload: ScriptGenerateRequest | None = Body(default=None)):
    p = _load(pid)
    settings = config.load_settings()
    provider = ((payload.provider if payload else None) or (p.get("script") or {}).get("provider") or "free").strip()
    try:
        out = await script_engine.generate_script(provider, p.get("analysis") or {}, p.get("photos") or [], settings)
    except script_engine.ScriptError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    p["script"] = {
        "provider": out.get("provider", provider),
        "lines": out.get("lines") or [],
        "hashtags": out.get("hashtags") or [],
        "generated": True,
        "generated_at": store.now_iso(),
    }
    p["tts"]["stale"] = True
    if p["stage"] in ("analysis", "photos", "video"):
        p["stage"] = "script"
    store.save_project(p)
    return {"project": project_public(p)}


@app.post("/api/projects/{pid}/script/update")
async def api_update_script(pid: str, payload: ScriptUpdateRequest):
    p = _load(pid)
    if payload.lines is not None:
        lines = []
        for ln in payload.lines[:40]:
            text = re.sub(r"\s+", " ", str(ln.get("text") or "")).strip()[:200]
            if not text:
                continue
            t = ln.get("type") if ln.get("type") in ("hook", "body", "cta") else "body"
            lines.append({"type": t, "text": text})
        p["script"]["lines"] = lines
    if payload.hashtags is not None:
        tags = []
        for t in payload.hashtags[:20]:
            t = str(t).strip()
            if t:
                tags.append(t if t.startswith("#") else "#" + t.replace(" ", ""))
        p["script"]["hashtags"] = tags
    _norm_tts_patch(p["tts"], payload.tts)
    # 대본이 바뀌면 기존 음성은 오래된 상태
    tts = p["tts"]
    prev_texts = [lt.get("text") for lt in (tts.get("line_times") or [])]
    cur_texts = [ln["text"] for ln in (p["script"].get("lines") or [])]
    if tts.get("audio_file"):
        tts["stale"] = bool(prev_texts) and (prev_texts != cur_texts)
    store.save_project(p)
    return {"project": project_public(p)}


@app.post("/api/projects/{pid}/audio/generate")
async def api_generate_audio(pid: str, payload: TtsPatch | None = Body(default=None)):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    settings = config.load_settings()
    _norm_tts_patch(p["tts"], payload)
    if not (p.get("script") or {}).get("lines"):
        # 대본이 없으면 무료 공식으로 먼저 생성
        try:
            out = script_engine.generate_script_free(p.get("analysis") or {}, p.get("photos") or [])
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"먼저 대본을 생성해 주세요: {exc}") from exc
        p["script"] = {"provider": "free", "lines": out["lines"], "hashtags": out["hashtags"],
                       "generated": True, "generated_at": store.now_iso()}
    try:
        res = await tts_engine.generate_voice_and_subtitles(p, project_dir, settings)
    except tts_engine.TTSError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FFmpegNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    p["tts"]["stale"] = False
    store.save_project(p)
    return {"project": project_public(p), "tts": {k: p["tts"].get(k) for k in ("duration", "cues", "srt_file", "ass_file")}}


@app.get("/api/projects/{pid}/subs/{kind}")
async def api_download_subs(pid: str, kind: str):
    p = _load(pid)
    if kind not in ("srt", "ass"):
        raise HTTPException(status_code=404, detail="자막 형식은 srt 또는 ass 입니다.")
    rel = (p.get("tts") or {}).get(f"{kind}_file")
    if not rel or not (store.project_dir(pid) / rel).exists():
        raise HTTPException(status_code=404, detail="자막 파일이 없습니다. 대본실에서 음성·자막을 먼저 생성해 주세요.")
    media = "application/x-subrip" if kind == "srt" else "text/x-ssa"
    return FileResponse(store.project_dir(pid) / rel, media_type=media + "; charset=utf-8",
                        filename=f"{_safe_name(p['title'])}_자막.{kind}")


# --------------------------------------------------------------------------- #
# 5단계 완성본실
# --------------------------------------------------------------------------- #
class ComposeRequest(BaseModel):
    burn_subtitles: bool = True
    show_ad: bool = True


@app.post("/api/projects/{pid}/final/compose")
async def api_compose(pid: str, payload: ComposeRequest | None = Body(default=None)):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    opts = payload or ComposeRequest()
    try:
        meta = await asyncio.to_thread(composer.compose_final, p, project_dir,
                                       burn_subtitles=opts.burn_subtitles, show_ad=opts.show_ad)
    except composer.ComposeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FFmpegNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    p["stage"] = "final"
    store.save_project(p)
    return {"project": project_public(p), "final": meta}


@app.get("/api/projects/{pid}/final/download")
async def api_download_final(pid: str):
    p = _load(pid)
    final = p.get("final") or {}
    rel = final.get("file")
    if not rel or not (store.project_dir(pid) / rel).exists():
        raise HTTPException(status_code=404, detail="완성본이 아직 없습니다. 완성본실에서 합성을 먼저 실행해 주세요.")
    return FileResponse(store.project_dir(pid) / rel, media_type="video/mp4",
                        filename=f"{_safe_name(p['title'])}_쇼츠.mp4")


@app.get("/api/projects/{pid}/final/frame")
async def api_final_frame(pid: str, t: float = 1.0, which: int | None = None):
    """미리보기용 프레임 이미지(선택)."""
    p = _load(pid)
    final = p.get("final") or {}
    rel = final.get("file")
    if not rel or not (store.project_dir(pid) / rel).exists():
        raise HTTPException(status_code=404, detail="완성본이 없습니다.")
    out = store.project_dir(pid) / "output" / f"frame_{which if which is not None else int(t * 10)}.jpg"
    from .ffmpeg_utils import run_ffmpeg

    await asyncio.to_thread(run_ffmpeg, ["-y", "-ss", f"{max(t, 0):.2f}", "-i", str(store.project_dir(pid) / rel),
                                         "-frames:v", "1", "-q:v", "3", str(out)], timeout=60)
    return FileResponse(out, media_type="image/jpeg")


@app.exception_handler(FFmpegNotFoundError)
async def _ffmpeg_missing_handler(request, exc):  # noqa: ARG001
    return JSONResponse(status_code=500, content={"detail": str(exc)})


# 정적 파일: SPA 와 프로젝트 미디어
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")
app.mount("/media", StaticFiles(directory=str(config.PROJECTS_DIR)), name="media")
