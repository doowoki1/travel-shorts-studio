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
import zipfile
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
    if kind in config.BGM_BUILTIN_IDS:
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
                  show_progress: bool = True, show_whoosh: bool = True,
                  sfx_kind: str | None = None) -> dict[str, Any]:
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
    project_keep_audio = bool(video_info.get("keep_clip_audio", False))
    # v1.6.0 전환 SFX 종류: 요청값 > 프로젝트 설정 > 기본(whoosh). show_whoosh=False 이고 sfx_kind 미지정이면 없음
    if sfx_kind in config.SFX_IDS:
        sfx_choice = str(sfx_kind)
    else:
        vid_sfx = str(video_info.get("sfx_kind") or "")
        sfx_choice = vid_sfx if vid_sfx in config.SFX_IDS else config.DEFAULT_SFX
        if not show_whoosh:
            sfx_choice = "none"

    script = project.get("script") or {}
    language = str(script.get("language") or config.DEFAULT_LANGUAGE)
    if language not in config.LANGUAGE_IDS:
        language = config.DEFAULT_LANGUAGE
    hook_text = str(script.get("hook_title") or "").strip()[:config.hook_title_max(language)]
    hook_sub = str(script.get("hook_sub") or "").strip()[:config.hook_sub_max(language)]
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
                                         punch=(punch_first and i == 0),
                                         project_keep_audio=project_keep_audio)
            clip_files.append(out)
            paid_flags.append(False)
            actual_durs.append(float(c.get("duration") or plan_durs[i]))

    # v1.6.0 클립 원음 유지 — 컷별 클립에 오디오 스트림이 있고 원음 유지 설정이면 믹싱한다
    clip_audio_flags: list[bool] = []
    for i, ph in enumerate(photos):
        want = video_engine.clip_keep_audio(ph, project_keep_audio)
        has_a = False
        if want:
            try:
                has_a = bool(probe_media(clip_files[i]).get("has_audio"))
            except Exception:  # noqa: BLE001
                has_a = False
        clip_audio_flags.append(bool(want and has_a))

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
            banner_info = overlays.ensure_hook_banner(project_dir, hook_text, hook_style,
                                                       sub_text=hook_sub,
                                                       title_max=config.hook_title_max(language),
                                                       sub_max=config.hook_sub_max(language))
        except Exception as exc:  # noqa: BLE001
            render_log.append(f"hook banner failed: {exc}")
            banner_info = None

    # v1.6.0 정보 그래픽 오버레이 5종 — 특정 컷 또는 전체 구간에 얹는다
    graphic_events: list[dict[str, Any]] = []
    raw_items = ((project.get("graphics") or {}).get("items") or []) if isinstance(project.get("graphics"), dict) else []
    photo_index = {ph.get("id"): i for i, ph in enumerate(photos)}
    for gi, item in enumerate(raw_items):
        if not isinstance(item, dict) or item.get("enabled") is False:
            continue
        tmpl = str(item.get("template") or "")
        if tmpl not in overlays.GRAPHIC_TEMPLATE_IDS:
            continue
        target = str(item.get("target") or "all")
        if target and target != "all":
            if target not in photo_index:
                continue
            ci = photo_index[target]
            st = 0.05 if ci == 0 else starts[ci] + x + 0.02
            en_t = (total - 0.05) if ci == n - 1 else starts[ci] + clip_durs[ci] - x - 0.02
            if en_t <= st + 0.1:
                en_t = max(starts[ci] + clip_durs[ci] - 0.05, st + 0.2)
        else:
            st, en_t = 0.35, max(total - 0.15, 0.6)
        try:
            ginfo = overlays.ensure_graphic_overlay(project_dir, tmpl, item.get("fields") or {})
        except Exception as exc:  # noqa: BLE001
            render_log.append(f"graphic overlay ({tmpl}) failed: {exc}")
            continue
        graphic_events.append({"index": len(graphic_events), "template": tmpl, "target": target,
                               "start": round(st, 3), "end": round(en_t, 3),
                               "y": int(ginfo["y"]), "path": ginfo["path"],
                               "width": ginfo["width"], "height": ginfo["height"], "fields": ginfo["fields"]})
    # 같은 시간대에 겹치는 그래픽은 세로로 쌓아 서로 가리지 않게 한다 (자막 영역 1400px 위까지만)
    _placed: list[dict[str, float]] = []

    def _g_overlap(y: int, h: int, st: float, en_t: float) -> bool:
        for pl in _placed:
            if st < pl["end"] and pl["start"] < en_t:
                if y < pl["y"] + pl["h"] + 10 and pl["y"] < y + h + 10:
                    return True
        return False

    for ge in graphic_events:
        gh = int(ge["height"])
        y_top, y_limit = 448, max(448, 1400 - gh)
        chosen = None
        for y in range(min(max(int(ge["y"]), y_top), y_limit), y_limit + 1, 10):
            if not _g_overlap(y, gh, ge["start"], ge["end"]):
                chosen = y
                break
        if chosen is None:
            for y in range(y_top, y_limit + 1, 10):
                if not _g_overlap(y, gh, ge["start"], ge["end"]):
                    chosen = y
                    break
        if chosen is None:
            chosen = min(max(int(ge["y"]), y_top), y_limit)
        ge["y"] = int(chosen)
        _placed.append({"start": float(ge["start"]), "end": float(ge["end"]), "y": float(chosen), "h": float(gh)})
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
    # v1.6.0 정보 그래픽 오버레이 입력 — 표시 구간만큼만(itsoffset=start · t=dur) 디코딩해 메모리 폭증을 막는다
    for ge in graphic_events:
        ge["idx"] = idx
        idx += 1
        dur = max(float(ge["end"]) - float(ge["start"]), 0.2)
        inputs += ["-loop", "1", "-framerate", str(config.FPS), "-t", f"{dur:.3f}",
                   "-itsoffset", f"{float(ge['start']):.3f}", "-i", ge["path"]]
    # 전환 효과음 SFX (whoosh · pop · ding · click — 없음이면 생략)
    whoosh_idx = None
    if sfx_choice != "none" and n > 1:
        try:
            sfx_path = tts_engine.ensure_sfx(sfx_choice)
            whoosh_idx = idx
            idx += 1
            inputs += ["-i", str(sfx_path)]
        except Exception as exc:  # noqa: BLE001
            render_log.append(f"sfx ({sfx_choice}) failed: {exc}")
            whoosh_idx = None

    # v1.6.0 메모리 안정화 — 다수 입력(클립 7개 + 오버레이 PNG들)의 디코더 스레드를 1로 묶어 저사양 PC에서도 OOM 없이 합성
    _th_inputs: list[str] = []
    for _tok in inputs:
        if _tok == "-i":
            _th_inputs += ["-threads", "1"]
        _th_inputs.append(_tok)
    inputs = _th_inputs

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
        # v1.6.0 정보 그래픽 오버레이 — 지정 구간에만 표시
        for ge in graphic_events:
            gidx = ge["idx"]
            out_lbl = f"ogr{ge['index']}"
            parts.append(
                f"[{cur}][{gidx}:v]overlay=x=(W-w)/2:y={int(ge['y'])}"
                f":enable='between(t,{ge['start']:.3f},{ge['end']:.3f})':eof_action=pass:format=auto[{out_lbl}]"
            )
            cur = out_lbl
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
        # v1.6.0 클립 원음 유지 — 클립 오디오를 -10dB 덕킹해 내레이션·BGM과 믹싱
        if clip_audio_flags and any(clip_audio_flags):
            duck_linear = 10 ** (config.CLIP_AUDIO_DUCK_DB / 20.0)
            for i, has_a in enumerate(clip_audio_flags):
                if not has_a:
                    continue
                st_ms = int(round(max(starts[i], 0.0) * 1000))
                fade_st = max(starts[i] + clip_durs[i] - 0.30, starts[i])
                parts.append(
                    f"[{i}:a]aresample={config.AUDIO_RATE},"
                    "aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    f"atrim=0:{clip_durs[i]:.4f},asetpts=PTS-STARTPTS,"
                    f"volume={duck_linear:.5f},adelay={st_ms}|{st_ms},"
                    f"afade=t=out:st={fade_st:.3f}:d=0.30[ca{i}]"
                )
                mix_labels.append(f"ca{i}")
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

    # v1.6.0 커버 썸네일 PNG 자동 추출 (오프닝 훅 배너가 보이는 시점)
    cover_rel = ""
    try:
        cover_at = min(max(total * 0.12, 0.7), 1.5)
        cover_path = ensure_cover(project_dir, final_path, at=cover_at)
        cover_rel = str(cover_path.relative_to(project_dir)).replace("\\", "/")
    except Exception as exc:  # noqa: BLE001
        render_log.append(f"cover extract failed: {exc}")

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
        "bgm_bpm": (tts_engine.audio_analysis.bgm_effective_bpm(tts.get("bgm") if isinstance(tts.get("bgm"), dict) else {})
                    if bgm_path is not None else 0.0),
        "burn_subtitles": use_ass,
        "subtitle_style": tts.get("subtitle_style") or subtitles.DEFAULT_SUBTITLE_STYLE,
        "karaoke": bool(tts.get("karaoke", True)),
        "language": language,
        "beat_snap": tts.get("beat_snap") or {"enabled": False, "applied": False},
        "show_ad": bool(badge_path is not None),
        "show_progress": progress_applied,
        "progress_bar": (f"coral_top_{config.PROGRESS_BAR_HEIGHT}px" if progress_applied else ""),
        "sfx_kind": sfx_choice if whoosh_applied else "none",
        "sfx_whoosh": whoosh_applied,
        "sfx_whoosh_db": (config.WHOOSH_VOLUME_DB if whoosh_applied else None),
        "sfx_whoosh_cues": (n - 1 if whoosh_applied else 0),
        "clip_audio": {
            "project_setting": project_keep_audio,
            "clips": [i + 1 for i, fl in enumerate(clip_audio_flags) if fl],
            "duck_db": config.CLIP_AUDIO_DUCK_DB,
        },
        "graphics": [{"template": g["template"], "target": g["target"],
                      "start": g["start"], "end": g["end"], "fields": g["fields"]} for g in graphic_events],
        "cover": cover_rel,
        "cue_count": len(cues),
        "render_seconds": round(time.time() - started, 1),
        "created_at": now_iso(),
        "warnings": render_log,
    }
    project["final"] = meta
    return meta


# --------------------------------------------------------------------------- #
# v1.6.0 커버 썸네일 PNG + 업로드 메타데이터 묶음 ZIP
# --------------------------------------------------------------------------- #
def ensure_cover(project_dir: Path, final_path: Path | None = None, at: float = 1.0) -> Path:
    """완성 MP4에서 커버 썸네일 PNG(1080×1920)를 추출한다 → output/cover.png."""
    if final_path is None:
        final_path = project_dir / "output" / "final.mp4"
    if not final_path.exists():
        raise ComposeError("완성본이 아직 없습니다. 먼저 [최종 영상 합성]을 실행해 주세요.")
    out = project_dir / "output" / "cover.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = project_dir / "output" / "cover.tmp.png"
    run_ffmpeg(["-y", "-ss", f"{max(float(at), 0.0):.3f}", "-i", str(final_path),
                "-frames:v", "1", "-vf", f"scale={config.VIDEO_W}:{config.VIDEO_H}:flags=lanczos", str(tmp)], timeout=60)
    tmp.replace(out)
    return out


def build_metadata_text(project: dict[str, Any]) -> str:
    """업로드용 metadata.txt — 제목·훅·대본·해시태그·플랫폼별 캡션·설정 요약."""
    script = project.get("script") or {}
    tts = project.get("tts") or {}
    final = project.get("final") or {}
    analysis = project.get("analysis") or {}
    lang = str(script.get("language") or config.DEFAULT_LANGUAGE)
    lang_meta = config.language_meta(lang)
    fmt = script_engine_meta(script.get("format_template"))
    hook_style = script_engine_hook_meta(script.get("hook_style"))
    bgm = tts.get("bgm") if isinstance(tts.get("bgm"), dict) else {}
    bgm_kind = str(bgm.get("kind") or "none")
    bgm_meta = tts_engine.bgm_preset(bgm_kind) or {}
    bpm = tts_engine.audio_analysis.bgm_effective_bpm(bgm) if bgm_kind != "none" else 0.0
    lines = [str(ln.get("text") or "").replace("**", "") for ln in (script.get("lines") or [])]
    lines = [ln.strip() for ln in lines if ln.strip()]
    hashtags = [str(t) for t in (script.get("hashtags") or []) if str(t).strip()]
    out: list[str] = []
    out.append(f"🎬 {project.get('title') or 'AI 여행 쇼츠'} — 업로드 패키지 메타데이터")
    out.append("=" * 56)
    out.append(f"영상 길이: {float(final.get('duration') or 0):.1f}초 · {int(final.get('width') or config.VIDEO_W)}×{int(final.get('height') or config.VIDEO_H)} · {final.get('fps') or config.FPS}fps")
    out.append(f"언어: {lang_meta['label']} ({lang_meta['short']}) · 자막 스타일: {subtitles.subtitle_style_meta(tts.get('subtitle_style'))['label']} · 카라오케: {'ON' if tts.get('karaoke', True) else 'OFF'}")
    out.append(f"포맷 템플릿: {fmt.get('label', '-')} · 훅 스타일: {hook_style.get('label', '-')}")
    out.append(f"오프닝 훅: {script.get('hook_title') or '-'} / {script.get('hook_sub') or '-'}")
    if bgm_kind != "none":
        out.append(f"BGM: {bgm_meta.get('label') or bgm_kind}" + (f" · {bpm:.0f} BPM" if bpm > 0 else "")
                   + (f" · {bgm_meta.get('mood')}" if bgm_meta.get('mood') else ""))
    bs = tts.get("beat_snap") or {}
    if bs.get("applied"):
        out.append(f"비트 스냅: ON · {bs.get('bpm')} BPM · {bs.get('beats')}박 경계")
    sfx = final.get("sfx_kind") or video_info_sfx(project)
    out.append(f"전환 효과음: {sfx} · 컷 포인트 태그: {'ON' if final.get('show_hint_tags') else 'OFF'}")
    if (final.get("graphics") or []):
        names = [overlays.graphic_template(g.get("template"))["label"] for g in final["graphics"]]
        out.append("정보 그래픽: " + ", ".join(names))
    if (analysis.get("title") or "").strip():
        out.append(f"소재 숙소(참고): {analysis.get('title')}")
    out.append("")
    out.append("[오프닝 훅]")
    out.append(f"메인: {script.get('hook_title') or '-'}")
    out.append(f"서브: {script.get('hook_sub') or '-'}")
    out.append("")
    out.append("[대본]")
    out.extend(lines or ["(대본 없음)"])
    out.append("")
    out.append("[해시태그]")
    out.append(" ".join(hashtags) if hashtags else "(없음)")
    out.append("")
    caps = script.get("captions") if isinstance(script.get("captions"), dict) else {}
    for key, label in (("instagram", "인스타그램 릴스"), ("tiktok", "틱톡"), ("shorts", "유튜브 쇼츠")):
        c = caps.get(key) if isinstance(caps.get(key), dict) else {}
        out.append(f"[{label}]")
        out.append(str(c.get("caption") or "").strip() or "(캡션 없음)")
        tags = " ".join(str(t) for t in (c.get("hashtags") or []) if str(t).strip())
        if tags:
            out.append(tags)
        out.append("")
    out.append("[업로드 체크리스트]")
    out.append("- cover.png 를 썸네일로 지정하세요 (1080×1920)")
    out.append("- 세로형 9:16 · 릴스/틱톡/쇼츠에 그대로 업로드")
    out.append("- 대가성 광고 표시(광고 배지) 포함" if final.get("show_ad") else "- 광고 표시 없음")
    return "\n".join(out).rstrip() + "\n"


def script_engine_meta(fmt_id: str | None) -> dict[str, Any]:
    from . import script_engine
    for f in script_engine.FORMAT_TEMPLATES:
        if f["id"] == fmt_id:
            return f
    return script_engine.FORMAT_TEMPLATES[0]


def script_engine_hook_meta(style_id: str | None) -> dict[str, Any]:
    from . import script_engine
    return script_engine.hook_style_meta(style_id)


def video_info_sfx(project: dict[str, Any]) -> str:
    v = project.get("video") or {}
    k = str(v.get("sfx_kind") or "")
    return k if k in config.SFX_IDS else config.DEFAULT_SFX


def build_upload_package(project: dict[str, Any], project_dir: Path) -> Path:
    """업로드 패키지 ZIP — 완성 MP4 + 커버 PNG + metadata.txt."""
    final = project.get("final") or {}
    rel = final.get("file")
    final_path = project_dir / rel if rel else project_dir / "output" / "final.mp4"
    if not final_path.exists():
        raise ComposeError("완성본이 아직 없습니다. 먼저 [최종 영상 합성]을 실행해 주세요.")
    cover_path = project_dir / "output" / "cover.png"
    if not cover_path.exists():
        cover_path = ensure_cover(project_dir, final_path, at=min(max(float(final.get("duration") or 10) * 0.12, 0.7), 1.5))
        final["cover"] = "output/cover.png"
    title = re.sub(r"[^\w가-힣-]+", "_", str(project.get("title") or "shorts"))[:40] or "shorts"
    out = project_dir / "output" / "upload_package.zip"
    tmp = project_dir / "output" / "upload_package.tmp.zip"
    meta_text = build_metadata_text(project)
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(final_path, arcname=f"{title}_shorts.mp4", compress_type=zipfile.ZIP_STORED)
        zf.write(cover_path, arcname="cover.png", compress_type=zipfile.ZIP_STORED)
        zf.writestr("metadata.txt", meta_text.encode("utf-8"))
    tmp.replace(out)
    return out
