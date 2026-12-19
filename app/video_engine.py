"""3단계 영상실 — 무료 FFmpeg 엔진: 사진 1장 → 9:16 1080×1920 Ken Burns 클립(2.5~3.5초)."""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from . import config, overlays
from .ffmpeg_utils import FFmpegRunError, probe_media, run_ffmpeg

CAMERA_MOVES: dict[str, str] = {
    "zoom_in": "줌인",
    "zoom_out": "줌아웃",
    "pan_lr": "좌우패닝",
    "drone_up": "드론상승",
    "handheld_walk": "핸드헬드 워크",
}
CAMERA_PROMPT_EN: dict[str, str] = {
    "zoom_in": "slow cinematic push in",
    "zoom_out": "slow pull back",
    "pan_lr": "smooth horizontal pan",
    "drone_up": "rising drone shot",
    "handheld_walk": "handheld walking shot, gentle forward push with subtle natural handheld shake",
}
EFFECTS: dict[str, str] = {
    "none": "기본",
    "mist": "온천 김/안개",
    "sparkle": "반짝임",
    "glow": "글로우/햇살 빛번짐",
}

# 100만 뷰 쇼츠 분석 + @travel___note 벤치마킹 — 컷 리듬 프리셋 (pattern interrupt용 빠른 첫 컷)
PACINGS: dict[str, dict[str, str]] = {
    "travelnote_shortcut": {
        "id": "travelnote_shortcut",
        "label": "🔥 트래블노트 숏컷 (1.4초 빠른 컷)",
        "desc": "1컷 1.4초 기본 + 오프닝 줌 펀치 → 본문 1.4~2.0초 빠른 컷 (대사 길이에 맞춰 자동 동기화 · 추천 기본값)",
    },
    "viral_fast": {
        "id": "viral_fast",
        "label": "🔥 바이럴 빠른 템포",
        "desc": "첫 2컷 1.8초 → 중간 2.3초 → 마지막 2.5초",
    },
    "vlog_calm": {
        "id": "vlog_calm",
        "label": "🌿 감성 브이로그 템포",
        "desc": "2.8~3.2초 균일한 여유로운 컷",
    },
    "custom": {
        "id": "custom",
        "label": "✍️ 직접 설정 (컷별 길이)",
        "desc": "사진 카드에서 정한 컷 길이(2.5~3.5초)를 그대로 사용",
    },
}
PACINGS_LIST: list[dict[str, str]] = [PACINGS[k] for k in ("travelnote_shortcut", "viral_fast", "vlog_calm", "custom")]

# 시네마틱 색감 보정 프리셋 (ffmpeg eq · colorbalance · vignette)
COLOR_GRADES: dict[str, dict[str, str]] = {
    "none": {"id": "none", "label": "기본(원본)", "desc": "색감 보정 없음", "filter": ""},
    "sunset": {
        "id": "sunset",
        "label": "🌅 따뜻한 선셋",
        "desc": "따뜻한 골든아워 톤 — 노을·바다 사진에 잘 어울려요",
        "filter": ("eq=saturation=1.12:contrast=1.05:brightness=0.02:gamma_r=1.06:gamma_b=0.94,"
                   "colorbalance=rs=0.08:gs=0.02:bs=-0.06:rm=0.06:bm=-0.05"),
    },
    "ocean": {
        "id": "ocean",
        "label": "🌊 청량 오션",
        "desc": "맑고 시원한 블루 톤 — 수영장·오션뷰에 잘 어울려요",
        "filter": ("eq=saturation=1.15:contrast=1.04:brightness=0.01:gamma_b=1.05,"
                   "colorbalance=rs=-0.05:gs=0.02:bs=0.10:rm=-0.04:bm=0.07"),
    },
    "film": {
        "id": "film",
        "label": "🎞️ 필름 무드",
        "desc": "살짝 낮은 채도 + 비네팅으로 영화 같은 분위기",
        "filter": ("eq=saturation=0.86:contrast=1.10:brightness=0.015:gamma=0.98,"
                   "colorbalance=rs=0.05:gs=0.01:bs=-0.04:rm=0.03:bm=-0.02,vignette=PI/5"),
    },
}
COLOR_GRADES_LIST: list[dict[str, str]] = [
    {k: v[k] for k in ("id", "label", "desc")} for v in COLOR_GRADES.values()
]

# Ken Burns 계산용 고해상도 작업 캔버스 (1080x1920의 2배)
WORK_W, WORK_H = config.VIDEO_W * 2, config.VIDEO_H * 2


def clamp_duration(d: float) -> float:
    """렌더링 가능한 절대 컷 길이 범위로 제한한다(동기화 컷은 음성 길이에 따라 늘어날 수 있음)."""
    return float(min(max(float(d or config.SAMPLE_DURATION), config.CUT_HARD_MIN), config.CUT_RENDER_MAX))


def clamp_photo_duration(d: float) -> float:
    """사진 카드에서 직접 고르는 컷 길이 범위(2.5~3.5초)."""
    return float(min(max(float(d or config.SAMPLE_DURATION), config.MIN_CUT_DURATION), config.MAX_CUT_DURATION))


def base_pattern(n: int, pacing: str | None = None) -> list[float]:
    """음성 길이와 무관한 기본 컷 길이 패턴."""
    pacing = pacing if pacing in PACINGS else config.DEFAULT_PACING
    if n <= 0:
        return []
    if pacing == "vlog_calm":
        return [3.0] * n
    if pacing == "travelnote_shortcut":
        if n == 1:
            return [1.4]
        if n == 2:
            return [1.4, 1.8]
        return [1.4] + [1.6] * (n - 2) + [1.9]
    if n == 1:
        return [2.5]
    if n == 2:
        return [1.8, 2.5]
    return [1.8, 1.8] + [2.3] * (n - 3) + [2.5]


def compute_durations(n: int, audio_dur: float, pacing: str | None = None,
                      custom_durs: list[float] | None = None) -> list[float]:
    """음성 길이에 맞춰 컷별 길이를 계산한다.

    - viral_fast: 첫 2컷 1.8초 고정, 마지막 2.5초 고정, 중간 컷을 2.3초 기준으로 음성 길이에 맞게 조정
    - vlog_calm: 2.8~3.2초 균일
    - custom: 사진 카드에서 정한 컷별 길이 그대로
    """
    pacing = pacing if pacing in PACINGS else config.DEFAULT_PACING
    if n <= 0:
        return []
    if pacing == "custom" and custom_durs:
        durs = [round(clamp_photo_duration(float(d or config.SAMPLE_DURATION)), 3) for d in custom_durs[:n]]
        while len(durs) < n:
            durs.append(round(clamp_photo_duration(config.SAMPLE_DURATION), 3))
        return durs
    x = config.CROSSFADE
    target = max(float(audio_dur or 0.0) + 0.20, 1.0)
    need = target + (n - 1) * x          # 클립 길이 합계 목표 (크로스페이드 보정)
    if pacing == "vlog_calm":
        d = min(max(need / n, 2.8), 3.2)
        return [round(d, 3)] * n
    if pacing == "travelnote_shortcut":
        # v1.5.0 @travel___note 숏컷 템포: 1컷 1.4초 시그니처 + 본문 1.4~2.0초
        if n == 1:
            return [round(min(max(need, 1.3), 3.0), 3)]
        durs = list(base_pattern(n, pacing))
        lo, hi = 1.25, 3.0
        rem = need - sum(durs)
        for _ in range(8):
            if abs(rem) < 0.02:
                break
            idxs = [i for i in range(1, n - 1)
                    if (durs[i] < hi if rem > 0 else durs[i] > lo)]
            if not idxs:
                idxs = [i for i in range(n) if (durs[i] < hi if rem > 0 else durs[i] > lo)]
            if not idxs:
                break
            share = rem / len(idxs)
            for i in idxs:
                nd = min(max(durs[i] + share, lo), hi)
                rem -= (nd - durs[i])
                durs[i] = nd
        return [round(d, 3) for d in durs]
    # viral_fast
    if n == 1:
        return [round(min(max(need, config.CUT_HARD_MIN), config.CUT_HARD_MAX), 3)]
    durs = list(base_pattern(n, "viral_fast"))
    free = list(range(2, n - 1)) if n > 3 else []
    if free:
        add = (need - sum(durs)) / len(free)
        for i in free:
            durs[i] = min(max(durs[i] + add, 1.5), config.CUT_HARD_MAX)
    rem = need - sum(durs)
    for _ in range(6):
        if abs(rem) < 0.02:
            break
        idxs = [i for i in range(n)
                if (durs[i] < config.CUT_HARD_MAX if rem > 0 else durs[i] > config.CUT_HARD_MIN)]
        if not idxs:
            break
        share = rem / len(idxs)
        for i in idxs:
            nd = min(max(durs[i] + share, config.CUT_HARD_MIN), config.CUT_HARD_MAX)
            rem -= (nd - durs[i])
            durs[i] = nd
    return [round(d, 3) for d in durs]


def grade_filter(color_grade: str | None) -> str:
    g = COLOR_GRADES.get(color_grade or "none") or COLOR_GRADES["none"]
    return g.get("filter", "")


def _prepare_base_image(src: Path, dst: Path, people: bool) -> Path:
    """9:16 으로 꽉 차게 크롭·리사이즈(+ 무료 '사람 넣기' 실루엣 합성) 후 PNG 저장."""
    im = Image.open(src)
    im = ImageOps.exif_transpose(im).convert("RGB")
    sw, sh = im.size
    target_ratio = WORK_W / WORK_H
    ratio = sw / sh
    if ratio > target_ratio:      # 원본이 더 넓으면 좌우 크롭
        new_w = int(sh * target_ratio)
        x0 = (sw - new_w) // 2
        im = im.crop((x0, 0, x0 + new_w, sh))
    elif ratio < target_ratio:    # 원본이 더 길면 위쪽을 살짝 남기고 세로 크롭
        new_h = int(sw / target_ratio)
        y0 = int((sh - new_h) * 0.42)
        im = im.crop((0, y0, sw, y0 + new_h))
    im = im.resize((WORK_W, WORK_H), Image.LANCZOS)
    if people:
        ov_path = overlays.ensure_people_overlay()
        ov = Image.open(ov_path).convert("RGBA").resize((WORK_W, WORK_H), Image.LANCZOS)
        im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
    im.save(dst, "PNG", compress_level=3)
    return dst


def _kenburns_expr(camera: str, frames: int, reverse: bool = False, punch: bool = False) -> tuple[str, str, str]:
    n = max(frames - 1, 1)
    p = f"(on/{n})"
    # v1.5.0 첫 컷 오프닝 줌 펀치 — 시작 순간 0.14배 강하게 당겼다가 약 0.5초에 걸쳐 풀린다
    bump = f"+0.14*exp(-on/{float(config.HOOK_PUNCH_DECAY):.1f})" if punch else ""
    center_x = "iw/2-(iw/zoom/2)"
    center_y = "ih/2-(ih/zoom/2)"
    if camera == "zoom_out":
        z = f"1.13-0.13*{p}{bump}"
        x, y = center_x, center_y
    elif camera == "pan_lr":
        z = f"1.16{bump}"
        if reverse:
            x = f"(iw-iw/zoom)*(1-{p})"
        else:
            x = f"(iw-iw/zoom)*{p}"
        y = center_y
    elif camera == "drone_up":
        z = f"1.18-0.03*{p}{bump}"
        x = center_x
        y = f"(ih-ih/zoom)*(1-{p})"
    elif camera == "handheld_walk":
        # 미세한 손떨림(고주파 사인) + 부드러운 전진감(줌 천천히 당김) — 핸드헬드 워킹감
        z = f"1.05+0.09*{p}{bump}"
        x = f"{center_x}+12*sin(on*0.95)+5*sin(on*2.6)"
        y = f"{center_y}+10*sin(on*0.78+1.1)+4*sin(on*2.2)"
    else:  # zoom_in
        z = f"1+0.13*{p}{bump}"
        x, y = center_x, center_y
    return z, x, y


def _sparkle_inputs(rng: random.Random) -> list[dict[str, Any]]:
    """반짝임 위치/타이밍 파라미터 7개."""
    out = []
    sizes = [64, 88, 108, 76, 96, 62, 104, 80]
    for i in range(8):
        size = sizes[i]
        out.append({
            "x": rng.randint(20, config.VIDEO_W - size - 20),
            "y": rng.randint(140, int(config.VIDEO_H * 0.66)),
            "size": size,
            "period": round(rng.uniform(1.5, 2.3), 2),
            "on": round(rng.uniform(0.30, 0.52), 2),
            "off": round(rng.uniform(0.0, 2.2), 2),
        })
    return out


def _render_video_clip(project_dir: Path, photo: dict[str, Any], out_path: Path, dur: float,
                       color_grade: str | None = None, log: list[str] | None = None,
                       src_rel: str | None = None, flow: bool = False,
                       keep_audio: bool = False) -> dict[str, Any]:
    """업로드한 동영상 클립 / Google Flow 결과 영상 → 9:16 세로 크롭 + 트리밍으로 컷 길이를 맞춤.

    v1.6.0:
    - 원본 사용 한도를 3.5초 → 최대 8초(컷 길이·속도에 맞춤)로 완화
    - 컷별 속도 조절(0.5× 슬로우 ~ 2.0× 배속, photo['speed'])
    - `클립 원음 유지`(keep_audio)가 켜지면 클립 오디오를 살려(배속은 atempo로 피치 유지) AAC로 저장
    """
    src = project_dir / (src_rel or photo["file"])
    if not src.exists():
        raise FileNotFoundError(f"동영상 파일이 없습니다: {src_rel or photo['file']}")
    info = probe_media(src)
    src_dur = float(info.get("duration") or 0.0)
    try:
        speed = float(photo.get("speed") or 1.0)
    except (TypeError, ValueError):
        speed = 1.0
    speed = min(max(speed, config.CLIP_SPEED_MIN), config.CLIP_SPEED_MAX)
    max_src = float(config.FLOW_CLIP_MAX_SOURCE if flow else config.VIDEO_CLIP_MAX_SOURCE)
    nominal = max(dur * speed, 0.2)        # 이 속도로 채우는 데 필요한 원본 길이
    src_avail = src_dur if src_dur > 0 else nominal
    use_src = max(min(src_avail, max_src, nominal), 0.2)
    factor = max(min(dur / use_src, 8.0), 0.125)   # PTS 배율(>1 느리게, <1 빠르게)
    frames = max(2, int(round(dur * config.FPS)))
    grade_id = color_grade if color_grade in COLOR_GRADES else "none"
    grade = grade_filter(grade_id)
    grade_chain = f"{grade}," if grade else ""
    src_has_audio = bool(info.get("has_audio")) and bool(keep_audio)

    video_chain = (
        f"[0:v]trim=start=0:duration={use_src:.3f},setpts=PTS-STARTPTS,"
        f"setpts=PTS*{factor:.5f},fps={config.FPS},"
        f"scale={config.VIDEO_W}:{config.VIDEO_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={config.VIDEO_W}:{config.VIDEO_H},{grade_chain}"
        f"unsharp=5:5:0.5:5:5:0.0,tpad=stop_mode=clone:stop_duration=0.5,"
        f"trim=duration={dur:.4f},setpts=PTS-STARTPTS,format=yuv420p[vout]"
    )
    video_plain = (
        f"[0:v]trim=start=0:duration={use_src:.3f},setpts=PTS-STARTPTS,setpts=PTS*{factor:.5f},fps={config.FPS},"
        f"scale={config.VIDEO_W}:{config.VIDEO_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={config.VIDEO_W}:{config.VIDEO_H},tpad=stop_mode=clone:stop_duration=0.5,"
        f"trim=duration={dur:.4f},setpts=PTS-STARTPTS,format=yuv420p[vout]"
    )

    def _audio_chain() -> str:
        # 영상 PTS 배율 factor → 오디오 재생 속도는 1/factor (피치 유지 atempo)
        tempo = 1.0 / factor
        chain = _atempo_chain(tempo)
        return (
            f";[0:a]atrim=start=0:duration={use_src:.3f},asetpts=PTS-STARTPTS,{chain},"
            f"aresample={config.AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad,atrim=0:{dur:.4f},asetpts=PTS-STARTPTS,"
            f"afade=t=out:st={max(dur - 0.08, 0.0):.3f}:d=0.08[aout]"
        )

    def _build_args(vfc: str, with_audio: bool) -> list[str]:
        fc = vfc + (_audio_chain() if with_audio else "")
        a = ["-y", "-i", str(src), "-filter_complex", fc, "-map", "[vout]"]
        if with_audio:
            a += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-ar", str(config.AUDIO_RATE), "-ac", "2"]
        else:
            a += ["-an"]
        a += ["-frames:v", str(frames), "-r", str(config.FPS), "-c:v", "libx264", "-preset", "fast",
              "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)]
        return a

    out_path.parent.mkdir(parents=True, exist_ok=True)
    audio_ok = src_has_audio
    try:
        run_ffmpeg(_build_args(video_chain, src_has_audio), timeout=300)
    except FFmpegRunError:
        if log is not None:
            log.append(f"video clip render failed ({photo.get('id')}); retry plain")
        try:
            run_ffmpeg(_build_args(video_plain, src_has_audio), timeout=300)
        except FFmpegRunError:
            if src_has_audio:
                if log is not None:
                    log.append(f"video clip audio mix failed ({photo.get('id')}); retry silent")
                run_ffmpeg(_build_args(video_plain, False), timeout=300)
                audio_ok = False
            else:
                raise
    info_out = probe_media(out_path)
    return {
        "photo_id": photo.get("id"),
        "file": str(out_path.relative_to(project_dir)).replace("\\", "/"),
        "duration": round(float(info_out.get("duration") or dur), 3),
        "camera": "flow_video" if flow else "video",
        "effect": "none",
        "people": False,
        "color_grade": grade_id,
        "provider": "free",
        "kind": "video",
        "flow_video": bool(flow),
        "src_used": round(use_src, 3),
        "speed": round(speed, 3),
        "time_factor": round(factor, 4),
        "keep_audio": bool(audio_ok),
        "has_audio": bool(info_out.get("has_audio")),
    }


def _atempo_chain(ratio: float) -> str:
    """atempo 체인 — 0.5~2.0 범위를 벗어나는 배율도 여러 단계로 안전하게 표현."""
    r = min(max(float(ratio), 0.125), 8.0)
    parts: list[str] = []
    while r > 2.0:
        parts.append("atempo=2.0")
        r /= 2.0
    while r < 0.5:
        parts.append("atempo=0.5")
        r /= 0.5
    parts.append(f"atempo={r:.5f}")
    return ",".join(parts)


def clip_keep_audio(photo: dict[str, Any], project_keep_audio: bool = False) -> bool:
    """컷별 clip_audio('keep'/'mute'/빈값) 우선, 빈값이면 프로젝트 설정을 따른다."""
    mode = str(photo.get("clip_audio") or "").strip().lower()
    if mode == "keep":
        return True
    if mode == "mute":
        return False
    return bool(project_keep_audio)


def render_clip(project_dir: Path, photo: dict[str, Any], out_path: Path, duration: float | None = None,
                index: int = 0, log: list[str] | None = None, color_grade: str | None = None,
                punch: bool = False, project_keep_audio: bool = False) -> dict[str, Any]:
    """사진 1장 → Ken Burns 무빙 클립 / 동영상 클립 → 9:16 세로 크롭·배속 클립 MP4 로 렌더링한다."""
    dur = clamp_duration(duration if duration is not None else photo.get("duration", config.SAMPLE_DURATION))
    keep_audio = clip_keep_audio(photo, project_keep_audio)
    # v1.4.0: Google Flow 결과 영상이 연결된 컷은 원본 사진 대신 그 동영상으로 9:16 세로 크롭/트리밍
    flow_rel = str(photo.get("flow_video_path") or "").strip()
    if flow_rel and (project_dir / flow_rel).exists():
        return _render_video_clip(project_dir, photo, out_path, dur, color_grade=color_grade, log=log,
                                  src_rel=flow_rel, flow=True, keep_audio=keep_audio)
    if photo.get("kind") == "video":
        return _render_video_clip(project_dir, photo, out_path, dur, color_grade=color_grade, log=log,
                                  keep_audio=keep_audio)
    frames = max(2, int(round(dur * config.FPS)))
    camera = photo.get("camera") if photo.get("camera") in CAMERA_MOVES else "zoom_in"
    effect = photo.get("effect") if photo.get("effect") in EFFECTS else "none"
    grade_id = color_grade if color_grade in COLOR_GRADES else "none"
    grade = grade_filter(grade_id)
    grade_chain = f"{grade}," if grade else ""
    people = bool(photo.get("people"))
    enhance = bool(photo.get("enhance"))   # v1.6.0 저해상도 사진 화질 보강(hqdn3d + 강한 unsharp)
    enhance_pre = f"{config.ENHANCE_HQDN3D}," if enhance else ""
    sharp = config.ENHANCE_UNSHARP if enhance else "unsharp=5:5:0.5:5:5:0.0"
    reverse = (index % 2 == 1)  # 좌우패닝 방향을 컷마다 번갈아

    src = project_dir / photo["file"]
    if not src.exists():
        raise FileNotFoundError(f"사진 파일이 없습니다: {photo['file']}")
    work_dir = project_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    base_png = work_dir / f"base_{photo['id']}.png"
    _prepare_base_image(src, base_png, people)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    z, x, y = _kenburns_expr(camera, frames, reverse, punch=bool(punch and index == 0))
    kb = (f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={config.VIDEO_W}x{config.VIDEO_H}"
          f":fps={config.FPS}")
    src_chain = f"[0:v]{enhance_pre}{kb}"
    src_chain_plain = f"[0:v]{enhance_pre}{kb}"

    inputs: list[str] = ["-i", str(base_png)]
    if effect == "mist":
        fog = overlays.ensure_fog_texture()
        t_in = f"{dur + 0.3:.2f}"
        inputs += ["-loop", "1", "-framerate", str(config.FPS), "-t", t_in, "-i", str(fog)]
        inputs += ["-loop", "1", "-framerate", str(config.FPS), "-t", t_in, "-i", str(fog)]
        fc = (
            f"{src_chain},format=rgba[kb];"
            f"[1:v]format=rgba,colorchannelmixer=aa=0.95[fg1];"
            f"[2:v]format=rgba,colorchannelmixer=aa=0.55[fg2];"
            f"[kb][fg1]overlay=x='-34+22*sin(t*0.7)':y='-26-t*20':format=auto[k1];"
            f"[k1][fg2]overlay=x='22-26*sin(t*0.5)':y='-74-t*13':format=auto,{grade_chain}{sharp},format=yuv420p[vout]"
        )
    elif effect == "glow":
        # v1.3.0 글로우/햇살 빛번짐 — 밝은 부분을 크게 블러해 screen 블렌딩(따뜻한 햇살 번짐)
        fc = (
            f"{src_chain},format=gbrp,split=2[g0][g1];"
            "[g1]gblur=sigma=18,eq=brightness=0.08:contrast=0.92:saturation=1.12[gl];"
            f"[g0][gl]blend=all_mode=screen:all_opacity=0.38,colorbalance=rs=0.04:gs=0.02:bs=-0.03,"
            f"{grade_chain}{sharp},format=yuv420p[vout]"
        )
    elif effect == "sparkle":
        rng = random.Random(int(hashlib.md5(f"{photo.get('id', '')}-{index}".encode()).hexdigest()[:8], 16))
        sparks = _sparkle_inputs(rng)
        sprite = overlays.ensure_sparkle_sprite()
        t_in = f"{dur + 0.3:.2f}"
        for _ in sparks:
            inputs += ["-loop", "1", "-framerate", str(config.FPS), "-t", t_in, "-i", str(sprite)]
        parts = [f"{src_chain},format=yuv420p[kb];"]
        prev = "kb"
        for j, sp in enumerate(sparks):
            idx = j + 1
            parts.append(f"[{idx}:v]scale={sp['size']}:{sp['size']},format=rgba[s{j}];")
            nxt = f"k{j}"
            parts.append(
                f"[{prev}][s{j}]overlay=x={sp['x']}:y={sp['y']}"
                f":enable='lt(mod(t+{sp['off']},{sp['period']}),{sp['on']})':format=auto[{nxt}];"
            )
            prev = nxt
        parts.append(f"[{prev}]{grade_chain}{sharp},format=yuv420p[vout]")
        fc = "".join(parts)
    else:
        fc = f"{src_chain},{grade_chain}{sharp},format=yuv420p[vout]"

    args = ["-y", *inputs, "-filter_complex", fc, "-map", "[vout]", "-frames:v", str(frames),
            "-r", str(config.FPS), "-c:v", "libx264", "-preset", "fast", "-crf", "19",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(out_path)]
    try:
        run_ffmpeg(args, timeout=300)
    except FFmpegRunError:
        if log is not None:
            log.append(f"clip render failed ({photo.get('id')}); retry with plain zoom")
        # 효과 필터 실패 시 기본 엔진으로 한 번 더 시도 (안정성)
        fc_plain = f"{src_chain_plain},{grade_chain}{sharp},format=yuv420p[vout]"
        args = ["-y", "-i", str(base_png), "-filter_complex", fc_plain, "-map", "[vout]", "-frames:v", str(frames),
                "-r", str(config.FPS), "-c:v", "libx264", "-preset", "fast", "-crf", "19",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(out_path)]
        run_ffmpeg(args, timeout=300)
    finally:
        try:
            base_png.unlink(missing_ok=True)
        except OSError:
            pass

    info = probe_media(out_path)
    return {
        "photo_id": photo.get("id"),
        "file": str(out_path.relative_to(project_dir)).replace("\\", "/"),
        "duration": round(float(info.get("duration") or dur), 3),
        "camera": camera,
        "effect": effect,
        "people": people,
        "color_grade": grade_id,
        "provider": "free",
        "punch": bool(punch and index == 0),
        "enhance": enhance,
    }


def build_prompt_for_photo(photo: dict[str, Any], analysis: dict[str, Any] | None = None) -> str:
    """유료 Image-to-Video 어댑터(Veo/Kling/Runway)에 넘길 프롬프트."""
    analysis = analysis or {}
    place = analysis.get("title") or "travel accommodation"
    tag = photo.get("tag", "")
    cam = CAMERA_PROMPT_EN.get(photo.get("camera", ""), "slow push in")
    bits = [f"Cinematic vertical travel shot of {place}"]
    if tag:
        bits.append(f"{tag} scene")
    if photo.get("caption_hint"):
        bits.append(f"scene detail: {photo['caption_hint']}")
    bits.append(f"camera move: {cam}, gentle natural motion, ocean breeze, soft sunlight, "
                "photorealistic, 9:16, no text, no watermark")
    if photo.get("effect") == "mist":
        bits.append("drifting warm steam and light mist")
    elif photo.get("effect") == "sparkle":
        bits.append("sparkling sunlight glints on the water")
    elif photo.get("effect") == "glow":
        bits.append("warm golden sunlight bloom and soft glow flare")
    if photo.get("people"):
        bits.append("a couple seen from behind enjoying the view")
    return ", ".join(bits)
