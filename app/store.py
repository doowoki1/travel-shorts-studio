"""프로젝트 저장소: data/projects/<project_id>/project.json + 미디어 파일."""
from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

_lock = threading.RLock()


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def new_id(n: int = 10) -> str:
    return uuid.uuid4().hex[:n]


def project_dir(pid: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{4,40}", pid or ""):
        raise ValueError("잘못된 프로젝트 ID입니다.")
    return config.PROJECTS_DIR / pid


def project_file(pid: str) -> Path:
    return project_dir(pid) / "project.json"


def ensure_project_dirs(pid: str) -> Path:
    d = project_dir(pid)
    for sub in ("source", "clips", "audio", "subs", "output", "work", "fonts"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def default_tts_settings() -> dict[str, Any]:
    s = config.load_settings()
    return {
        "provider": s.get("tts_provider", "edge"),
        "voice": s.get("default_voice", "ko-KR-SunHiNeural"),
        "rate": float(s.get("default_rate", 1.2) or 1.2),
        "remove_silence": bool(s.get("remove_silence", True)),
        "max_chars": int(s.get("max_chars", 15) or 15),
        "max_chars_effective": int(s.get("max_chars", 15) or 15),
        "subtitle_style": "travelnote",
        "karaoke": True,
        "language": "ko",
        "audio_file": "",
        "duration": 0.0,
        "cues": [],
        "srt_file": "",
        "ass_file": "",
        "line_times": [],
        "cut_timeline": [],
        "sync": False,
        "beat_snap": {"enabled": False, "applied": False, "bpm": 0.0, "beats": 4, "grid": 0.0, "boundaries": []},
        "bgm": {"kind": str(s.get("default_bgm") or "none"), "file": "", "volume_db": config.BGM_VOLUME_DB,
                "bpm": 0.0, "bpm_auto": 0.0, "bpm_source": "", "bpm_confidence": 0.0},
    }


def default_video_settings() -> dict[str, Any]:
    s = config.load_settings()
    return {
        "provider": "free",
        "clips": [],
        "duration": 0.0,
        "generated_at": "",
        "pacing": str(s.get("default_pacing") or config.DEFAULT_PACING),
        "color_grade": str(s.get("default_color_grade") or config.DEFAULT_COLOR_GRADE),
        # v1.6.0
        "snap_to_beat": False,
        "snap_beats": int(config.SNAP_BEAT_DEFAULT),
        "keep_clip_audio": False,
        "sfx_kind": str(config.DEFAULT_SFX),
    }


def default_script_settings() -> dict[str, Any]:
    return {
        "provider": "free",
        "lines": [],
        "hashtags": [],
        "generated": False,
        "generated_at": "",
        "hook_style": config.DEFAULT_HOOK_STYLE,
        "hook_title": "",
        "hook_sub": "",
        "hook_title_enabled": True,
        "captions": {},
        "language": "ko",
        "format_template": "curiosity_gap",
    }


def default_graphics_settings() -> dict[str, Any]:
    return {"items": []}


def new_project(title: str | None = None) -> dict[str, Any]:
    pid = new_id()
    ts = now_iso()
    project: dict[str, Any] = {
        "id": pid,
        "title": title or "새 여행 쇼츠",
        "created_at": ts,
        "updated_at": ts,
        "stage": "analysis",  # analysis | photos | video | script | final
        "analysis": {
            "source": None,      # sample | url | upload
            "url": "",
            "site_name": "",
            "title": "",
            "description": "",
            "memo": "",
            "region": "",
            "blocked": False,
            "message": "",
            "warnings": [],
        },
        "photos": [],
        "video": default_video_settings(),
        "script": default_script_settings(),
        "tts": default_tts_settings(),
        "graphics": default_graphics_settings(),
        "final": None,
    }
    ensure_project_dirs(pid)
    save_project(project)
    return project


def save_project(project: dict[str, Any]) -> dict[str, Any]:
    pid = project["id"]
    with _lock:
        d = ensure_project_dirs(pid)
        project["updated_at"] = now_iso()
        tmp = d / "project.json.tmp"
        tmp.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(d / "project.json")
    return project


def load_project(pid: str) -> dict[str, Any] | None:
    with _lock:
        try:
            f = project_file(pid)
        except ValueError:
            return None
        if not f.exists():
            return None
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict) or "id" not in data:
            return None
        # 새 필드 기본값 보정 (구버전 프로젝트 호환)
        base = {
            "video": default_video_settings(),
            "script": default_script_settings(),
            "tts": default_tts_settings(),
            "graphics": default_graphics_settings(),
        }
        for k, v in base.items():
            if k not in data or not isinstance(data.get(k), dict):
                data[k] = v
            else:
                for kk, vv in v.items():
                    if kk == "bgm":
                        cur = data[k].get("bgm")
                        if not isinstance(cur, dict):
                            data[k]["bgm"] = dict(vv)
                        else:
                            for bk, bv in vv.items():
                                cur.setdefault(bk, bv)
                            cur["kind"] = str(cur.get("kind") or "none")
                            cur["file"] = str(cur.get("file") or "")
                            for fk in ("bpm", "bpm_auto", "bpm_confidence"):
                                try:
                                    cur[fk] = float(cur.get(fk) or 0.0)
                                except (TypeError, ValueError):
                                    cur[fk] = 0.0
                            cur["bpm_source"] = str(cur.get("bpm_source") or "")
                            try:
                                cur["volume_db"] = float(cur.get("volume_db", config.BGM_VOLUME_DB))
                            except (TypeError, ValueError):
                                cur["volume_db"] = config.BGM_VOLUME_DB
                    elif kk == "captions" and not isinstance(data[k].get(kk), dict):
                        data[k][kk] = {}
                    elif kk == "items" and not isinstance(data[k].get(kk), list):
                        data[k][kk] = []
                    else:
                        data[k].setdefault(kk, vv)
        if not isinstance(data.get("graphics"), dict):
            data["graphics"] = default_graphics_settings()
        if not isinstance(data["graphics"].get("items"), list):
            data["graphics"]["items"] = []
        # 구버전 사진/대본 데이터 보정 (v1.2.0 필드)
        for ph in data.get("photos") or []:
            if isinstance(ph, dict):
                ph.setdefault("kind", "image")
                ph.setdefault("thumb", "")
                ph.setdefault("scene_type", "기타")
                ph.setdefault("caption_hint", "")
                ph.setdefault("clip_engine", "")
                # v1.4.0: AI 비전 분류(water/room/signature/other) · Google Flow 프롬프트 · Flow 결과 동영상 연결
                ph.setdefault("category", "")
                ph.setdefault("ai_classified", False)
                ph.setdefault("flow_prompt", "")
                ph.setdefault("flow_prompt_source", "")
                ph.setdefault("flow_prompt_notice", "")
                ph.setdefault("flow_video_path", "")
                ph.setdefault("flow_video_thumb", "")
                ph.setdefault("flow_video_duration", 0.0)
                # v1.6.0: 동영상 클립 속도·원음 유지·사진 화질 보강
                try:
                    ph["speed"] = float(min(max(float(ph.get("speed") or 1.0), 0.5), 2.0))
                except (TypeError, ValueError):
                    ph["speed"] = 1.0
                if ph.get("clip_audio") not in ("", "keep", "mute"):
                    ph["clip_audio"] = ""
                ph["enhance"] = bool(ph.get("enhance"))
        for ln in (data.get("script") or {}).get("lines") or []:
            if isinstance(ln, dict):
                ln.setdefault("photo_id", None)
        return data


def list_projects() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not config.PROJECTS_DIR.exists():
        return items
    for d in config.PROJECTS_DIR.iterdir():
        if not d.is_dir():
            continue
        p = load_project(d.name)
        if not p:
            continue
        photos = p.get("photos") or []
        selected = [ph for ph in photos if ph.get("selected") and not ph.get("excluded")]
        thumb = None
        first = selected[0] if selected else (photos[0] if photos else None)
        if first and _exists(p["id"], first.get("file", "")):
            thumb = f"/media/{p['id']}/{first.get('file', '')}"
        final = p.get("final") or {}
        items.append({
            "id": p["id"],
            "title": p.get("title") or "제목 없음",
            "stage": p.get("stage", "analysis"),
            "created_at": p.get("created_at", ""),
            "updated_at": p.get("updated_at", ""),
            "photo_count": len(photos),
            "selected_count": len(selected),
            "has_script": bool((p.get("script") or {}).get("lines")),
            "has_clips": bool((p.get("video") or {}).get("clips")),
            "has_final": bool(final.get("file")),
            "final_duration": final.get("duration", 0),
            "final_file": (f"/media/{p['id']}/{final.get('file', '')}?v={final.get('created_at', '')}"
                           if final.get("file") and _exists(p["id"], final["file"]) else None),
            "thumb": thumb,
        })
    items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return items


def _exists(pid: str, rel: str) -> bool:
    try:
        return (project_dir(pid) / rel).exists()
    except (ValueError, OSError):
        return False


def _safe_unlink(project_dir: Path, rel: str | None) -> None:
    """프로젝트 폴더 안의 파일만 안전하게 삭제한다."""
    if not rel:
        return
    try:
        root = project_dir.resolve()
        target = (project_dir / rel).resolve()
        if root == target or root not in target.parents:
            return
        if target.is_file():
            target.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass


def reorder_photos(project: dict[str, Any], photo_ids: list[str]) -> list[dict[str, Any]]:
    """photo_ids 순서대로 프로젝트 사진/동영상 클립 순서를 즉시 바꾸고 order(1..n)를 다시 매긴다.

    photo_ids 에 없는 사진은 기존 순서를 유지한 채 뒤에 붙인다. 호출한 쪽에서 save_project 를 수행한다.
    """
    photos = project.get("photos") or []
    by_id = {ph.get("id"): ph for ph in photos}
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_id in photo_ids or []:
        pid_ = str(raw_id)
        if pid_ in by_id and pid_ not in seen:
            seen.add(pid_)
            ordered.append(by_id[pid_])
    for ph in photos:
        if ph.get("id") not in seen:
            ordered.append(ph)
    for i, ph in enumerate(ordered, 1):
        ph["order"] = i
    project["photos"] = ordered
    return ordered


def delete_photo(project: dict[str, Any], photo_id: str) -> dict[str, Any] | None:
    """사진/동영상 클립 1개를 프로젝트에서 즉시 제거한다(파일·연결 클립·대본 photo_id 정리).

    반환: 제거된 photo dict (없으면 None). 호출한 쪽에서 save_project 를 수행한다.
    """
    photos = project.get("photos") or []
    target = next((ph for ph in photos if ph.get("id") == photo_id), None)
    if target is None:
        return None
    pid = project["id"]
    with _lock:
        d = project_dir(pid)
        project["photos"] = [ph for ph in photos if ph.get("id") != photo_id]
        for i, ph in enumerate(project["photos"], 1):
            ph["order"] = i
        # 이 컷으로 만든 영상 클립 제거
        video = project.get("video") or {}
        kept_clips = []
        for c in video.get("clips") or []:
            if c.get("photo_id") == photo_id:
                _safe_unlink(d, c.get("file"))
            else:
                kept_clips.append(c)
        if isinstance(video, dict) and "clips" in video:
            video["clips"] = kept_clips
            if kept_clips:
                video["duration"] = round(sum(float(c.get("duration") or 0) for c in kept_clips)
                                          - max(len(kept_clips) - 1, 0) * config.CROSSFADE, 3)
        # 대본 줄의 photo_id 연결 해제(줄 자체는 유지 → 음성 재생성 시 순서대로 재배정)
        script = project.get("script") or {}
        for ln in script.get("lines") or []:
            if ln.get("photo_id") == photo_id:
                ln["photo_id"] = None
        _safe_unlink(d, target.get("file"))
        _safe_unlink(d, target.get("thumb"))
        _safe_unlink(d, target.get("flow_video_path"))
        _safe_unlink(d, target.get("flow_video_thumb"))
    return target


def delete_project(pid: str) -> bool:
    with _lock:
        try:
            d = project_dir(pid)
        except ValueError:
            return False
        if not d.exists():
            return False
        shutil.rmtree(d, ignore_errors=True)
        return True


def media_url(pid: str, rel: str | None) -> str | None:
    if not rel:
        return None
    rel = rel.lstrip("/")
    return f"/media/{pid}/{rel}?v={int(datetime.now().timestamp())}"
