"""5단계 완성본실 — 클립 연결(xfade) + TTS 오디오(+BGM 믹싱) + 한 줄 자막 번인
+ 오프닝 훅 타이틀 배너 + `광고` 배지 → 1080×1920 H.264 MP4.

100만 뷰 바이럴 공식 반영:
- 컷 리듬 프리셋(바이럴 빠른 템포 / 감성 브이로그 / 직접 설정)으로 컷 길이를 자동 배분
- 시네마틱 색감(선셋·오션·필름) 프리셋을 클립 렌더링에 적용
- 0.0~2.6초 오프닝 훅 타이틀 배너(세이프존 상단~중상단, Pillow PNG 오버레이)
- 무료 내장 BGM(파도 앰비언트·Lo-fi 패드) / 사용자 BGM 을 -18dB 로 믹싱(amix + 페이드아웃)
- 릴스/틱톡 UI 세이프존: 자막 MarginV 380 · 광고 배지 x=W-w-44, y=96
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from . import config, overlays, tts_engine, video_engine
from .ffmpeg_utils import FFmpegRunError, probe_media, run_ffmpeg
from .store import now_iso


class ComposeError(RuntimeError):
    pass


def selected_photos(project: dict[str, Any]) -> list[dict[str, Any]]:
    photos = [p for p in (project.get("photos") or []) if p.get("selected") and not p.get("excluded")]
    return sorted(photos, key=lambda p: (p.get("order") or 0, p.get("name") or ""))


def _compute_clip_durations(n: int, audio_dur: float, pacing: str | None = None,
                            custom_durs: list[float] | None = None) -> list[float]:
    """컷 리듬 프리셋에 맞춰 컷별 길이를 계산한다."""
    return video_engine.compute_durations(n, audio_dur, pacing, custom_durs)


def _resolve_bgm(project_dir: Path, tts: dict[str, Any], log: list[str]) -> tuple[Path | None, str]:
    """프로젝트 BGM 설정 → 실제 파일 경로. 내장 BGM 은 필요 시 ffmpeg 로 생성·캐시한다."""
    bgm = tts.get("bgm") or {}
    kind = str(bgm.get("kind") or "none")
    if kind in ("wave", "lofi"):
        try:
            return tts_engine.ensure_builtin_bgm(kind), kind
        except Exception as exc:  # noqa: BLE001
            log.append(f"builtin bgm ({kind}) failed: {exc}")
            return None, "none"
    if kind == "custom":
        rel = str(bgm.get("file") or "")
        p = project_dir / rel if rel else None
        if p is not None and p.exists():
            return p, "custom"
        log.append("custom bgm file missing; bgm skipped")
    return None, "none"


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
    pacing = video_info.get("pacing") if video_info.get("pacing") in video_engine.PACINGS else config.DEFAULT_PACING
    color_grade = (video_info.get("color_grade")
                   if video_info.get("color_grade") in video_engine.COLOR_GRADES else config.DEFAULT_COLOR_GRADE)

    script = project.get("script") or {}
    hook_text = str(script.get("hook_title") or "").strip()[:config.HOOK_TITLE_MAX]
    hook_style = (script.get("hook_style")
                  if script.get("hook_style") in overlays.HOOK_BANNER_STYLES else config.DEFAULT_HOOK_STYLE)
    hook_enabled = bool(script.get("hook_title_enabled", True)) and bool(hook_text)

    existing_clips = {c.get("photo_id"): c for c in (video_info.get("clips") or []) if c.get("file")}

    n = len(photos)
    x = config.CROSSFADE
    work_dir = project_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1) 클립 준비 — 컷 리듬 프리셋(바이럴 빠른 템포 / 감성 브이로그 / 직접 설정)으로 컷 길이 배분
    clip_plan = _compute_clip_durations(
        n, audio_dur, pacing, [float(ph.get("duration", config.SAMPLE_DURATION)) for ph in photos],
    )
    clip_files: list[Path] = []
    clip_durs: list[float] = []
    render_log: list[str] = []
    if provider == "free":
        for i, ph in enumerate(photos):
            out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
            c = video_engine.render_clip(project_dir, ph, out, duration=clip_plan[i], index=i,
                                         log=render_log, color_grade=color_grade)
            clip_files.append(out)
            clip_durs.append(float(c["duration"] or clip_plan[i]))
    else:
        # 유료 API 로 만든 클립을 그대로 사용 (파일이 없으면 무료 엔진으로 대체)
        for i, ph in enumerate(photos):
            rec = existing_clips.get(ph.get("id"))
            f = (project_dir / rec["file"]) if rec else None
            if not f or not f.exists():
                out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
                c = video_engine.render_clip(project_dir, ph, out, duration=clip_plan[i], index=i,
                                             log=render_log, color_grade=color_grade)
                clip_files.append(out)
                clip_durs.append(float(c["duration"] or clip_plan[i]))
            else:
                clip_files.append(f)
                clip_durs.append(float(rec.get("duration") or probe_media(f).get("duration") or clip_plan[i]))

    video_len = sum(clip_durs) - (n - 1) * x
    total = max(video_len, audio_dur + 0.20)
    if total <= 0.5:
        raise ComposeError("합성할 영상 길이가 너무 짧습니다.")

    # 2) 오버레이 소재 (자막 ASS 번인용 폰트 복사, 광고 배지 PNG, 오프닝 훅 배너 PNG, BGM)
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
    banner_info: dict[str, Any] | None = None
    if hook_enabled:
        try:
            banner_info = overlays.ensure_hook_banner(project_dir, hook_text, hook_style)
        except Exception as exc:  # noqa: BLE001
            render_log.append(f"hook banner failed: {exc}")
            banner_info = None
    bgm_path, bgm_kind = _resolve_bgm(project_dir, tts, render_log)
    try:
        bgm_volume_db = float((tts.get("bgm") or {}).get("volume_db", config.BGM_VOLUME_DB))
    except (TypeError, ValueError):
        bgm_volume_db = config.BGM_VOLUME_DB
    bgm_volume_db = min(max(bgm_volume_db, -40.0), -6.0)
    bgm_volume_linear = 10 ** (bgm_volume_db / 20.0)

    # 3) ffmpeg 입력 구성
    inputs: list[str] = []
    for f in clip_files:
        inputs += ["-i", str(f)]
    idx = len(clip_files)
    audio_idx = idx
    inputs += ["-i", str(audio_path)]
    idx += 1
    badge_idx = None
    if badge_path is not None:
        badge_idx = idx
        idx += 1
        inputs += ["-loop", "1", "-framerate", "1", "-t", f"{total:.3f}", "-i", str(badge_path)]
    banner_idx = None
    if banner_info is not None:
        banner_idx = idx
        idx += 1
        b_t = min(total, config.HOOK_BANNER_DURATION + 0.2)
        inputs += ["-loop", "1", "-framerate", str(config.FPS), "-t", f"{b_t:.3f}", "-i", str(banner_info["path"])]
    bgm_idx = None
    if bgm_path is not None:
        bgm_idx = idx
        idx += 1
        inputs += ["-stream_loop", "-1", "-i", str(bgm_path)]

    # 4) ffmpeg 필터 그래프 구성
    parts: list[str] = []
    # 유료 클립은 미리 색감이 안 입혀져 있으므로 여기서 보정 (무료 엔진은 render_clip 에서 이미 적용)
    grade_chain = ""
    if provider != "free":
        g = video_engine.grade_filter(color_grade)
        grade_chain = f"{g}," if g else ""
    for i in range(n):
        parts.append(
            f"[{i}:v]scale={config.VIDEO_W}:{config.VIDEO_H}:force_original_aspect_ratio=increase,"
            f"crop={config.VIDEO_W}:{config.VIDEO_H},fps={config.FPS},{grade_chain}format=yuv420p,settb=AVTB,"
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
    # 자막 번인 — libass(ASS) 로 굵은 흰 글씨 + 반투명 박스 (한 줄 자막, 세이프존 위 MarginV=380)
    if use_ass:
        # ffmpeg 를 프로젝트 폴더(cwd)에서 실행하므로 상대경로만 사용 → 경로 공백/드라이브 문제 없음
        parts.append(f"[{cur}]ass=filename={ass_rel}:fontsdir=fonts[vsub]")
        cur = "vsub"
    # 오프닝 후킹 타이틀 배너 (0.0 ~ 2.6초, 상단~중상단 세이프존)
    if banner_idx is not None and banner_info is not None:
        hook_end = float(config.HOOK_BANNER_DURATION)
        fade_d = 0.35
        fade_st = max(hook_end - fade_d, 0.05)
        parts.append(
            f"[{banner_idx}:v]format=rgba,fade=t=in:st=0:d=0.12:alpha=1,"
            f"fade=t=out:st={fade_st:.2f}:d={fade_d}:alpha=1[bnr]"
        )
        parts.append(
            f"[{cur}][bnr]overlay=x=(W-w)/2:y={int(banner_info['y'])}"
            f":enable='between(t,0,{hook_end:.2f})':format=auto[ohook]"
        )
        cur = "ohook"
    # 우측 상단 `광고` 배지 — 상단 UI 를 피한 안전 여백 (x=W-w-44, y=96)
    if badge_idx is not None:
        parts.append(
            f"[{cur}][{badge_idx}:v]overlay=x=W-w-{config.AD_BADGE_MARGIN_X}:y={config.AD_BADGE_Y}:format=auto[oad]"
        )
        cur = "oad"
    parts.append(f"[{cur}]format=yuv420p[vout]")
    if bgm_idx is not None:
        fade_start = max(total - 2.5, 0.0)
        parts.append(
            f"[{audio_idx}:a]aresample={config.AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[voicea]"
        )
        parts.append(
            f"[{bgm_idx}:a]aresample={config.AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"atrim=0:{total:.3f},volume={bgm_volume_linear:.5f},"
            f"afade=t=in:st=0:d=1.2,afade=t=out:st={fade_start:.3f}:d=2.5[bgma]"
        )
        parts.append(
            "[voicea][bgma]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            "alimiter=limit=0.95:level=false[aout]"
        )
    else:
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
        "-y", "-filter_complex_threads", "1", *inputs, "-filter_complex", fc, "-map", "[vout]", "-map", "[aout]",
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
        "clip_duration": round(sum(clip_durs) / n, 3) if n else 0.0,
        "cut_durations": [round(d, 3) for d in clip_durs],
        "pacing": pacing,
        "color_grade": color_grade,
        "hook_banner": bool(banner_info is not None),
        "hook_title": banner_info.get("text") if banner_info else "",
        "hook_style": hook_style if banner_info else "",
        "bgm_kind": bgm_kind if bgm_path is not None else "none",
        "bgm_volume_db": bgm_volume_db if bgm_path is not None else None,
        "burn_subtitles": use_ass,
        "show_ad": bool(badge_path is not None),
        "cue_count": len(cues),
        "render_seconds": round(time.time() - started, 1),
        "created_at": now_iso(),
        "warnings": render_log,
    }
    project["final"] = meta
    return meta
