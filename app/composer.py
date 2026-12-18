"""5단계 완성본실 — 클립 연결(xfade) + TTS 오디오 + 한 줄 자막 번인 + `광고` 배지 → 1080×1920 H.264 MP4."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from . import config, overlays, video_engine
from .ffmpeg_utils import FFmpegRunError, probe_media, run_ffmpeg
from .store import now_iso


class ComposeError(RuntimeError):
    pass


def selected_photos(project: dict[str, Any]) -> list[dict[str, Any]]:
    photos = [p for p in (project.get("photos") or []) if p.get("selected") and not p.get("excluded")]
    return sorted(photos, key=lambda p: (p.get("order") or 0, p.get("name") or ""))


def _compute_clip_durations(n: int, audio_dur: float) -> tuple[float, float]:
    """(클립당 길이, 목표 영상 길이) 계산."""
    x = config.CROSSFADE
    target = max(audio_dur + 0.20, 1.0)
    d = (target + (n - 1) * x) / n
    d = min(max(d, config.MIN_CUT_DURATION), config.MAX_CUT_DURATION)
    video_len = n * d - (n - 1) * x
    return round(d, 3), video_len


def compose_final(project: dict[str, Any], project_dir: Path, *, burn_subtitles: bool = True,
                  show_ad: bool = True) -> dict[str, Any]:
    started = time.time()
    photos = selected_photos(project)
    if not photos:
        raise ComposeError("선택된 사진이 없습니다. 사진방에서 7~9장을 선택해 주세요.")
    tts = project.get("tts") or {}
    audio_rel = tts.get("audio_file") or ""
    audio_path = project_dir / audio_rel if audio_rel else None
    if not audio_path or not audio_path.exists():
        raise ComposeError("먼저 대본실에서 [음성·자막 생성]을 실행해 주세요.")
    audio_dur = float(tts.get("duration") or probe_media(audio_path).get("duration") or 0.0)
    if audio_dur <= 0:
        raise ComposeError("음성 파일 길이를 확인할 수 없습니다. 대본실에서 다시 생성해 주세요.")
    cues = tts.get("cues") or []
    max_chars = int(tts.get("max_chars") or 15)

    video_info = project.get("video") or {}
    provider = video_info.get("provider") or "free"
    existing_clips = {c.get("photo_id"): c for c in (video_info.get("clips") or []) if c.get("file")}

    n = len(photos)
    x = config.CROSSFADE
    work_dir = project_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1) 클립 준비 (무료 엔진: 음성 길이에 맞춰 컷 길이를 다시 계산해 렌더링)
    clip_files: list[Path] = []
    clip_durs: list[float] = []
    render_log: list[str] = []
    d_target, _ = _compute_clip_durations(n, audio_dur)
    if provider == "free":
        for i, ph in enumerate(photos):
            out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
            c = video_engine.render_clip(project_dir, ph, out, duration=d_target, index=i, log=render_log)
            clip_files.append(out)
            clip_durs.append(float(c["duration"] or d_target))
    else:
        # 유료 API 로 만든 클립을 그대로 사용 (파일이 없으면 무료 엔진으로 대체)
        for i, ph in enumerate(photos):
            rec = existing_clips.get(ph.get("id"))
            f = (project_dir / rec["file"]) if rec else None
            if not f or not f.exists():
                out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
                c = video_engine.render_clip(project_dir, ph, out, duration=d_target, index=i, log=render_log)
                clip_files.append(out)
                clip_durs.append(float(c["duration"] or d_target))
            else:
                clip_files.append(f)
                clip_durs.append(float(rec.get("duration") or probe_media(f).get("duration") or d_target))

    video_len = sum(clip_durs) - (n - 1) * x
    total = max(video_len, audio_dur + 0.20)
    if total <= 0.5:
        raise ComposeError("합성할 영상 길이가 너무 짧습니다.")

    # 2) 오버레이 소재 (자막 ASS 번인용 폰트 복사, 광고 배지 PNG)
    ass_rel = (tts or {}).get("ass_file") or "subs/subtitles.ass"
    ass_path = project_dir / ass_rel
    use_ass = bool(burn_subtitles and cues and ass_path.exists())
    if use_ass:
        fonts_dir = project_dir / "fonts"
        fonts_dir.mkdir(parents=True, exist_ok=True)
        font_src = overlays.find_font_path()
        if font_src and font_src.exists():
            dst_font = fonts_dir / "NotoSansKR-Bold.otf"
            if not dst_font.exists() or dst_font.stat().st_size != font_src.stat().st_size:
                shutil.copyfile(font_src, dst_font)
    badge_path: Path | None = None
    if show_ad:
        badge_path = overlays.ensure_ad_badge(project_dir, "광고")

    # 3) ffmpeg 필터 그래프 구성
    inputs: list[str] = []
    for f in clip_files:
        inputs += ["-i", str(f)]
    audio_idx = len(clip_files)
    inputs += ["-i", str(audio_path)]
    next_idx = audio_idx + 1
    badge_idx = None
    if badge_path is not None:
        badge_idx = next_idx
        next_idx += 1
        inputs += ["-loop", "1", "-framerate", "1", "-t", f"{total:.3f}", "-i", str(badge_path)]

    parts: list[str] = []
    for i in range(n):
        parts.append(
            f"[{i}:v]scale={config.VIDEO_W}:{config.VIDEO_H}:force_original_aspect_ratio=increase,"
            f"crop={config.VIDEO_W}:{config.VIDEO_H},fps={config.FPS},format=yuv420p,settb=AVTB,"
            f"setpts=PTS-STARTPTS[v{i}]"
        )
    cur = "v0"
    cum = clip_durs[0]
    for i in range(1, n):
        offset = max(cum - x, 0.0)
        out = f"x{i}"
        parts.append(f"[{cur}][v{i}]xfade=transition=fade:duration={x}:offset={offset:.3f}[{out}]")
        cum = cum + clip_durs[i] - x
        cur = out
    if total > cum + 0.02:
        parts.append(f"[{cur}]tpad=stop_mode=clone:stop_duration={total - cum + 0.1:.3f},"
                     f"trim=duration={total:.3f},setpts=PTS-STARTPTS,fps={config.FPS}[vt]")
        cur = "vt"
    # 자막 번인 — libass(ASS) 로 굵은 흰 글씨 + 반투명 박스 (한 줄 자막)
    if use_ass:
        # ffmpeg 를 프로젝트 폴더(cwd)에서 실행하므로 상대경로만 사용 → 경로 공백/드라이브 문제 없음
        parts.append(f"[{cur}]ass=filename={ass_rel}:fontsdir=fonts[vsub]")
        cur = "vsub"
    # 우측 상단 `광고` 배지
    if badge_idx is not None:
        parts.append(f"[{cur}][{badge_idx}:v]overlay=x=W-w-34:y=52:format=auto[oad]")
        cur = "oad"
    parts.append(f"[{cur}]format=yuv420p[vout]")
    parts.append(
        f"[{audio_idx}:a]aresample={config.AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[aout]"
    )
    fc = ";".join(parts)

    out_dir = project_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    final_tmp = out_dir / "final.tmp.mp4"
    final_path = out_dir / "final.mp4"
    args = [
        "-y", *inputs, "-filter_complex", fc, "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-level", "4.2", "-r", str(config.FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", str(config.AUDIO_RATE), "-ac", "2",
        "-t", f"{total:.3f}", "-movflags", "+faststart", str(final_tmp),
    ]
    try:
        run_ffmpeg(args, cwd=project_dir, timeout=900)
    except FFmpegRunError as exc:
        raise ComposeError(f"최종 합성에 실패했습니다: {exc}") from exc
    final_tmp.replace(final_path)

    info = probe_media(final_path)
    # 이번 합성에 쓴 클립 길이를 프로젝트에 반영
    for i, ph in enumerate(photos):
        rec = next((c for c in (video_info.get("clips") or []) if c.get("photo_id") == ph.get("id")), None)
        if rec is not None:
            rec["duration"] = round(clip_durs[i], 3)
    meta = {
        "file": "output/final.mp4",
        "duration": round(float(info.get("duration") or total), 3),
        "width": int(info.get("width") or config.VIDEO_W),
        "height": int(info.get("height") or config.VIDEO_H),
        "fps": info.get("fps"),
        "video_codec": info.get("video_codec", "h264"),
        "audio_codec": info.get("audio_codec", "aac"),
        "has_audio": bool(info.get("has_audio")),
        "size": int(info.get("size") or final_path.stat().st_size),
        "clip_count": n,
        "clip_duration": d_target,
        "burn_subtitles": use_ass,
        "show_ad": bool(badge_path is not None),
        "cue_count": len(cues),
        "render_seconds": round(time.time() - started, 1),
        "created_at": now_iso(),
        "warnings": render_log,
    }
    project["final"] = meta
    return meta
