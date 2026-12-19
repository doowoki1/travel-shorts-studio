"""5단계 완성본실 — 클립 연결(리드미컬 전환) + TTS 오디오(+BGM 믹싱) + 한 줄 자막 번인
+ 오프닝 훅 타이틀 배너 + `광고` 배지 + 컷 포인트 태그 → 1080×1920 H.264 MP4.

v1.2.0:
- 화면-자막 1:1 동기화: TTS 단계에서 만든 컷 타임라인(cut_timeline)의 컷 길이·시작 시각을 그대로 사용해
  클립을 렌더링하고, xfade 오프셋·자막·음성·컷 포인트 태그가 모두 같은 시각 기준으로 배치된다.
  (컷 길이 = max(1.8초, 그 컷 음성 길이 + 크로스페이드 + 0.15초))
- 전환 효과: fade 고정 → fadewhite / zoomin / smoothup / wipeleft / circleopen 리드미컬 순환(실패 시 fade 폴백)
- 화질: 모든 클립을 lanczos 스케일 + 가벼운 unsharp(5:5:0.5:5:5:0.0) 로 1080×1920 유지
- 컷 한 줄 메모(caption_hint)가 있으면 좌상단 미니 포인트 태그(예: 실내 온수풀) 오버레이(옵션)

v1.3.0 무료 퀄리티 부스터:
- 상단 진행 바(show_progress, 기본 ON): 화면 맨 위(y=0, 6px)에 진행률에 따라 차오르는 코랄색 프로그레스 바
- 컷 전환 효과음(show_whoosh, 기본 ON): 0.25초 Soft Whoosh 를 컷이 바뀔 때마다 -22dB로 믹싱
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from typing import Any

from . import config, overlays, subtitles, tts_engine, video_engine
from .ffmpeg_utils import FFmpegRunError, probe_media, run_ffmpeg
from .store import now_iso


class ComposeError(RuntimeError):
    pass


def selected_photos(project: dict[str, Any]) -> list[dict[str, Any]]:
    photos = [p for p in (project.get("photos") or []) if p.get("selected") and not p.get("excluded")]
    return sorted(photos, key=lambda p: (p.get("order") or 0, p.get("name") or ""))


def _compute_clip_durations(n: int, audio_dur: float, pacing: str | None = None,
                            custom_durs: list[float] | None = None) -> list[float]:
    """컷 리듬 프리셋에 맞춰 컷별 길이를 계산한다(구버전 타임라인 없는 프로젝트용)."""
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
                  show_ad: bool = True, show_hint_tags: bool = True,
                  show_progress: bool = True, show_whoosh: bool = True) -> dict[str, Any]:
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
    pacing = video_info.get("pacing") if video_info.get("pacing") in video_engine.PACINGS else config.DEFAULT_PACING
    color_grade = (video_info.get("color_grade")
                   if video_info.get("color_grade") in video_engine.COLOR_GRADES else config.DEFAULT_COLOR_GRADE)

    script = project.get("script") or {}
    hook_text = str(script.get("hook_title") or "").strip()[:config.HOOK_TITLE_MAX]
    hook_sub = str(script.get("hook_sub") or "").strip()[:config.HOOK_SUB_MAX]
    hook_style = (script.get("hook_style")
                  if script.get("hook_style") in overlays.HOOK_BANNER_STYLES else config.DEFAULT_HOOK_STYLE)
    hook_enabled = bool(script.get("hook_title_enabled", True)) and bool(hook_text)
    punch_first = (pacing == "travelnote_shortcut")

    existing_clips = {c.get("photo_id"): c for c in (video_info.get("clips") or []) if c.get("file")}

    n = len(photos)
    x = config.CROSSFADE
    work_dir = project_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 0) 화면-자막 1:1 동기화 타임라인 확인
    timeline = tts.get("cut_timeline") or []
    ids = [ph.get("id") for ph in photos]
    sync = bool(timeline) and len(timeline) == n and [t.get("photo_id") for t in timeline] == ids
    if timeline and not sync:
        raise ComposeError("선택한 컷(개수·순서)이 음성 생성 이후 바뀌었습니다. "
                           "대본실에서 [음성·자막 생성]을 다시 실행해 주세요.")
    if sync:
        plan_durs = [float(t.get("duration") or config.SYNC_CUT_MIN) for t in timeline]
    else:
        plan_durs = _compute_clip_durations(
            n, audio_dur, pacing, [float(ph.get("duration", config.SAMPLE_DURATION)) for ph in photos],
        )

    # 1) 클립 준비 — 무료 컷은 타임라인 길이 그대로 다시 렌더링, 유료 AI 클립은 있으면 재사용
    clip_files: list[Path] = []
    paid_flags: list[bool] = []
    actual_durs: list[float] = []
    render_log: list[str] = []
    for i, ph in enumerate(photos):
        rec = existing_clips.get(ph.get("id"))
        paid = bool(rec and rec.get("provider") in ("veo", "kling", "runway") and rec.get("file")
                    and (project_dir / rec["file"]).exists())
        if paid:
            f = project_dir / rec["file"]
            clip_files.append(f)
            paid_flags.append(True)
            actual_durs.append(float(rec.get("duration") or probe_media(f).get("duration") or plan_durs[i]))
        else:
            out = project_dir / "clips" / f"clip_{i + 1:02d}.mp4"
            c = video_engine.render_clip(project_dir, ph, out, duration=plan_durs[i], index=i,
                                         log=render_log, color_grade=color_grade,
                                         punch=(punch_first and i == 0))
            clip_files.append(out)
            paid_flags.append(False)
            actual_durs.append(float(c.get("duration") or plan_durs[i]))

    if sync:
        clip_durs = plan_durs
    else:
        clip_durs = actual_durs
    starts: list[float] = []
    cur_t = 0.0
    for d in clip_durs:
        starts.append(cur_t)
        cur_t = cur_t + d - x
    video_len = sum(clip_durs) - max(n - 1, 0) * x
    total = video_len if sync else max(video_len, audio_dur + 0.20)
    if total <= 0.5:
        raise ComposeError("합성할 영상 길이가 너무 짧습니다.")

    # 2) 오버레이 소재 (자막 ASS, 광고 배지, 오프닝 훅 배너, 컷 포인트 태그, BGM)
    ass_rel = (tts or {}).get("ass_file") or "subs/subtitles.ass"
    ass_path = project_dir / ass_rel
    use_ass = bool(burn_subtitles and cues and ass_path.exists())
    # 컷 포인트 태그 (caption_hint 가 있는 컷에만, 그 컷이 화면에 보이는 동안 좌상단 배지 — 가벼운 ASS 레이어)
    tag_events: list[dict[str, Any]] = []
    if show_hint_tags:
        for i, ph in enumerate(photos):
            hint = re.sub(r"\s+", " ", str(ph.get("caption_hint") or "")).strip()
            if not hint:
                continue
            # 컷 i 가 화면에 완전히 드러나는 구간에만 표시(전환 구간에서 앞뒤 태그가 겹치지 않게)
            st = 0.05 if i == 0 else starts[i] + x + 0.02
            en_t = (total - 0.05) if i == n - 1 else starts[i] + clip_durs[i] - x - 0.02
            if en_t <= st + 0.1:
                en_t = max(starts[i] + clip_durs[i] - 0.05, st + 0.2)
            tag_events.append({"start": round(st, 3), "end": round(en_t, 3), "text": hint[:24]})
    tags_rel = "subs/tags.ass"
    use_tags = bool(tag_events)
    if use_tags:
        try:
            subtitles.write_tag_ass(tag_events, project_dir / tags_rel)
        except Exception as exc:  # noqa: BLE001
            render_log.append(f"hint tag ass failed: {exc}")
            use_tags = False
    if use_ass or use_tags:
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
            banner_info = overlays.ensure_hook_banner(project_dir, hook_text, hook_style, sub_text=hook_sub)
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
        inputs += ["-loop", "1", "-framerate", str(config.FPS), "-t", f"{total:.3f}", "-i", str(badge_path)]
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
    # (v1.2.0 컷 포인트 태그는 추가 입력 없이 libass 태그 레이어로 번인한다)

    # v1.3.0 상단 진행 바 — 화면 맨 위(y=0, 6px) 코랄색 바를 영상 진행률에 맞춰 채운다 (color 소스 + geq 알파 마스크)
    prog_idx = None
    if show_progress:
        prog_idx = idx
        idx += 1
        inputs += ["-f", "lavfi", "-i",
                   f"color=c={config.PROGRESS_BAR_COLOR}:s={config.VIDEO_W}x{config.PROGRESS_BAR_HEIGHT}"
                   f":r={config.FPS}:d={total:.3f}"]
    # v1.3.0 컷 전환 Soft Whoosh 효과음 (data/cache/sfx/whoosh.wav · 0.25초 · -22dB)
    whoosh_idx = None
    if show_whoosh and n > 1:
        try:
            whoosh_path = tts_engine.ensure_whoosh_sfx()
            whoosh_idx = idx
            idx += 1
            inputs += ["-i", str(whoosh_path)]
        except Exception as exc:  # noqa: BLE001
            render_log.append(f"whoosh sfx failed: {exc}")
            whoosh_idx = None

    # 4) ffmpeg 필터 그래프 구성 (전환 목록·부스터 옵션을 바꿔 재시도할 수 있게 함수로 만든다)
    def build_filter(tr_list: list[str], use_progress: bool = True,
                     use_whoosh: bool = True) -> tuple[str, list[str]]:
        parts: list[str] = []
        for i in range(n):
            d = clip_durs[i]
            grade_chain = ""
            if paid_flags[i]:
                g = video_engine.grade_filter(color_grade)
                grade_chain = f"{g}," if g else ""
            parts.append(
                f"[{i}:v]scale={config.VIDEO_W}:{config.VIDEO_H}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={config.VIDEO_W}:{config.VIDEO_H},setsar=1,fps={config.FPS},{grade_chain}"
                f"unsharp=5:5:0.5:5:5:0.0,format=yuv420p,"
                f"tpad=stop_mode=clone:stop_duration=1.0,trim=duration={d:.4f},"
                f"setpts=PTS-STARTPTS,settb=AVTB[v{i}]"
            )
        cur = "v0"
        used: list[str] = []
        for i in range(1, n):
            offset = max(starts[i], 0.0)
            tr = tr_list[(i - 1) % len(tr_list)] if tr_list else "fade"
            used.append(tr)
            out = f"x{i}"
            parts.append(f"[{cur}][v{i}]xfade=transition={tr}:duration={x}:offset={offset:.3f}[{out}]")
            cur = out
        if total > video_len + 0.02:
            parts.append(f"[{cur}]tpad=stop_mode=clone:stop_duration={total - video_len + 0.1:.3f},"
                         f"trim=duration={total:.3f},setpts=PTS-STARTPTS,fps={config.FPS}[vt]")
            cur = "vt"
        if use_ass:
            parts.append(f"[{cur}]ass=filename={ass_rel}:fontsdir=fonts[vsub]")
            cur = "vsub"
        if use_tags:
            parts.append(f"[{cur}]ass=filename={tags_rel}:fontsdir=fonts[vtag]")
            cur = "vtag"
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
        if badge_idx is not None:
            parts.append(
                f"[{cur}][{badge_idx}:v]overlay=x=W-w-{config.AD_BADGE_MARGIN_X}:y={config.AD_BADGE_Y}:format=auto[oad]"
            )
            cur = "oad"
        if prog_idx is not None and use_progress:
            pr, pg, pb = config.PROGRESS_BAR_RGB
            bar_h = config.PROGRESS_BAR_HEIGHT
            # 어두운 반투명 트랙 위에 진행률만큼 코랄 바가 차오른다(밝은 하늘에서도 잘 보이게)
            parts.append(f"[{cur}]drawbox=x=0:y=0:w=iw:h={bar_h}:color=black@0.22:t=fill[prog_track]")
            parts.append(
                f"[{prog_idx}:v]format=rgba,geq=r={pr}:g={pg}:b={pb}:"
                f"a='if(lte(X,W*T/{total:.3f}),255,0)',setsar=1[prog_bar]"
            )
            parts.append(f"[prog_track][prog_bar]overlay=x=0:y=0:format=auto[oprog]")
            cur = "oprog"
        parts.append(f"[{cur}]format=yuv420p[vout]")
        parts.append(
            f"[{audio_idx}:a]aresample={config.AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[voicea]"
        )
        mix_labels: list[str] = ["voicea"]
        if bgm_idx is not None:
            fade_start = max(total - 2.5, 0.0)
            parts.append(
                f"[{bgm_idx}:a]aresample={config.AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"atrim=0:{total:.3f},volume={bgm_volume_linear:.5f},"
                f"afade=t=in:st=0:d=1.2,afade=t=out:st={fade_start:.3f}:d=2.5[bgma]"
            )
            mix_labels.append("bgma")
        if whoosh_idx is not None and use_whoosh and n > 1:
            whoosh_linear = 10 ** (config.WHOOSH_VOLUME_DB / 20.0)
            k = n - 1
            pos_ms = [int(round(max(starts[i] - 0.08, 0.0) * 1000)) for i in range(1, n)]
            w_head = (f"[{whoosh_idx}:a]aresample={config.AUDIO_RATE},"
                      "aformat=sample_fmts=fltp:channel_layouts=stereo,")
            if k == 1:
                parts.append(f"{w_head}adelay={pos_ms[0]}|{pos_ms[0]},volume={whoosh_linear:.5f}[wh0]")
                mix_labels.append("wh0")
            else:
                parts.append(f"{w_head}asplit={k}" + "".join(f"[ws{j}]" for j in range(k)))
                for j, ms in enumerate(pos_ms):
                    parts.append(f"[ws{j}]adelay={ms}|{ms},volume={whoosh_linear:.5f}[wh{j}]")
                    mix_labels.append(f"wh{j}")
        if len(mix_labels) == 1:
            parts.append("[voicea]alimiter=limit=0.95:level=false[aout]")
        else:
            parts.append(
                "".join(f"[{lb}]" for lb in mix_labels)
                + f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
                "alimiter=limit=0.95:level=false[aout]"
            )
        return ";".join(parts), used

    out_dir = project_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    final_tmp = out_dir / "final.tmp.mp4"
    final_path = out_dir / "final.mp4"

    fancy = list(config.XFADE_TRANSITIONS) if n > 1 else []
    used_transitions: list[str] = []
    last_err: Exception | None = None
    progress_applied = False
    whoosh_applied = False
    variants: list[tuple[list[str], bool, bool]] = []
    if n > 1:
        variants.append((fancy, True, True))
        if fancy != ["fade"]:
            variants.append((["fade"], True, True))
    else:
        variants.append(([], True, True))
    variants.append((["fade"] if n > 1 else [], False, True))
    variants.append((["fade"] if n > 1 else [], False, False))
    for tr_list, use_prog, use_wh in variants:
        fc, used_transitions = build_filter(tr_list, use_prog, use_wh)
        args = [
            "-y", "-filter_complex_threads", "1", *inputs, "-filter_complex", fc, "-map", "[vout]",
            "-map", "[aout]", "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-level", "4.2", "-r", str(config.FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", str(config.AUDIO_RATE), "-ac", "2",
            "-t", f"{total:.3f}", "-movflags", "+faststart", str(final_tmp),
        ]
        try:
            run_ffmpeg(args, cwd=project_dir, timeout=900)
            last_err = None
            progress_applied = bool(prog_idx is not None and use_prog)
            whoosh_applied = bool(whoosh_idx is not None and use_wh)
            break
        except FFmpegRunError as exc:
            last_err = exc
            render_log.append(f"compose retry (progress={use_prog}, whoosh={use_wh})")
    if last_err is not None:
        raise ComposeError(f"최종 합성에 실패했습니다: {last_err}") from last_err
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
        "cut_starts": [round(s, 3) for s in starts],
        "pacing": pacing,
        "color_grade": color_grade,
        "sync": sync,
        "transitions": used_transitions,
        "show_hint_tags": use_tags,
        "hook_banner": bool(banner_info is not None),
        "hook_title": banner_info.get("text") if banner_info else "",
        "hook_sub": banner_info.get("sub_text") if banner_info else "",
        "hook_style": hook_style if banner_info else "",
        "bgm_kind": bgm_kind if bgm_path is not None else "none",
        "bgm_volume_db": bgm_volume_db if bgm_path is not None else None,
        "burn_subtitles": use_ass,
        "show_ad": bool(badge_path is not None),
        "show_progress": progress_applied,
        "progress_bar": (f"coral_top_{config.PROGRESS_BAR_HEIGHT}px" if progress_applied else ""),
        "sfx_whoosh": whoosh_applied,
        "sfx_whoosh_db": (config.WHOOSH_VOLUME_DB if whoosh_applied else None),
        "sfx_whoosh_cues": (n - 1 if whoosh_applied else 0),
        "cue_count": len(cues),
        "render_seconds": round(time.time() - started, 1),
        "created_at": now_iso(),
        "warnings": render_log,
    }
    project["final"] = meta
    return meta
