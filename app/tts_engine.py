"""4단계 대본실 — 한국어 TTS(edge-tts 무료 기본) + 쉼 구간 제거 + 한 줄 자막 cue 생성.

줄(문장)마다 따로 합성해 실제 길이를 재고, 자막 cue 타이밍을 정확히 맞춘다.
- 속도(rate): 1.0x 기준 = "+0%", 1.2x = "+20%"
- 문장 사이 묵음/쉼 제거: silenceremove + 줄 사이 짧은 간격(0.12초)으로 대체
"""
from __future__ import annotations

import asyncio
import math
import re
import shutil
import wave
from pathlib import Path
from typing import Any

import edge_tts
import httpx

from . import audio_analysis, config, subtitles
from .ffmpeg_utils import FFmpegRunError, probe_media, run_ffmpeg

SAMPLE_RATE = 44100
LEAD_SILENCE = 0.22
TAIL_SILENCE = 0.55


def bgm_preset(kind: str) -> dict[str, Any] | None:
    for p in config.BGM_PRESETS:
        if p["id"] == kind:
            return p
    return None


def _bgm_wave_filter(seconds: float) -> str:
    """🌊 잔잔한 파도 앰비언트 — 핑크노이즈 + 저역 LFO 파도 리듬(5.5초 주기) + 넓은 에코."""
    lfo = "(0.44+0.36*(0.5+0.5*sin(2*PI*t/5.5)))"
    return (
        f"highpass=f=45,lowpass=f=850,volume='{lfo}':eval=frame,"
        "aecho=0.8:0.6:180|340:0.28|0.16,aformat=channel_layouts=stereo,"
        f"afade=t=in:st=0:d=1.5,afade=t=out:st={max(seconds - 2.0, 0):.2f}:d=2.0,"
        "loudnorm=I=-14:TP=-2.0:LRA=7,aresample=44100"
    )


def _bgm_lofi_filter(seconds: float) -> str:
    """🎹 몽환적 감성 패드 (Lo-fi) — 따뜻한 Am7 코드 사인파 패드 + 로우패스 + 에코."""
    return (
        "tremolo=f=0.15:d=0.38,lowpass=f=1700,"
        "aecho=0.8:0.72:380|520:0.28|0.2,aformat=channel_layouts=stereo,"
        f"afade=t=in:st=0:d=1.5,afade=t=out:st={max(seconds - 2.0, 0):.2f}:d=2.0,"
        "loudnorm=I=-14:TP=-2.0:LRA=7,aresample=44100"
    )


def _bgm_footer(seconds: float) -> str:
    return (f"afade=t=in:st=0:d=1.5,afade=t=out:st={max(seconds - 2.0, 0):.2f}:d=2.0,"
            "loudnorm=I=-14:TP=-2.0:LRA=7,aresample=44100")


def _beat_bgm_spec(kind: str, seconds: float) -> dict[str, Any]:
    """v1.6.0 비트 있는 내장 BGM 4종의 ffmpeg 합성 식 (BPM·무드 태그용 박자가 뚜렷)."""
    bpm = audio_analysis.preset_bpm(kind)
    B = 60.0 / bpm            # 1박 길이
    H = B / 2.0               # 반박
    if kind == "house124":
        kick = (f"0.55*exp(-15*mod(t,{B:.5f}))*sin(2*PI*(46+120*exp(-28*mod(t,{B:.5f})))*mod(t,{B:.5f}))")
        bass = (f"0.17*if(lt(mod(t,{B*4:.5f}),{B:.5f}),55,if(lt(mod(t,{B*4:.5f}),{B*2:.5f}),55,"
                f"if(lt(mod(t,{B*4:.5f}),{B*3:.5f}),65.41,73.42)))*sin(2*PI*55*t)*exp(-5*mod(t,{H:.5f}))")
        chord_l = (f"0.075*(sin(2*PI*220*t)+sin(2*PI*261.63*t)+sin(2*PI*329.63*t))*exp(-9*mod(t+{H:.5f},{B:.5f}))")
        chord_r = (f"0.075*(sin(2*PI*220*t+0.4)+sin(2*PI*261.63*t+0.5)+sin(2*PI*329.63*t+0.2))*exp(-9*mod(t+{H:.5f},{B:.5f}))")
        tone = f"{kick}+{bass}+{chord_l}|{kick}+{bass}+{chord_r}"
        noise_fc = (f"highpass=f=6500,volume='0.50*exp(-55*mod(t+{H:.5f},{B:.5f}))':eval=frame")
        post = f"lowpass=f=12000,aecho=0.8:0.4:90:0.12,{_bgm_footer(seconds)}"
    elif kind == "tropical112":
        kick = f"0.34*exp(-20*mod(t,{B:.5f}))*sin(2*PI*(50+40*exp(-25*mod(t,{B:.5f})))*mod(t,{B:.5f}))"
        chord_l = (f"0.14*(sin(2*PI*261.63*t)+0.8*sin(2*PI*329.63*t)+0.7*sin(2*PI*392.0*t))*exp(-6*mod(t,{B:.5f}))")
        chord_r = (f"0.14*(sin(2*PI*261.63*t+0.3)+0.8*sin(2*PI*329.63*t+0.4)+0.7*sin(2*PI*392.0*t+0.2))*exp(-6*mod(t,{B:.5f}))")
        arp_f = (f"if(lt(mod(floor(t/{H:.5f}),4),1),783.99,if(lt(mod(floor(t/{H:.5f}),4),2),659.25,"
                 f"if(lt(mod(floor(t/{H:.5f}),4),3),523.25,587.33)))")
        arp = f"0.10*sin(2*PI*{arp_f}*mod(t,{H:.5f}))*exp(-10*mod(t,{H:.5f}))"
        tone = f"{kick}+{chord_l}+{arp}|{kick}+{chord_r}+{arp}"
        noise_fc = (f"highpass=f=4500,volume='0.34*exp(-42*mod(t+{H:.5f},{B:.5f}))':eval=frame")
        post = f"lowpass=f=11000,aecho=0.8:0.45:110:0.14,{_bgm_footer(seconds)}"
    elif kind == "cinematic85":
        trem = "(0.78+0.22*sin(2*PI*t/6.5))"
        pad_l = ("0.13*sin(2*PI*73.42*t)+0.10*sin(2*PI*110*t)+0.08*sin(2*PI*146.83*t)+0.06*sin(2*PI*174.61*t)")
        pad_r = ("0.13*sin(2*PI*73.42*t+0.35)+0.10*sin(2*PI*110*t+0.5)+0.08*sin(2*PI*146.83*t+0.2)+0.06*sin(2*PI*174.61*t+0.6)")
        boom = f"0.46*exp(-8*mod(t,{B:.5f}))*sin(2*PI*(40+46*exp(-12*mod(t,{B:.5f})))*mod(t,{B:.5f}))"
        tick = f"0.20*exp(-30*mod(t,{B:.5f}))*sin(2*PI*120*mod(t,{B:.5f}))"
        tone = f"{pad_l}*{trem}+{boom}+{tick}|{pad_r}*{trem}+{boom}+{tick}"
        noise_fc = (f"highpass=f=2500,lowpass=f=9000,volume='0.05+0.12*exp(-50*mod(t+{H:.5f},{B:.5f}))':eval=frame")
        post = f"lowpass=f=9000,aecho=0.8:0.6:260|420:0.22|0.14,{_bgm_footer(seconds)}"
    else:  # acoustic96
        pluck = (f"0.11*(sin(2*PI*196.0*t)+0.8*sin(2*PI*246.94*t)+0.7*sin(2*PI*293.66*t)"
                 f"+0.5*sin(2*PI*392.0*t)+0.22*sin(2*PI*784.0*t))*exp(-7*mod(t,{H:.5f}))")
        pluck_r = (f"0.11*(sin(2*PI*196.0*t+0.25)+0.8*sin(2*PI*246.94*t+0.3)+0.7*sin(2*PI*293.66*t+0.2)"
                   f"+0.5*sin(2*PI*392.0*t+0.35)+0.22*sin(2*PI*784.0*t+0.1))*exp(-7*mod(t,{H:.5f}))")
        kick = f"0.28*exp(-22*mod(t,{B:.5f}))*sin(2*PI*55*mod(t,{B:.5f}))"
        tone = f"{pluck}+{kick}|{pluck_r}+{kick}"
        noise_fc = f"highpass=f=5000,volume='0.28*exp(-45*mod(t+{H:.5f},{H:.5f}))':eval=frame"
        post = f"lowpass=f=10000,aecho=0.8:0.5:120:0.15,{_bgm_footer(seconds)}"
    return {"tone": tone, "noise": noise_fc, "post": post, "bpm": bpm}


def _synth_beat_bgm(kind: str, seconds: float, tmp: Path) -> None:
    spec = _beat_bgm_spec(kind, seconds)
    tone_in = f"aevalsrc='{spec['tone']}':s={SAMPLE_RATE}:d={seconds:.1f}"
    noise_in = f"anoisesrc=color=pink:amplitude=0.8:sample_rate={SAMPLE_RATE}:duration={seconds:.1f}"
    fc = (f"[1:a]aformat=channel_layouts=stereo,{spec['noise']}[hat];"
          f"[0:a]aformat=channel_layouts=stereo[tone];"
          f"[tone][hat]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,{spec['post']}[aout]")
    args = ["-y", "-f", "lavfi", "-i", tone_in, "-f", "lavfi", "-i", noise_in,
            "-filter_complex", fc, "-map", "[aout]", "-ar", str(SAMPLE_RATE), "-ac", "2",
            "-t", f"{seconds:.1f}", "-c:a", "pcm_s16le", str(tmp)]
    run_ffmpeg(args, timeout=240)


def ensure_builtin_bgm(kind: str) -> Path:
    """무료 내장 BGM 6종(wave · lofi · house124 · tropical112 · cinematic85 · acoustic96)을 ffmpeg 필터로 생성해 캐시한다."""
    if kind not in config.BGM_BUILTIN_IDS:
        raise TTSError(f"내장 BGM 종류가 아닙니다: {kind}")
    out = config.BGM_DIR / f"{kind}.wav"
    try:
        if out.exists() and out.stat().st_size > 20000:
            return out
    except OSError:
        pass
    config.BGM_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.BGM_DIR / f"{kind}.tmp.wav"
    seconds = float(config.BGM_BUILTIN_SECONDS)
    if kind == "wave":
        args = [
            "-y", "-f", "lavfi", "-i",
            f"anoisesrc=color=pink:amplitude=0.9:sample_rate={SAMPLE_RATE}:duration={seconds:.1f}",
            "-af", _bgm_wave_filter(seconds), "-ar", str(SAMPLE_RATE), "-ac", "2",
            "-c:a", "pcm_s16le", str(tmp),
        ]
    elif kind == "lofi":
        # Am7 (A3 · C4 · E4 · G4 · C5) — 채널별로 살짝 다르게 흔드는 따뜻한 사인파 패드
        left = ("0.16*sin(2*PI*220*t)+0.12*sin(2*PI*261.63*t)+0.10*sin(2*PI*329.63*t)"
                "+0.08*sin(2*PI*392*t)+0.05*sin(2*PI*523.25*t)")
        right = ("0.16*sin(2*PI*220*t+0.35)+0.12*sin(2*PI*261.63*t+0.5)+0.10*sin(2*PI*329.63*t+0.2)"
                 "+0.08*sin(2*PI*392.0*t+0.6)+0.05*sin(2*PI*523.25*t+0.15)")
        args = [
            "-y", "-f", "lavfi", "-i",
            f"aevalsrc='{left}|{right}':s={SAMPLE_RATE}:d={seconds:.1f}",
            "-af", _bgm_lofi_filter(seconds), "-ar", str(SAMPLE_RATE), "-ac", "2",
            "-c:a", "pcm_s16le", str(tmp),
        ]
    else:
        try:
            _synth_beat_bgm(kind, seconds, tmp)
        except FFmpegRunError as exc:
            raise TTSError(f"내장 BGM 생성 실패({kind}): {exc}") from exc
        tmp.replace(out)
        return out
    try:
        run_ffmpeg(args, timeout=180)
    except FFmpegRunError as exc:
        raise TTSError(f"내장 BGM 생성 실패({kind}): {exc}") from exc
    tmp.replace(out)
    return out


def _synth_sfx(kind: str, tmp: Path) -> None:
    """v1.6.0 전환 효과음 4종 합성 — whoosh · pop · ding · click."""
    if kind == "whoosh":
        seconds = float(config.WHOOSH_DURATION)
        peak = round(seconds * 0.60, 3)
        tail = max(round(seconds - peak, 3), 0.02)
        af = (
            "highpass=f=220,lowpass=f=2600,"
            f"afade=t=in:st=0:d={peak:.3f}:curve=qsin,"
            f"afade=t=out:st={peak:.3f}:d={tail:.3f}:curve=qsin,"
            "aecho=0.7:0.5:42:0.22,"
            "aformat=channel_layouts=stereo,volume=20dB,alimiter=limit=0.89:level=false"
        )
        args = [
            "-y", "-f", "lavfi", "-i",
            f"anoisesrc=color=pink:amplitude=0.75:sample_rate={SAMPLE_RATE}:duration={seconds:.3f}",
            "-af", af, "-ar", str(SAMPLE_RATE), "-ac", "2", "-t", f"{seconds:.3f}",
            "-c:a", "pcm_s16le", str(tmp),
        ]
    elif kind == "pop":
        seconds = 0.11
        e = f"0.85*exp(-42*t)*sin(2*PI*(210+1400*t)*t)"
        args = [
            "-y", "-f", "lavfi", "-i", f"aevalsrc='{e}|{e}':s={SAMPLE_RATE}:d={seconds:.3f}",
            "-af", "aformat=channel_layouts=stereo,alimiter=limit=0.9:level=false,afade=t=out:st=0.08:d=0.03",
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", str(tmp),
        ]
    elif kind == "ding":
        seconds = 0.65
        e = ("0.55*exp(-5.5*t)*(sin(2*PI*1318.5*t)+0.4*sin(2*PI*2637*t)+0.18*sin(2*PI*3951*t))"
             "+0.35*exp(-5.5*(t+0.008))*(sin(2*PI*1318.5*(t+0.008))+0.4*sin(2*PI*2637*(t+0.008)))")
        args = [
            "-y", "-f", "lavfi", "-i", f"aevalsrc='{e}|{e}':s={SAMPLE_RATE}:d={seconds:.3f}",
            "-af", (f"aecho=0.7:0.5:55:0.2,aformat=channel_layouts=stereo,"
                    f"afade=t=out:st={seconds - 0.12:.3f}:d=0.12,alimiter=limit=0.9:level=false"),
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", str(tmp),
        ]
    else:  # click
        seconds = 0.04
        e = "0.8*exp(-160*t)*sin(2*PI*2300*t)+0.32*exp(-120*t)*sin(2*PI*4700*t)"
        args = [
            "-y", "-f", "lavfi", "-i", f"aevalsrc='{e}|{e}':s={SAMPLE_RATE}:d={seconds:.3f}",
            "-af", f"highpass=f=600,aformat=channel_layouts=stereo,afade=t=out:st={seconds - 0.01:.3f}:d=0.01,"
                   "alimiter=limit=0.9:level=false",
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", str(tmp),
        ]
    run_ffmpeg(args, timeout=120)


def ensure_sfx(kind: str) -> Path:
    """v1.6.0 전환 효과음(whoosh · pop · ding · click)을 합성·캐시한다. 결과: data/cache/sfx/<kind>.wav."""
    if kind not in config.SFX_IDS or kind == "none":
        raise TTSError(f"알 수 없는 전환 효과음입니다: {kind}")
    out = config.SFX_DIR / f"{kind}.wav"
    try:
        if out.exists() and out.stat().st_size > 1500:
            return out
    except OSError:
        pass
    config.SFX_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.SFX_DIR / f"{kind}.tmp.wav"
    try:
        _synth_sfx(kind, tmp)
    except FFmpegRunError as exc:
        raise TTSError(f"전환 효과음({kind}) 생성 실패: {exc}") from exc
    tmp.replace(out)
    return out


def ensure_whoosh_sfx() -> Path:
    """v1.3.0 호환 — 부드러운 우쉬(Soft Whoosh) 효과음."""
    return ensure_sfx("whoosh")


class TTSError(RuntimeError):
    pass


def _rate_to_percent(rate: float) -> int:
    rate = float(rate or 1.0)
    rate = min(max(rate, 0.5), 2.0)
    return int(round((rate - 1.0) * 100))


async def _synth_edge_line(text: str, voice: str, rate_pct: int, out_mp3: Path) -> None:
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(text, voice, rate=f"{rate_pct:+d}%")
            await comm.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 500:
                return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        await asyncio.sleep(0.6 * (attempt + 1))
    raise TTSError(f"Edge-TTS 합성 실패: {last_err}")


async def _synth_elevenlabs_line(text: str, api_key: str, out_mp3: Path) -> None:
    # 무료 슬롯은 각 사용자의 ElevenLabs 계정 기본 voice id 로 교체 가능
    voice_id = "21m00Tcm4TlvDq8ikWAM"
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(url, headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                                  json={"text": text, "model_id": "eleven_multilingual_v2"})
    except httpx.HTTPError as exc:
        raise TTSError(f"ElevenLabs 요청 실패: {exc}") from exc
    if r.status_code >= 400:
        raise TTSError(f"ElevenLabs 오류 (HTTP {r.status_code}): {r.text[:200]}")
    out_mp3.write_bytes(r.content)


def _decode_to_wav(src: Path, dst: Path) -> None:
    run_ffmpeg(["-y", "-i", str(src), "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(dst)], timeout=120)


def _trim_silence(src_wav: Path, dst_wav: Path) -> None:
    """앞뒤 묵음 제거 + 0.3초 넘는 긴 쉼 구간을 0.1초로 줄인다."""
    af = (
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB"
        ":stop_periods=-1:stop_duration=0.30:stop_threshold=-42dB:stop_silence=0.10,"
        "areverse,"
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB,"
        "areverse"
    )
    run_ffmpeg(["-y", "-i", str(src_wav), "-af", af, "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
                str(dst_wav)], timeout=120)


def _read_pcm(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != SAMPLE_RATE:
            raise TTSError("내부 오디오 형식이 예상과 다릅니다.")
        return wf.readframes(wf.getnframes())


def _write_wav(path: Path, pcm: bytes) -> float:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)
    return len(pcm) / 2 / SAMPLE_RATE


def _silence(seconds: float) -> bytes:
    return b"\x00\x00" * int(round(SAMPLE_RATE * max(seconds, 0.0)))


def _pcm_place(buf: bytearray, pcm: bytes, t: float) -> None:
    """절대 시각 t(초) 위치에 16-bit mono PCM 을 끼워 넣는다(컷별 동기화 배치)."""
    pos = int(round(max(t, 0.0) * SAMPLE_RATE)) * 2
    end = pos + len(pcm)
    if end > len(buf):
        buf.extend(b"\x00" * (end - len(buf)))
    buf[pos:end] = pcm


def _voice_lang(voice: str | None) -> str:
    for v in config.VOICES:
        if v["id"] == voice:
            return v.get("lang", "ko")
    return ""


def resolve_voice(tts: dict[str, Any], language: str) -> str:
    """프로젝트 언어(ko/en/ja)에 맞는 Edge-TTS 음성. 선택된 목소리가 다른 언어면 해당 언어 기본 음성으로 자동 전환."""
    meta = config.language_meta(language)
    voice = str((tts or {}).get("voice") or "").strip()
    if voice and _voice_lang(voice) in ("", meta["id"]):
        return voice
    return str(meta["default_voice"])


def effective_max_chars(max_chars: int, language: str | None) -> int:
    scale = float(config.language_meta(language).get("max_chars_scale") or 1.0)
    return int(min(max(round(int(max_chars or 15) * scale), 6), 40))


def rewrite_subtitles(project: dict[str, Any], project_dir: Path) -> str | None:
    """기존 cue·타이밍은 그대로 두고 자막 스타일·카라오케·언어만 바꿔 ASS를 다시 쓴다(TTS 재합성 없음)."""
    tts = project.get("tts") or {}
    cues = tts.get("cues") or []
    if not cues:
        return None
    language = str((project.get("script") or {}).get("language") or config.DEFAULT_LANGUAGE)
    style = tts.get("subtitle_style") if tts.get("subtitle_style") in subtitles.SUBTITLE_STYLE_IDS else subtitles.DEFAULT_SUBTITLE_STYLE
    karaoke = bool(tts.get("karaoke", True))
    eff_max = int(tts.get("max_chars_effective") or effective_max_chars(int(tts.get("max_chars") or 15), language))
    ass_rel = tts.get("ass_file") or "subs/subtitles.ass"
    subtitles.write_ass(cues, project_dir / ass_rel, eff_max, style=style, karaoke=karaoke, language=language)
    return ass_rel


async def generate_voice_and_subtitles(project: dict[str, Any], project_dir: Path, settings: dict[str, Any]) -> dict[str, Any]:
    """현재 대본(lines)으로 TTS 음성 + 자막(SRT/ASS/cues)을 만든다."""
    script = project.get("script") or {}
    raw_lines = script.get("lines") or []
    lines = [{"type": ln.get("type", "body"), "text": re.sub(r"\s+", " ", str(ln.get("text") or "")).strip(),
              "photo_id": ln.get("photo_id")}
             for ln in raw_lines]
    lines = [ln for ln in lines if ln["text"]]
    if not lines:
        raise TTSError("먼저 대본을 생성하거나 문장을 입력해 주세요.")
    if len(lines) > 40:
        raise TTSError("대본 문장은 40줄 이하로 나눠 주세요.")

    tts = project.get("tts") or {}
    provider = tts.get("provider") or "edge"
    language = str(script.get("language") or config.DEFAULT_LANGUAGE)
    if language not in config.LANGUAGE_IDS:
        language = config.DEFAULT_LANGUAGE
    voice = resolve_voice(tts, language)
    rate = float(tts.get("rate") or 1.2)
    remove_silence = bool(tts.get("remove_silence", True))
    max_chars = int(tts.get("max_chars") or 15)
    max_chars_eff = effective_max_chars(max_chars, language)
    subtitle_style = tts.get("subtitle_style") if tts.get("subtitle_style") in subtitles.SUBTITLE_STYLE_IDS else subtitles.DEFAULT_SUBTITLE_STYLE
    karaoke = bool(tts.get("karaoke", True))
    rate_pct = _rate_to_percent(rate)

    audio_dir = project_dir / "audio"
    lines_dir = audio_dir / "lines"
    if lines_dir.exists():
        shutil.rmtree(lines_dir, ignore_errors=True)
    lines_dir.mkdir(parents=True, exist_ok=True)

    eleven_key = config.get_api_key("elevenlabs", settings) if provider == "elevenlabs" else ""
    if provider == "elevenlabs" and not eleven_key:
        raise TTSError("ElevenLabs API 키가 없습니다. 설정 화면에서 입력하거나 Edge-TTS(무료)를 사용해 주세요.")
    if provider == "typecast":
        raise TTSError("Typecast 어댑터는 설정 슬롯만 준비되어 있습니다. 지금은 Edge-TTS(무료)를 사용해 주세요.")

    line_pcms: list[bytes] = []
    for i, ln in enumerate(lines, 1):
        mp3 = lines_dir / f"line_{i:02d}.mp3"
        # v1.5.0: **강조** 마크업은 자막 하이라이트용이므로 TTS 에는 벗긴 평문을 읽힌다
        speak_text = subtitles.strip_emphasis(ln["text"])
        if provider == "elevenlabs":
            await _synth_elevenlabs_line(speak_text, eleven_key, mp3)
        else:
            await _synth_edge_line(speak_text, voice, rate_pct, mp3)
        raw_wav = lines_dir / f"line_{i:02d}_raw.wav"
        _decode_to_wav(mp3, raw_wav)
        use_wav = raw_wav
        if remove_silence:
            clean_wav = lines_dir / f"line_{i:02d}_clean.wav"
            try:
                _trim_silence(raw_wav, clean_wav)
                if clean_wav.exists() and clean_wav.stat().st_size > 2000:
                    use_wav = clean_wav
            except Exception:  # noqa: BLE001
                use_wav = raw_wav
        pcm = _read_pcm(use_wav)
        if not pcm:
            raise TTSError(f"{i}번째 문장의 음성이 비어 있습니다.")
        line_pcms.append(pcm)

    gap = 0.12 if remove_silence else 0.30
    photos = [p for p in (project.get("photos") or []) if p.get("selected") and not p.get("excluded")]
    photos = sorted(photos, key=lambda p: (p.get("order") or 0, p.get("name") or ""))
    n = len(photos)
    x = config.CROSSFADE
    lead = config.AUDIO_LEAD
    fps = config.FPS
    audio_durs = [len(pcm) / 2 / SAMPLE_RATE for pcm in line_pcms]
    line_times: list[dict[str, Any] | None] = [None] * len(lines)
    cut_timeline: list[dict[str, Any]] = []
    beat_snap: dict[str, Any] = {"enabled": False, "applied": False, "bpm": 0.0,
                                 "beats": int(config.SNAP_BEAT_DEFAULT), "grid": 0.0, "boundaries": []}

    if n > 0:
        # v1.2.0 화면-자막 1:1 동기화 타임라인:
        #   컷 길이 = max(1.8초, 그 컷 음성 길이 + 크로스페이드 + 0.15초) →
        #   화면이 바뀌는 순간 그 화면의 자막·음성이 정확히 재생된다.
        ids = [p["id"] for p in photos]
        groups: list[list[int]] = [[] for _ in range(n)]
        has_link = any(ln.get("photo_id") in ids for ln in lines)
        if has_link:
            leftovers: list[int] = []
            for li, ln in enumerate(lines):
                p_id = ln.get("photo_id")
                if p_id in ids:
                    groups[ids.index(p_id)].append(li)
                else:
                    leftovers.append(li)
            for li in leftovers:
                empties = [gi for gi in range(n) if not groups[gi]]
                groups[empties[0] if empties else n - 1].append(li)
            for g in groups:
                g.sort()
        else:
            for li in range(len(lines)):
                groups[min(li, n - 1)].append(li)

        def _quantize(d: float) -> float:
            # 프레임(1/30초) 격자에 올려 렌더링 클립 길이와 타임라인이 정확히 일치하게 한다
            return math.ceil(round(d * fps, 6)) / fps

        # v1.5.0: 트래블노트 숏컷 템포 등 프리셋별 동기화 최소 길이·꼬리 여유
        pacing = (project.get("video") or {}).get("pacing") or config.DEFAULT_PACING
        min_cut = float(config.PACING_SYNC_MIN.get(pacing, config.SYNC_CUT_MIN))
        tail = float(config.PACING_SYNC_TAIL.get(pacing, config.SYNC_CUT_TAIL))

        durs: list[float] = []
        for gi in range(n):
            idxs = groups[gi]
            if idxs:
                a_total = sum(audio_durs[li] for li in idxs) + gap * (len(idxs) - 1)
                d = _quantize(max(min_cut, lead + a_total + x + tail))
            else:
                d = _quantize(min_cut)
            durs.append(round(d, 4))

        # v1.6.0 비트 스냅 — BGM BPM의 2박/4박(1마디) 경계에 컷 전환 시작(starts[i])을 맞춘다
        video_opts = project.get("video") or {}
        snap_on = bool(video_opts.get("snap_to_beat", False))
        try:
            snap_beats = int(video_opts.get("snap_beats") or config.SNAP_BEAT_DEFAULT)
        except (TypeError, ValueError):
            snap_beats = int(config.SNAP_BEAT_DEFAULT)
        if snap_beats not in (2, 4):
            snap_beats = 4
        snap_bpm = audio_analysis.bgm_effective_bpm(tts.get("bgm") if isinstance(tts.get("bgm"), dict) else {})
        snap_grid = (snap_beats * 60.0 / snap_bpm) if (snap_on and snap_bpm > 0) else 0.0
        beat_snap = {"enabled": bool(snap_on), "applied": bool(snap_grid > 0), "bpm": round(float(snap_bpm), 2),
                     "beats": snap_beats, "grid": round(snap_grid, 4), "boundaries": [0.0]}
        if snap_grid > 0 and n > 0:
            snapped_starts = [0.0]
            snapped_durs: list[float] = []
            for gi in range(n - 1):
                raw_next = snapped_starts[gi] + durs[gi] - x
                k = max(1, math.ceil((raw_next - 1e-6) / snap_grid))
                next_start = k * snap_grid
                d = next_start - snapped_starts[gi] + x
                if d > config.CUT_RENDER_MAX:
                    d = durs[gi]
                    next_start = snapped_starts[gi] + d - x
                snapped_durs.append(round(d, 4))
                snapped_starts.append(round(next_start, 4))
            snapped_durs.append(durs[-1])
            durs = snapped_durs
            starts = snapped_starts
            beat_snap["boundaries"] = [round(s, 3) for s in starts]
        else:
            starts = []
            t = 0.0
            for gi in range(n):
                starts.append(t)
                t = t + durs[gi] - x
        total_dur = sum(durs) - max(n - 1, 0) * x
        out_pcm = bytearray(int(round(total_dur * SAMPLE_RATE)) * 2)
        for gi in range(n):
            cursor = starts[gi] + lead
            for li in groups[gi]:
                pcm = line_pcms[li]
                a = audio_durs[li]
                st = round(cursor, 3)
                en = round(cursor + a, 3)
                line_times[li] = {"index": li, "type": lines[li]["type"], "text": lines[li]["text"],
                                  "start": st, "end": en, "photo_id": ids[gi], "cut": gi}
                _pcm_place(out_pcm, pcm, st)
                cursor += a + gap
            cut_timeline.append({
                "index": gi,
                "photo_id": ids[gi],
                "start": round(starts[gi], 4),
                "end": round(starts[gi] + durs[gi], 4),
                "duration": round(durs[gi], 4),
                "lines": groups[gi],
                "audio_start": round(starts[gi] + lead, 3) if groups[gi] else None,
                "scene_type": photos[gi].get("scene_type") or "",
                "caption_hint": photos[gi].get("caption_hint") or "",
                "beat_snapped": bool(snap_grid > 0),
            })
    else:
        # 선택된 컷이 없는 예외 상황 — 기존 단순 이어붙이기
        out_pcm = bytearray(_silence(LEAD_SILENCE))
        cursor = LEAD_SILENCE
        for i, (ln, pcm) in enumerate(zip(lines, line_pcms)):
            dur = audio_durs[i]
            line_times[i] = {"index": i, "type": ln["type"], "text": ln["text"],
                             "start": round(cursor, 3), "end": round(cursor + dur, 3), "photo_id": None, "cut": 0}
            out_pcm.extend(pcm)
            cursor += dur
            if i < len(line_pcms) - 1:
                out_pcm.extend(_silence(gap))
                cursor += gap
        out_pcm.extend(_silence(TAIL_SILENCE))
        total_dur = cursor + TAIL_SILENCE

    line_times_final = [lt for lt in line_times if lt is not None]
    voice_wav = audio_dir / "voice.wav"
    _write_wav(voice_wav, bytes(out_pcm))
    # 브라우저/공유 호환용 mp3 미리듣기본도 저장
    voice_mp3 = audio_dir / "voice_preview.mp3"
    try:
        run_ffmpeg(["-y", "-i", str(voice_wav), "-c:a", "libmp3lame", "-b:a", "160k", str(voice_mp3)], timeout=120)
    except Exception:  # noqa: BLE001
        pass

    cues = subtitles.allocate_cues(line_times_final, max_chars_eff, language=language)
    # 자막이 컷 경계를 넘어 다음 화면에 뜨지 않도록 해당 줄 끝(컷 안)으로 제한
    end_by_line = {lt["index"]: lt["end"] for lt in line_times_final}
    for c in cues:
        lim = end_by_line.get(c.get("line"))
        if lim is not None and c["end"] > lim + 0.02:
            c["end"] = round(max(c["start"] + 0.05, lim + 0.02), 3)
    srt_path = subtitles.write_srt(cues, project_dir / "subs" / "subtitles.srt")
    ass_path = subtitles.write_ass(cues, project_dir / "subs" / "subtitles.ass", max_chars_eff,
                                   style=subtitle_style, karaoke=karaoke, language=language)

    result = {
        "provider": provider,
        "language": language,
        "voice": voice,
        "rate": rate,
        "remove_silence": remove_silence,
        "max_chars": max_chars,
        "max_chars_effective": max_chars_eff,
        "subtitle_style": subtitle_style,
        "karaoke": karaoke,
        "audio_file": "audio/voice.wav",
        "audio_preview": "audio/voice_preview.mp3",
        "duration": round(total_dur, 3),
        "line_times": line_times_final,
        "cut_timeline": cut_timeline,
        "sync": bool(cut_timeline),
        "cues": cues,
        "beat_snap": beat_snap,
        "srt_file": str(srt_path.relative_to(project_dir)).replace("\\", "/"),
        "ass_file": str(ass_path.relative_to(project_dir)).replace("\\", "/"),
    }
    project["tts"] = {**tts, **result}
    return result


def probe_audio_duration(path: Path) -> float:
    try:
        return float(probe_media(path).get("duration") or 0.0)
    except Exception:  # noqa: BLE001
        return 0.0


def bgm_mean_volume(path: Path) -> float | None:
    """디버깅용 — ffmpeg volumedetect 평균 음량(dB)."""
    try:
        proc = run_ffmpeg(["-i", str(path), "-af", "volumedetect", "-f", "null", "-"], timeout=120)
        m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", proc.stderr or "")
        return float(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None
