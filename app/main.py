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

from . import (__version__, analyzer, audio_analysis, composer, config, flow_helper, overlays, script_engine, store,
               subtitles, tts_engine, video_adapters, video_engine)
from .ffmpeg_utils import FFmpegNotFoundError, find_ffmpeg, find_ffprobe, probe_media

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
        is_video = ph.get("kind") == "video"
        if is_video:
            ph["thumb"] = ph.get("thumb") or ""
            ph["url"] = _media_url(pid, ph.get("thumb") or ph.get("file"))
            ph["video_url"] = _media_url(pid, ph.get("file"))
        else:
            ph["url"] = _media_url(pid, ph.get("file"))
            ph["video_url"] = None
        # v1.4.0: Google Flow 결과 동영상 연결 정보
        if ph.get("flow_video_path"):
            ph["flow_video_url"] = _media_url(pid, ph.get("flow_video_path"))
            ph["flow_video_thumb_url"] = _media_url(pid, ph.get("flow_video_thumb") or ph.get("thumb") or ph.get("file"))
        else:
            ph["flow_video_url"] = None
            ph["flow_video_thumb_url"] = None
    v = p.get("video") or {}
    for c in v.get("clips") or []:
        c["url"] = _media_url(pid, c.get("file"))
    t = p.get("tts") or {}
    t["audio_url"] = _media_url(pid, t.get("audio_file"))
    t["audio_preview_url"] = _media_url(pid, t.get("audio_preview"))
    bgm = t.get("bgm") if isinstance(t.get("bgm"), dict) else {}
    if bgm:
        bgm["url"] = _media_url(pid, bgm.get("file")) if bgm.get("file") else None
        bgm["preview_url"] = (f"/api/bgm/preview/{bgm.get('kind')}"
                               if bgm.get("kind") in config.BGM_BUILTIN_IDS else (bgm.get("url") or None))
        bgm["effective_bpm"] = tts_engine.audio_analysis.bgm_effective_bpm(bgm)
    if p.get("final"):
        p["final"]["url"] = _media_url(pid, p["final"].get("file"))
        p["final"]["cover_url"] = _media_url(pid, p["final"].get("cover")) if p["final"].get("cover") else None
        p["final"]["package_url"] = f"/api/projects/{pid}/final/package"
    p["urls"] = {
        "download_final": f"/api/projects/{pid}/final/download",
        "srt": f"/api/projects/{pid}/subs/srt",
        "ass": f"/api/projects/{pid}/subs/ass",
        "cover": f"/api/projects/{pid}/final/cover",
        "package": f"/api/projects/{pid}/final/package",
    }
    p["texts"] = {
        "script": script_engine.script_full_text(p.get("script", {}).get("lines") or [],
                                                 p.get("script", {}).get("hashtags") or []),
        "hashtags": " ".join(p.get("script", {}).get("hashtags") or []),
    }
    p["texts"]["captions"] = _caption_texts(p.get("script", {}).get("captions") or {})
    return p


def _caption_texts(captions: dict[str, Any]) -> dict[str, str]:
    """플랫폼별 캡션 + 해시태그를 한 번에 복사할 수 있는 완성 문장으로 합친다."""
    out: dict[str, str] = {}
    if not isinstance(captions, dict):
        return out
    for key, val in captions.items():
        if not isinstance(val, dict):
            continue
        cap = str(val.get("caption") or "").strip()
        tags = " ".join(str(t) for t in (val.get("hashtags") or []) if str(t).strip())
        out[key] = (cap + ("\n\n" + tags if tags else "")).strip()
    return out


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


def _settings_payload() -> dict[str, Any]:
    out = config.public_settings()
    out["hook_styles"] = script_engine.HOOK_STYLES
    out["pacings"] = video_engine.PACINGS_LIST
    out["color_grades"] = video_engine.COLOR_GRADES_LIST
    out["subtitle_styles"] = subtitles.SUBTITLE_STYLES
    out["format_templates"] = script_engine.FORMAT_TEMPLATES
    out["graphics_templates"] = overlays.GRAPHIC_TEMPLATES
    out["viral"] = {
        "hook_title_max": config.HOOK_TITLE_MAX,
        "hook_sub_max": config.HOOK_SUB_MAX,
        "hook_banner_duration": config.HOOK_BANNER_DURATION,
        "safe_zone_bottom": config.SAFE_ZONE_BOTTOM,
        "subtitle_margin_v": config.SUBTITLE_MARGIN_V,
        "ad_badge_y": config.AD_BADGE_Y,
        "ad_badge_margin_x": config.AD_BADGE_MARGIN_X,
        "bgm_volume_db": config.BGM_VOLUME_DB,
        "default_pacing": config.DEFAULT_PACING,
        "ending_ctas": script_engine.ENDING_CTAS,
    }
    return out


@app.get("/api/settings")
async def get_settings():
    return _settings_payload()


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
    return _settings_payload()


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
    settings = config.load_settings()
    if payload.memo is not None:
        p["analysis"]["memo"] = payload.memo.strip()[:2000]
    try:
        res = await analyzer.analyze_url(payload.url, p["analysis"].get("memo", ""), project_dir,
                                         settings=settings)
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
        # v1.4.0: 리뷰·특징 문구 수집 + 핵심 소구점 3~5줄을 특징 메모에 자동 반영
        if res.get("review_snippets") is not None:
            a["review_snippets"] = (res.get("review_snippets") or [])[:20]
        sp = (res.get("selling_points") or "").strip()
        if sp:
            prev_auto = str(a.get("_auto_memo") or "").strip()
            cur_memo = str(a.get("memo") or "").strip()
            a["auto_selling_points"] = sp
            a["memo_source"] = res.get("memo_source") or "html"
            # 사용자가 직접 적은 메모는 보존하고, 비어있거나 이전 자동 생성 메모면 새 소구점으로 교체
            if not cur_memo or cur_memo == prev_auto:
                a["memo"] = sp
            a["_auto_memo"] = sp
        if res.get("classify"):
            a["classify"] = res["classify"]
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
    settings = config.load_settings()
    if memo is not None:
        p["analysis"]["memo"] = memo.strip()[:2000]
    photos = p.get("photos") or []
    if len(photos) + len(files) > 20:
        raise HTTPException(status_code=400, detail="사진·동영상 클립은 프로젝트당 최대 20개까지 보관할 수 있습니다.")
    added = 0
    added_videos = 0
    for f in files:
        data = await f.read()
        if not data:
            continue
        fname = f.filename or "photo.jpg"
        try:
            if analyzer.is_video_filename(fname):
                ph = analyzer.upload_video(fname, data, project_dir, len(photos) + 1)
                added_videos += 1
            else:
                ph = analyzer.upload_photo(fname, data, project_dir, len(photos) + 1)
        except analyzer.AnalyzeError as exc:
            raise HTTPException(status_code=400, detail=f"{fname}: {exc}") from exc
        photos.append(ph)
        added += 1
    p["photos"] = photos
    a = p["analysis"]
    if added:
        if not a.get("source"):
            a["source"] = "upload"
        a["blocked"] = False
        added_photos = added - added_videos
        parts = []
        if added_photos:
            parts.append(f"사진 {added_photos}장")
        if added_videos:
            parts.append(f"동영상 클립 {added_videos}개")
        a["message"] = f"{'·'.join(parts)}가 추가되었습니다. 사진방에서 순서와 컷 옵션을 정해 보세요."
        if not p["title"] or p["title"] == "새 여행 쇼츠":
            p["title"] = "여행 숙소 쇼츠"
        # v1.4.0: 방금 올린 사진·동영상도 비전 API 로 실제 내용 기반 분류 (키가 있을 때만)
        new_objs = photos[len(photos) - added:] if added else []
        if new_objs and flow_helper.available_llm_provider(settings):
            cls = await analyzer.classify_photos_vision(project_dir, new_objs, settings)
            if cls.get("classified"):
                a["classify"] = cls
                a["message"] = (a["message"] + f" · AI가 사진 {cls['classified']}장을 분류했어요.")
        a["region"] = script_engine.detect_region(a)
        p["stage"] = "photos"
    store.save_project(p)
    return {"project": project_public(p), "added": added, "added_videos": added_videos}


@app.delete("/api/projects/{pid}/photos/{photo_id}")
async def api_delete_photo(pid: str, photo_id: str):
    """분석실·사진방에서 사진/동영상 클립 1개를 즉시 삭제한다."""
    p = _load(pid)
    before_selected = [ph.get("id") for ph in composer.selected_photos(p)]
    removed = store.delete_photo(p, photo_id)
    if removed is None:
        raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")
    after_selected = [ph.get("id") for ph in composer.selected_photos(p)]
    if before_selected != after_selected and p.get("tts", {}).get("audio_file"):
        p["tts"]["stale"] = True
    a = p["analysis"]
    if not (p.get("photos") or []):
        a["message"] = "남은 사진이 없습니다. 사진을 분석하거나 업로드해 주세요."
    store.save_project(p)
    return {"project": project_public(p), "deleted": photo_id}


# --------------------------------------------------------------------------- #
# v1.4.0: 드래그 순서 변경 · Google Flow 프롬프트 · Flow 결과 영상 연결
# --------------------------------------------------------------------------- #
class PhotoReorderRequest(BaseModel):
    photo_ids: list[str]


@app.post("/api/projects/{pid}/photos/reorder")
async def api_reorder_photos(pid: str, payload: PhotoReorderRequest):
    """드래그 앤 드롭으로 바뀐 사진·동영상 클립 순서를 즉시 서버에 저장한다."""
    p = _load(pid)
    valid = {ph.get("id") for ph in (p.get("photos") or [])}
    ids = [str(x) for x in (payload.photo_ids or []) if str(x) in valid]
    if not ids:
        raise HTTPException(status_code=400, detail="순서를 바꿀 사진 ID가 없습니다.")
    before_selected = [ph.get("id") for ph in composer.selected_photos(p)]
    store.reorder_photos(p, ids)
    after_selected = [ph.get("id") for ph in composer.selected_photos(p)]
    if before_selected != after_selected and (p.get("tts") or {}).get("audio_file"):
        p["tts"]["stale"] = True
    store.save_project(p)
    return {"project": project_public(p), "order": [ph.get("id") for ph in p.get("photos") or []]}


def _find_photo(p: dict[str, Any], photo_id: str) -> dict[str, Any]:
    ph = next((x for x in (p.get("photos") or []) if x.get("id") == photo_id), None)
    if ph is None:
        raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")
    return ph


def _safe_unlink_rel(project_dir: Path, rel: str | None) -> None:
    if not rel:
        return
    try:
        root = project_dir.resolve()
        target = (project_dir / rel).resolve()
        if root in target.parents and target.is_file():
            target.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass


@app.post("/api/projects/{pid}/photos/{photo_id}/attach-video")
async def api_attach_flow_video(pid: str, photo_id: str, file: UploadFile = File(...)):
    """Google Flow 결과 동영상(.mp4/.mov/.webm)을 해당 컷에 연결한다(원본 사진 보존)."""
    p = _load(pid)
    ph = _find_photo(p, photo_id)
    name = file.filename or "flow.mp4"
    ext = Path(name).suffix.lower()
    if ext not in config.VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Flow 영상은 .mp4 / .mov / .webm 파일만 연결할 수 있습니다.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="빈 파일입니다.")
    if len(data) > config.VIDEO_MAX_BYTES:
        raise HTTPException(status_code=400, detail="Flow 영상은 120MB 이하만 연결할 수 있습니다.")
    project_dir = store.project_dir(pid)
    flow_dir = project_dir / "flow"
    flow_dir.mkdir(parents=True, exist_ok=True)
    # 기존에 연결돼 있던 Flow 영상 파일 정리
    _safe_unlink_rel(project_dir, ph.get("flow_video_path"))
    _safe_unlink_rel(project_dir, ph.get("flow_video_thumb"))
    rel = f"flow/{photo_id}_{store.new_id(6)}{ext}"
    dst = project_dir / rel
    dst.write_bytes(data)
    info = probe_media(dst)
    if not info.get("has_video"):
        _safe_unlink_rel(project_dir, rel)
        raise HTTPException(status_code=400, detail="동영상 파일을 재생할 수 없습니다(비디오 스트림 없음).")
    thumb_rel = f"flow/{photo_id}_thumb.jpg"
    thumb_ok = await asyncio.to_thread(analyzer.extract_video_thumb, dst, project_dir / thumb_rel)
    ph["flow_video_path"] = rel
    ph["flow_video_thumb"] = thumb_rel if thumb_ok else ""
    ph["flow_video_duration"] = round(float(info.get("duration") or 0.0), 3)
    ph["flow_video_name"] = name[:80]
    ph["flow_video_attached_at"] = store.now_iso()
    store.save_project(p)
    pub = project_public(p)
    pub_photo = next((x for x in pub["photos"] if x.get("id") == photo_id), None)
    return {"project": pub, "photo": pub_photo, "duration": ph["flow_video_duration"]}


@app.delete("/api/projects/{pid}/photos/{photo_id}/attach-video")
async def api_detach_flow_video(pid: str, photo_id: str):
    p = _load(pid)
    ph = _find_photo(p, photo_id)
    project_dir = store.project_dir(pid)
    _safe_unlink_rel(project_dir, ph.get("flow_video_path"))
    _safe_unlink_rel(project_dir, ph.get("flow_video_thumb"))
    ph["flow_video_path"] = ""
    ph["flow_video_thumb"] = ""
    ph["flow_video_duration"] = 0.0
    ph["flow_video_name"] = ""
    store.save_project(p)
    return {"project": project_public(p), "detached": photo_id}


@app.post("/api/projects/{pid}/photos/{photo_id}/flow-prompt")
async def api_flow_prompt(pid: str, photo_id: str):
    """컷 1개의 Google Flow(Veo) Image-to-Video 영문 모션 프롬프트를 생성한다."""
    p = _load(pid)
    ph = _find_photo(p, photo_id)
    settings = config.load_settings()
    photos = p.get("photos") or []
    idx = next((i for i, x in enumerate(photos) if x.get("id") == photo_id), 0)
    res = await flow_helper.generate_flow_prompt(ph, p.get("analysis") or {}, settings,
                                                 store.project_dir(pid), cut_index=idx)
    ph["flow_prompt"] = res.get("prompt", "")
    ph["flow_prompt_source"] = res.get("source", "")
    ph["flow_prompt_notice"] = res.get("notice", "")
    ph["flow_prompt_at"] = store.now_iso()
    store.save_project(p)
    pub = project_public(p)
    pub_photo = next((x for x in pub["photos"] if x.get("id") == photo_id), None)
    return {"project": pub, "photo": pub_photo, "notice": res.get("notice", ""), "source": res.get("source", "")}


class FlowPromptsRequest(BaseModel):
    photo_ids: list[str] | None = None


@app.post("/api/projects/{pid}/flow-prompts")
async def api_flow_prompts(pid: str, payload: FlowPromptsRequest | None = Body(default=None)):
    """전체 컷(또는 지정 컷) Google Flow 프롬프트를 한 번에 생성한다."""
    p = _load(pid)
    settings = config.load_settings()
    project_dir = store.project_dir(pid)
    photos = p.get("photos") or []
    if not photos:
        raise HTTPException(status_code=400, detail="사진·동영상 컷이 없습니다.")
    ids = [str(x) for x in (payload.photo_ids or [])] if payload else []
    if ids:
        wanted = set(ids)
        targets = [(i, ph) for i, ph in enumerate(photos) if ph.get("id") in wanted]
    else:
        sel_ids = {ph.get("id") for ph in composer.selected_photos(p)}
        targets = [(i, ph) for i, ph in enumerate(photos) if ph.get("id") in sel_ids] or list(enumerate(photos))
    if not targets:
        raise HTTPException(status_code=400, detail="프롬프트를 만들 컷이 없습니다.")
    sem = asyncio.Semaphore(3)

    async def one(i: int, ph: dict[str, Any]) -> tuple[int, dict[str, Any], dict[str, Any]]:
        async with sem:
            res = await flow_helper.generate_flow_prompt(ph, p.get("analysis") or {}, settings,
                                                         project_dir, cut_index=i)
            return i, ph, res

    results = await asyncio.gather(*(one(i, ph) for i, ph in targets))
    sources: list[str] = []
    notice = ""
    for _i, ph, res in results:
        ph["flow_prompt"] = res.get("prompt", "")
        ph["flow_prompt_source"] = res.get("source", "")
        ph["flow_prompt_notice"] = res.get("notice", "")
        ph["flow_prompt_at"] = store.now_iso()
        src = str(res.get("source") or "")
        if src and src not in sources:
            sources.append(src)
        if res.get("notice") and not notice:
            notice = str(res["notice"])
    store.save_project(p)
    return {"project": project_public(p), "count": len(results), "sources": sources, "notice": notice}



# --------------------------------------------------------------------------- #
# 2단계 사진방
# --------------------------------------------------------------------------- #
class PhotosPatch(BaseModel):
    photos: list[dict[str, Any]]
    memo: str | None = None


class VideoOptionsRequest(BaseModel):
    pacing: str | None = None
    color_grade: str | None = None
    snap_to_beat: bool | None = None
    snap_beats: int | None = None
    keep_clip_audio: bool | None = None
    sfx_kind: str | None = None


@app.patch("/api/projects/{pid}/video/options")
async def api_patch_video_options(pid: str, payload: VideoOptionsRequest):
    """컷 리듬 프리셋(pacing) · 색감(color_grade) · 비트 스냅 · 클립 원음 · 전환 SFX 저장."""
    p = _load(pid)
    v = p.setdefault("video", {})
    tts = p.get("tts") or {}
    timeline_changed = False
    if payload.pacing is not None:
        if payload.pacing not in video_engine.PACINGS:
            raise HTTPException(status_code=400, detail="알 수 없는 컷 리듬 프리셋입니다.")
        v["pacing"] = payload.pacing
        timeline_changed = True
    if payload.color_grade is not None:
        if payload.color_grade not in video_engine.COLOR_GRADES:
            raise HTTPException(status_code=400, detail="알 수 없는 색감 프리셋입니다.")
        v["color_grade"] = payload.color_grade
    if payload.snap_to_beat is not None:
        if bool(payload.snap_to_beat) != bool(v.get("snap_to_beat", False)):
            timeline_changed = True
        v["snap_to_beat"] = bool(payload.snap_to_beat)
    if payload.snap_beats is not None:
        if payload.snap_beats not in (2, 4):
            raise HTTPException(status_code=400, detail="비트 스냅 간격은 2박 또는 4박(1마디)만 가능합니다.")
        if int(payload.snap_beats) != int(v.get("snap_beats") or config.SNAP_BEAT_DEFAULT):
            timeline_changed = True
        v["snap_beats"] = int(payload.snap_beats)
    if payload.keep_clip_audio is not None:
        v["keep_clip_audio"] = bool(payload.keep_clip_audio)
    if payload.sfx_kind is not None:
        if payload.sfx_kind not in config.SFX_IDS:
            raise HTTPException(status_code=400, detail="알 수 없는 전환 효과음입니다.")
        v["sfx_kind"] = payload.sfx_kind
    if timeline_changed and tts.get("audio_file"):
        # 비트 스냅·템포가 바뀌면 기존 음성 타임라인은 오래된 상태 → 대본실에서 재생성 안내
        tts["stale"] = True
    store.save_project(p)
    return {"project": project_public(p)}


PHOTO_FIELDS = ("tag", "selected", "camera", "effect", "people", "excluded", "duration",
                "scene_type", "caption_hint", "clip_engine", "speed", "clip_audio", "enhance")


@app.patch("/api/projects/{pid}/photos")
async def api_patch_photos(pid: str, payload: PhotosPatch):
    p = _load(pid)
    if payload.memo is not None:
        p["analysis"]["memo"] = payload.memo.strip()[:2000]
    before_selected = [ph.get("id") for ph in composer.selected_photos(p)]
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
        cur["scene_type"] = cur.get("scene_type") if cur.get("scene_type") in config.SCENE_TYPES else "기타"
        cur["caption_hint"] = re.sub(r"\s+", " ", str(cur.get("caption_hint") or "")).strip()[:40]
        cur["clip_engine"] = cur.get("clip_engine") if cur.get("clip_engine") in config.CLIP_ENGINES else ""
        cur["order"] = idx
        try:
            cur["duration"] = video_engine.clamp_photo_duration(float(cur.get("duration", config.SAMPLE_DURATION)))
        except (TypeError, ValueError):
            cur["duration"] = config.SAMPLE_DURATION
        # v1.6.0 동영상 속도(0.5~2.0) · 원음 유지("" | keep | mute) · 사진 화질 보강
        try:
            cur["speed"] = float(min(max(float(cur.get("speed") or 1.0), config.CLIP_SPEED_MIN), config.CLIP_SPEED_MAX))
        except (TypeError, ValueError):
            cur["speed"] = 1.0
        cur["clip_audio"] = cur.get("clip_audio") if cur.get("clip_audio") in ("", "keep", "mute") else ""
        cur["enhance"] = bool(cur.get("enhance"))
        ordered.append(cur)
    # payload 에 언급되지 않은 사진(있다면)은 뒤에 붙임
    seen = {ph["id"] for ph in ordered}
    for ph in p.get("photos") or []:
        if ph["id"] not in seen:
            ph["order"] = len(ordered) + 1
            ordered.append(ph)
    p["photos"] = ordered
    p["analysis"]["region"] = script_engine.detect_region(p["analysis"])
    # 선택한 컷(개수·순서)이 바뀌면 기존 동기화 타임라인은 오래된 상태 → 음성·자막 재생성 안내
    after_selected = [ph.get("id") for ph in composer.selected_photos(p)]
    if before_selected != after_selected and (p.get("tts") or {}).get("audio_file"):
        p["tts"]["stale"] = True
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


def _planned_cut_durations(project: dict[str, Any], photos: list[dict[str, Any]], pacing: str) -> list[float]:
    """영상실 미리보기 클립 길이 — 동기화 타임라인이 있으면 그 길이를 그대로 쓴다."""
    tts = project.get("tts") or {}
    timeline = tts.get("cut_timeline") or []
    ids = [ph.get("id") for ph in photos]
    if (timeline and not tts.get("stale") and len(timeline) == len(photos)
            and [t.get("photo_id") for t in timeline] == ids):
        return [video_engine.clamp_duration(float(t.get("duration") or config.SYNC_CUT_MIN)) for t in timeline]
    n = len(photos)
    lines = (project.get("script") or {}).get("lines") or []
    language = (project.get("script") or {}).get("language") or config.DEFAULT_LANGUAGE
    rate = float(tts.get("rate") or 1.2)
    custom = [float(ph.get("duration", config.SAMPLE_DURATION)) for ph in photos]
    if lines:
        est_audio = subtitles.estimate_audio_duration(lines, rate, language)
    else:
        base = video_engine.base_pattern(n, pacing)
        est_audio = max(sum(base) - max(n - 1, 0) * config.CROSSFADE - 0.20, 1.0)
    return video_engine.compute_durations(n, est_audio, pacing, custom)


async def _generate_clips(project: dict[str, Any], project_dir: Path, default_provider: str,
                          settings: dict[str, Any]) -> dict[str, Any]:
    """컷별 엔진 선택(clip_engine)을 지키며 무료 FFmpeg / 유료 AI 영상 클립을 섞어 생성한다.

    clip_engine 이 비어 있으면 프로젝트 기본 엔진(default_provider)을 사용한다.
    """
    photos = composer.selected_photos(project)
    if not photos:
        raise HTTPException(status_code=400, detail="선택된 사진이 없습니다.")
    v = project.get("video") or {}
    pacing = v.get("pacing") if v.get("pacing") in video_engine.PACINGS else config.DEFAULT_PACING
    color_grade = v.get("color_grade") if v.get("color_grade") in video_engine.COLOR_GRADES else config.DEFAULT_COLOR_GRADE
    project_keep_audio = bool(v.get("keep_clip_audio", False))
    durs = _planned_cut_durations(project, photos, pacing)
    adapters: dict[str, Any] = {}
    clips: list[dict[str, Any]] = []
    log: list[str] = []
    engines_used: list[str] = []
    for i, ph in enumerate(photos):
        engine = ph.get("clip_engine") or default_provider or "free"
        if engine not in ("free", "veo", "kling", "runway"):
            engine = "free"
        engines_used.append(engine)
        out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
        if engine == "free":
            try:
                rec = await asyncio.to_thread(video_engine.render_clip, project_dir, ph, out, durs[i], i, log,
                                              color_grade, bool(pacing == "travelnote_shortcut" and i == 0),
                                              project_keep_audio)
            except FFmpegNotFoundError as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(status_code=500, detail=f"{i + 1}번째 컷 렌더링 실패: {exc}") from exc
            rec["engine"] = "free"
            rec.setdefault("provider", "free")
        else:
            if engine not in adapters:
                try:
                    adapter = video_adapters.get_adapter(engine, settings)
                    adapter.check()
                except video_adapters.VideoProviderError as exc:
                    raise HTTPException(status_code=400, detail=f"{i + 1}번째 컷({engine}): {exc}") from exc
                adapters[engine] = adapter
            # 동영상 클립을 유료 엔진에 넣을 때는 대표 썸네일(첫 프레임)을 입력 이미지로 쓴다
            src = project_dir / (ph.get("thumb") if ph.get("kind") == "video" and ph.get("thumb") else ph["file"])
            prompt = video_engine.build_prompt_for_photo(ph, project.get("analysis") or {})
            try:
                res = await adapters[engine].generate(src, prompt, float(durs[i]), out)
            except video_adapters.VideoProviderError as exc:
                raise HTTPException(status_code=502, detail=f"{i + 1}번째 컷({engine}) 생성 실패: {exc}") from exc
            rec = {
                "photo_id": ph["id"],
                "file": str(out.relative_to(project_dir)).replace("\\", "/"),
                "duration": round(float(res.get("duration") or durs[i]), 3),
                "camera": ph.get("camera"),
                "effect": ph.get("effect"),
                "people": bool(ph.get("people")),
                "provider": engine,
                "engine": engine,
            }
        rec["order"] = i + 1
        clips.append(rec)
    uniq = sorted(set(engines_used))
    provider = uniq[0] if len(uniq) == 1 else "mixed"
    total = sum(float(c["duration"]) for c in clips) - max(len(clips) - 1, 0) * config.CROSSFADE
    return {
        "provider": provider,
        "clips": clips,
        "duration": round(max(total, 0), 3),
        "generated_at": store.now_iso(),
        "pacing": pacing,
        "color_grade": color_grade,
        "log": log,
    }


@app.post("/api/projects/{pid}/video/generate")
async def api_generate_video(pid: str, payload: VideoGenerateRequest | None = Body(default=None)):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    settings = config.load_settings()
    provider = ((payload.provider if payload else None) or (p.get("video") or {}).get("provider") or "free").strip()
    if provider not in ("free", "veo", "kling", "runway", "mixed"):
        raise HTTPException(status_code=400, detail="알 수 없는 영상 제공자입니다.")
    if provider == "mixed":
        provider = "free"
    try:
        res = await _generate_clips(p, project_dir, provider, settings)
    except FFmpegNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    old_video = p.get("video") or {}
    new_video = dict(old_video)   # v1.6.0: 비트 스냅·클립 원음·SFX 등 프로젝트 영상 옵션 보존
    new_video.update(res)
    new_video.setdefault("pacing", old_video.get("pacing", config.DEFAULT_PACING))
    new_video.setdefault("color_grade", old_video.get("color_grade", config.DEFAULT_COLOR_GRADE))
    p["video"] = new_video
    p["stage"] = "video"
    store.save_project(p)
    return {"project": project_public(p)}


# --------------------------------------------------------------------------- #
# BGM (무료 내장 6종 자동 생성 + 사용자 업로드 + BPM 자동 추정/수동 보정)
# --------------------------------------------------------------------------- #
class BgmRequest(BaseModel):
    kind: str | None = None
    volume_db: float | None = None
    bpm: float | None = None          # v1.6.0 수동 BPM 보정 (0 이하면 자동 추정값으로 되돌림)


@app.get("/api/bgm/preview/{kind}")
async def api_bgm_preview(kind: str):
    if kind not in config.BGM_BUILTIN_IDS:
        raise HTTPException(status_code=404, detail="내장 BGM 종류가 아닙니다.")
    try:
        path = await asyncio.to_thread(tts_engine.ensure_builtin_bgm, kind)
    except tts_engine.TTSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return FileResponse(path, media_type="audio/wav", filename=f"bgm_{kind}.wav")


@app.patch("/api/projects/{pid}/bgm")
async def api_patch_bgm(pid: str, payload: BgmRequest):
    p = _load(pid)
    cur = p["tts"].get("bgm") if isinstance(p["tts"].get("bgm"), dict) else {}
    kind = (payload.kind if payload.kind is not None else str(cur.get("kind") or "none")).strip()
    allowed = ("none", "custom", *config.BGM_BUILTIN_IDS)
    if kind not in allowed:
        raise HTTPException(status_code=400, detail="알 수 없는 BGM 종류입니다.")
    file_rel = str(cur.get("file") or "")
    if kind == "custom":
        if not file_rel or not (store.project_dir(pid) / file_rel).exists():
            raise HTTPException(status_code=400, detail="먼저 .mp3 또는 .wav BGM 파일을 업로드해 주세요.")
    else:
        file_rel = ""
    vol = payload.volume_db if payload.volume_db is not None else cur.get("volume_db", config.BGM_VOLUME_DB)
    try:
        vol = float(min(max(float(vol), -40.0), -6.0))
    except (TypeError, ValueError):
        vol = config.BGM_VOLUME_DB
    bgm_auto = float(cur.get("bpm_auto") or 0.0)
    bpm = float(cur.get("bpm") or 0.0)
    bpm_source = str(cur.get("bpm_source") or "")
    if payload.bpm is not None:
        if float(payload.bpm) > 0:
            bpm = float(min(max(float(payload.bpm), config.BPM_MIN), config.BPM_MAX))
            bpm_source = "manual"
        else:
            bpm = bgm_auto
            bpm_source = "auto" if bgm_auto > 0 else ""
    p["tts"]["bgm"] = {"kind": kind, "file": file_rel, "volume_db": vol,
                        "bpm": round(bpm, 2), "bpm_auto": round(bgm_auto, 2),
                        "bpm_source": bpm_source,
                        "bpm_confidence": float(cur.get("bpm_confidence") or 0.0)}
    store.save_project(p)
    return {"project": project_public(p)}


@app.post("/api/projects/{pid}/bgm/upload")
async def api_upload_bgm(pid: str, file: UploadFile = File(...)):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    name = (file.filename or "bgm").lower()
    ext = Path(name).suffix
    if ext not in (".mp3", ".wav"):
        raise HTTPException(status_code=400, detail="BGM 은 .mp3 또는 .wav 파일만 업로드할 수 있습니다.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="빈 파일입니다.")
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="BGM 파일은 30MB 이하로 올려 주세요.")
    audio_dir = project_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    for old in audio_dir.glob("bgm_user.*"):
        try:
            old.unlink()
        except OSError:
            pass
    dst = audio_dir / f"bgm_user{ext}"
    dst.write_bytes(data)
    rel = f"audio/bgm_user{ext}"
    cur = p["tts"].get("bgm") if isinstance(p["tts"].get("bgm"), dict) else {}
    # v1.6.0 업로드 BGM BPM 자동 추정 (ffmpeg PCM + 에너지 온셋 자기상관 · 표준 라이브러리)
    est = await asyncio.to_thread(audio_analysis.estimate_bpm, dst)
    auto_bpm = round(float(est.get("bpm") or 0.0), 2)
    p["tts"]["bgm"] = {"kind": "custom", "file": rel,
                        "volume_db": float(cur.get("volume_db", config.BGM_VOLUME_DB)),
                        "bpm": auto_bpm, "bpm_auto": auto_bpm,
                        "bpm_source": "auto" if auto_bpm > 0 else "",
                        "bpm_confidence": float(est.get("confidence") or 0.0)}
    store.save_project(p)
    return {"project": project_public(p), "bpm": auto_bpm, "bpm_confidence": round(float(est.get("confidence") or 0.0), 3)}


# --------------------------------------------------------------------------- #
# 4단계 대본실
# --------------------------------------------------------------------------- #
class ScriptGenerateRequest(BaseModel):
    provider: str | None = None
    hook_style: str | None = None
    language: str | None = None
    format_template: str | None = None


class TtsPatch(BaseModel):
    provider: str | None = None
    voice: str | None = None
    rate: float | None = None
    remove_silence: bool | None = None
    max_chars: int | None = None
    subtitle_style: str | None = None
    karaoke: bool | None = None


class ScriptUpdateRequest(BaseModel):
    lines: list[dict[str, Any]] | None = None
    hashtags: list[str] | None = None
    tts: TtsPatch | None = None
    hook_title: str | None = None
    hook_sub: str | None = None
    hook_title_enabled: bool | None = None
    hook_style: str | None = None
    language: str | None = None
    format_template: str | None = None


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
    if patch.subtitle_style is not None:
        if patch.subtitle_style not in subtitles.SUBTITLE_STYLE_IDS:
            raise HTTPException(status_code=400, detail="알 수 없는 자막 스타일입니다.")
        tts["subtitle_style"] = patch.subtitle_style
    if patch.karaoke is not None:
        tts["karaoke"] = bool(patch.karaoke)


@app.post("/api/projects/{pid}/script/generate")
async def api_generate_script(pid: str, payload: ScriptGenerateRequest | None = Body(default=None)):
    p = _load(pid)
    settings = config.load_settings()
    prev = p.get("script") or {}
    provider = ((payload.provider if payload else None) or prev.get("provider") or "free").strip()
    hook_style = ((payload.hook_style if payload and payload.hook_style else None)
                  or prev.get("hook_style") or config.DEFAULT_HOOK_STYLE)
    if hook_style not in script_engine.HOOK_STYLE_IDS:
        raise HTTPException(status_code=400, detail="알 수 없는 훅 스타일입니다.")
    language = ((payload.language if payload and payload.language else None)
                or prev.get("language") or config.DEFAULT_LANGUAGE)
    if language not in config.LANGUAGE_IDS:
        raise HTTPException(status_code=400, detail="알 수 없는 언어입니다. ko / en / ja 중에서 고르세요.")
    format_template = ((payload.format_template if payload and payload.format_template else None)
                       or prev.get("format_template") or script_engine.DEFAULT_FORMAT_TEMPLATE)
    if format_template not in script_engine.FORMAT_TEMPLATE_IDS:
        raise HTTPException(status_code=400, detail="알 수 없는 포맷 템플릿입니다.")
    try:
        out = await script_engine.generate_script(provider, p.get("analysis") or {}, p.get("photos") or [],
                                                  settings, hook_style=hook_style,
                                                  project_dir=store.project_dir(pid),
                                                  language=language, format_template=format_template)
    except script_engine.ScriptError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    tmax, smax = config.hook_title_max(language), config.hook_sub_max(language)
    p["script"] = {
        "provider": out.get("provider", provider),
        "lines": out.get("lines") or [],
        "hashtags": out.get("hashtags") or [],
        "generated": True,
        "generated_at": store.now_iso(),
        "hook_style": out.get("hook_style", hook_style),
        "hook_title": (out.get("hook_title") or "")[:tmax],
        "hook_sub": script_engine.fit_hook_sub(out.get("hook_sub") or "", smax)[:smax],
        "hook_title_enabled": bool(prev.get("hook_title_enabled", True)),
        "captions": out.get("captions") or {},
        "language": language,
        "format_template": format_template,
    }
    if language != (prev.get("language") or config.DEFAULT_LANGUAGE):
        # 언어가 바뀌면 TTS 목소리도 그 언어 기본 음성으로 바꾼다
        p["tts"]["voice"] = config.language_meta(language)["default_voice"]
    p["tts"]["stale"] = True
    if p["stage"] in ("analysis", "photos", "video"):
        p["stage"] = "script"
    store.save_project(p)
    return {"project": project_public(p)}


@app.post("/api/projects/{pid}/script/update")
async def api_update_script(pid: str, payload: ScriptUpdateRequest):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    old_lang = str((p.get("script") or {}).get("language") or config.DEFAULT_LANGUAGE)
    old_style = str((p.get("tts") or {}).get("subtitle_style") or subtitles.DEFAULT_SUBTITLE_STYLE)
    old_karaoke = bool((p.get("tts") or {}).get("karaoke", True))
    if payload.language is not None:
        if payload.language not in config.LANGUAGE_IDS:
            raise HTTPException(status_code=400, detail="알 수 없는 언어입니다. ko / en / ja 중에서 고르세요.")
        p["script"]["language"] = payload.language
        if payload.language != old_lang:
            # 언어가 바뀌면 TTS 목소리도 그 언어 기본 목소리로 전환하고 음성 재생성을 안내한다
            p["tts"]["voice"] = config.language_meta(payload.language)["default_voice"]
            if (p.get("tts") or {}).get("audio_file"):
                p["tts"]["stale"] = True
    language = str((p.get("script") or {}).get("language") or config.DEFAULT_LANGUAGE)
    if payload.format_template is not None:
        if payload.format_template not in script_engine.FORMAT_TEMPLATE_IDS:
            raise HTTPException(status_code=400, detail="알 수 없는 포맷 템플릿입니다.")
        p["script"]["format_template"] = payload.format_template
    if payload.lines is not None:
        valid_ids = {ph.get("id") for ph in (p.get("photos") or [])}
        lines = []
        for ln in payload.lines[:40]:
            text = re.sub(r"\s+", " ", str(ln.get("text") or "")).strip()[:200]
            if not text:
                continue
            t = ln.get("type") if ln.get("type") in ("hook", "body", "cta") else "body"
            photo_id = str(ln.get("photo_id") or "")
            lines.append({"type": t, "text": text, "photo_id": photo_id if photo_id in valid_ids else None})
        p["script"]["lines"] = lines
    if payload.hashtags is not None:
        tags = []
        for t in payload.hashtags[:20]:
            t = str(t).strip()
            if t:
                tags.append(t if t.startswith("#") else "#" + t.replace(" ", ""))
        p["script"]["hashtags"] = tags
    tmax, smax = config.hook_title_max(language), config.hook_sub_max(language)
    if payload.hook_title is not None:
        p["script"]["hook_title"] = script_engine.fit_hook_title(payload.hook_title, tmax)[:tmax]
    if payload.hook_sub is not None:
        p["script"]["hook_sub"] = script_engine.fit_hook_sub(payload.hook_sub, smax)[:smax]
    if payload.hook_title_enabled is not None:
        p["script"]["hook_title_enabled"] = bool(payload.hook_title_enabled)
    if payload.hook_style is not None:
        if payload.hook_style not in script_engine.HOOK_STYLE_IDS:
            raise HTTPException(status_code=400, detail="알 수 없는 훅 스타일입니다.")
        p["script"]["hook_style"] = payload.hook_style
    _norm_tts_patch(p["tts"], payload.tts)
    # 대본이 바뀌면 기존 음성은 오래된 상태
    tts = p["tts"]
    prev_texts = [lt.get("text") for lt in (tts.get("line_times") or [])]
    cur_texts = [ln["text"] for ln in (p["script"].get("lines") or [])]
    if tts.get("audio_file"):
        tts["stale"] = tts.get("stale") or (bool(prev_texts) and (prev_texts != cur_texts))
        if payload.language is not None and payload.language != old_lang:
            tts["stale"] = True
    # v1.6.0 자막 스타일·카라오케·언어 변경은 TTS 재합성 없이 ASS만 다시 쓴다
    new_style = str(tts.get("subtitle_style") or subtitles.DEFAULT_SUBTITLE_STYLE)
    new_karaoke = bool(tts.get("karaoke", True))
    if (new_style != old_style or new_karaoke != old_karaoke or language != old_lang) and tts.get("cues"):
        try:
            tts_engine.rewrite_subtitles(p, project_dir)
        except Exception:  # noqa: BLE001
            pass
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
            prev_script = p.get("script") or {}
            style = prev_script.get("hook_style") or config.DEFAULT_HOOK_STYLE
            lang = prev_script.get("language") or config.DEFAULT_LANGUAGE
            fmt = prev_script.get("format_template") or script_engine.DEFAULT_FORMAT_TEMPLATE
            out = script_engine.generate_script_free(p.get("analysis") or {}, p.get("photos") or [], style,
                                                     language=lang, format_template=fmt)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"먼저 대본을 생성해 주세요: {exc}") from exc
        tmax, smax = config.hook_title_max(lang), config.hook_sub_max(lang)
        p["script"] = {"provider": "free", "lines": out["lines"], "hashtags": out["hashtags"],
                       "generated": True, "generated_at": store.now_iso(),
                       "hook_style": out.get("hook_style", style), "hook_title": out.get("hook_title", "")[:tmax],
                       "hook_sub": script_engine.fit_hook_sub(out.get("hook_sub", ""), smax)[:smax],
                       "hook_title_enabled": bool(prev_script.get("hook_title_enabled", True)),
                       "captions": out.get("captions") or {},
                       "language": lang, "format_template": fmt}
    try:
        res = await tts_engine.generate_voice_and_subtitles(p, project_dir, settings)
    except tts_engine.TTSError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FFmpegNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    p["tts"]["stale"] = False
    store.save_project(p)
    return {"project": project_public(p), "tts": {k: p["tts"].get(k) for k in ("duration", "cues", "srt_file", "ass_file", "beat_snap", "language", "subtitle_style", "karaoke")}}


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
    show_hint_tags: bool = True
    show_progress: bool = True
    show_whoosh: bool = True
    sfx_kind: str | None = None


@app.post("/api/projects/{pid}/final/compose")
async def api_compose(pid: str, payload: ComposeRequest | None = Body(default=None)):
    p = _load(pid)
    project_dir = store.project_dir(pid)
    opts = payload or ComposeRequest()
    try:
        meta = await asyncio.to_thread(composer.compose_final, p, project_dir,
                                       burn_subtitles=opts.burn_subtitles, show_ad=opts.show_ad,
                                       show_hint_tags=opts.show_hint_tags,
                                       show_progress=opts.show_progress, show_whoosh=opts.show_whoosh,
                                       sfx_kind=opts.sfx_kind)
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


@app.get("/api/projects/{pid}/final/cover")
async def api_download_cover(pid: str):
    """v1.6.0 커버 썸네일 PNG — 완성본이 있으면 추출(없으면 즉석 생성)해 내려준다."""
    p = _load(pid)
    project_dir = store.project_dir(pid)
    final = p.get("final") or {}
    rel = final.get("file")
    if not rel or not (project_dir / rel).exists():
        raise HTTPException(status_code=404, detail="완성본이 아직 없습니다. 완성본실에서 합성을 먼저 실행해 주세요.")
    cover = project_dir / (final.get("cover") or "output/cover.png")
    if not cover.exists():
        try:
            at = min(max(float(final.get("duration") or 10) * 0.12, 0.7), 1.5)
            cover = await asyncio.to_thread(composer.ensure_cover, project_dir, project_dir / rel, at)
            final["cover"] = str(cover.relative_to(project_dir)).replace("\\", "/")
            store.save_project(p)
        except composer.ComposeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(cover, media_type="image/png", filename=f"{_safe_name(p['title'])}_커버.png")


@app.get("/api/projects/{pid}/final/package")
async def api_download_package(pid: str):
    """v1.6.0 업로드 패키지 ZIP — 완성 MP4 + 커버 PNG + metadata.txt."""
    p = _load(pid)
    project_dir = store.project_dir(pid)
    try:
        path = await asyncio.to_thread(composer.build_upload_package, p, project_dir)
    except composer.ComposeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    store.save_project(p)
    return FileResponse(path, media_type="application/zip",
                        filename=f"{_safe_name(p['title'])}_업로드패키지.zip")


class GraphicsRequest(BaseModel):
    items: list[dict[str, Any]] = []


@app.put("/api/projects/{pid}/graphics")
async def api_put_graphics(pid: str, payload: GraphicsRequest):
    """v1.6.0 정보 그래픽 오버레이 템플릿 5종 — 특정 컷 또는 전체 대상 목록 저장."""
    p = _load(pid)
    valid_photos = {ph.get("id") for ph in (p.get("photos") or [])}
    items: list[dict[str, Any]] = []
    for raw in (payload.items or [])[:12]:
        if not isinstance(raw, dict):
            continue
        tmpl = str(raw.get("template") or "")
        if tmpl not in overlays.GRAPHIC_TEMPLATE_IDS:
            raise HTTPException(status_code=400, detail=f"알 수 없는 그래픽 템플릿입니다: {tmpl}")
        target = str(raw.get("target") or "all")
        if target not in ("all", "") and target not in valid_photos:
            target = "all"
        fields_in = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
        fields: dict[str, str] = {}
        for f in overlays.graphic_template(tmpl)["fields"]:
            k = f["key"]
            v = re.sub(r"\s+", " ", str(fields_in.get(k, f.get("default", "")) or "")).strip()
            fields[k] = v[: int(f.get("max") or 30)]
        items.append({"id": store.new_id(8), "template": tmpl, "target": target or "all",
                      "fields": fields, "enabled": bool(raw.get("enabled", True))})
    p["graphics"] = {"items": items}
    store.save_project(p)
    return {"project": project_public(p)}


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
