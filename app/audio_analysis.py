"""v1.6.0 오디오 분석 — 사용자 업로드 BGM 의 BPM 자동 추정(ffmpeg PCM + 순수 Python 표준 라이브러리).

numpy 없이:
1. ffmpeg 로 오디오를 모노 PCM(s16le, 22.05kHz)으로 추출
2. 20ms 프레임 에너지 엔벨로프 → 양의 차분(에너지 온셋) → 평균 제거 후 반파 정류
3. BPM 후보(60~180)별 자기상관(autocorrelation)을 계산하고 120 BPM 중심의 옥타브 사전분포로 반배속/2배속 모호성 완화
"""
from __future__ import annotations

import array
import math
import subprocess
from pathlib import Path
from typing import Any

from . import config
from .ffmpeg_utils import ffmpeg_exe

ANALYSIS_SR = 22050
FRAME_SEC = 0.02          # 20ms 분석 프레임
HOP_SEC = 0.01            # 10ms 홉(온셋 해상도)
MAX_ANALYZE_SEC = 75.0    # 긴 곡은 앞 75초만 분석


def extract_mono_pcm(path: str | Path, sr: int = ANALYSIS_SR, max_sec: float = MAX_ANALYZE_SEC) -> bytes:
    """ffmpeg 로 첫 max_sec 구간을 모노 16-bit PCM 으로 디코딩한다."""
    cmd = [
        ffmpeg_exe(), "-v", "error", "-nostdin", "-i", str(path),
        "-t", f"{float(max_sec):.1f}", "-ac", "1", "-ar", str(int(sr)),
        "-f", "s16le", "-acodec", "pcm_s16le", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg PCM 추출 실패: {(proc.stderr or b'')[:200]!r}")
    return proc.stdout or b""


def _energy_envelope(pcm: bytes, sr: int = ANALYSIS_SR) -> list[float]:
    """프레임별 RMS 에너지(log 스케일) 엔벨로프."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if not samples:
        return []
    frame = max(int(sr * FRAME_SEC), 16)
    hop = max(int(sr * HOP_SEC), 8)
    n = len(samples)
    env: list[float] = []
    pos = 0
    while pos + frame <= n:
        seg = samples[pos:pos + frame]
        # abs 제곱합 (int 순회로 충분히 빠름)
        s = 0
        for v in seg:
            s += v * v
        rms = math.sqrt(s / frame) / 32768.0
        env.append(math.log1p(rms * 10.0))
        pos += hop
    return env


def onset_strength(env: list[float], smooth: int = 30) -> list[float]:
    """에너지 엔벨로프 → 온셋 강도(양의 차분 - 지역 평균, 반파 정류)."""
    n = len(env)
    if n < 4:
        return []
    diff = [0.0] * n
    for i in range(1, n):
        d = env[i] - env[i - 1]
        diff[i] = d if d > 0 else 0.0
    # 지역 평균(약 0.3초) 빼기 — 지속음이 아닌 '새로 치는 소리'만 강조
    out = [0.0] * n
    half = max(smooth // 2, 1)
    prefix = [0.0]
    for v in diff:
        prefix.append(prefix[-1] + v)
    for i in range(n):
        a = max(i - half, 0)
        b = min(i + half + 1, n)
        mean = (prefix[b] - prefix[a]) / max(b - a, 1)
        v = diff[i] - mean
        out[i] = v if v > 0 else 0.0
    return out


def estimate_bpm_from_onsets(onsets: list[float], hop_sec: float = HOP_SEC,
                             min_bpm: float = 60.0, max_bpm: float = 180.0) -> dict[str, Any]:
    """온셋 강도 배열의 자기상관으로 BPM 을 추정한다(표준 라이브러리만 사용)."""
    n = len(onsets)
    if n < 40:
        return {"bpm": 0.0, "confidence": 0.0, "method": "autocorr"}
    mean = sum(onsets) / n
    centered = [v - mean for v in onsets]
    energy = sum(v * v for v in centered)
    if energy <= 1e-9:
        return {"bpm": 0.0, "confidence": 0.0, "method": "autocorr"}

    def autocorr(lag: int) -> float:
        if lag <= 0 or lag >= n:
            return 0.0
        s = 0.0
        limit = n - lag
        for i in range(limit):
            s += centered[i] * centered[i + lag]
        return s / limit

    # 후보 BPM 60~180 (0.25 간격) — 자기상관 + 120 BPM 중심 로그정규 사전분포
    best_bpm, best_score, best_raw = 0.0, -1e9, 0.0
    bpm = min_bpm
    results: list[tuple[float, float, float]] = []
    while bpm <= max_bpm + 1e-6:
        lag_f = 60.0 / bpm / hop_sec
        lag0 = int(math.floor(lag_f))
        frac = lag_f - lag0
        raw = autocorr(lag0) * (1.0 - frac) + autocorr(lag0 + 1) * frac
        # 정규화(에너지 대비 상관계수 근사)
        norm = raw / (energy / n)
        prior = math.exp(-0.5 * (math.log2(bpm / 120.0) / 0.85) ** 2)
        score = norm * prior
        results.append((bpm, score, norm))
        if score > best_score:
            best_bpm, best_score, best_raw = bpm, score, norm
        bpm += 0.25
    # 피크 주변 미세 보정(포물선)
    if 0.0 < best_bpm:
        try:
            idx = next(i for i, r in enumerate(results) if abs(r[0] - best_bpm) < 1e-6)
            if 0 < idx < len(results) - 1:
                y0, y1, y2 = results[idx - 1][1], results[idx][1], results[idx + 1][1]
                denom = (y0 - 2 * y1 + y2)
                if abs(denom) > 1e-12:
                    shift = 0.5 * (y0 - y2) / denom
                    shift = max(min(shift, 0.5), -0.5)
                    best_bpm = round(best_bpm + shift * 0.25, 1)
        except StopIteration:
            pass
    confidence = round(min(max(best_raw, 0.0), 1.0), 3)
    return {"bpm": round(float(best_bpm), 1), "confidence": confidence, "method": "autocorr"}


def estimate_bpm(path: str | Path) -> dict[str, Any]:
    """오디오 파일의 BPM 추정 결과 {"bpm": 124.0, "confidence": 0.42, "method": "autocorr"}."""
    try:
        pcm = extract_mono_pcm(path)
        env = _energy_envelope(pcm)
        onsets = onset_strength(env)
        res = estimate_bpm_from_onsets(onsets)
        if res["bpm"]:
            heat = 60.0 / res["bpm"] / HOP_SEC  # 한 박자 프레임 수(디버그용)
            res["beat_frames"] = round(heat, 2)
        return res
    except Exception as exc:  # noqa: BLE001
        return {"bpm": 0.0, "confidence": 0.0, "method": "autocorr", "error": str(exc)[:200]}


def preset_bpm(kind: str | None) -> float:
    """내장 BGM 프리셋의 선언 BPM (없으면 0)."""
    for p in config.BGM_PRESETS:
        if p.get("id") == kind:
            try:
                return float(p.get("bpm") or 0.0)
            except (TypeError, ValueError):
                return 0.0
    return 0.0


def bgm_effective_bpm(bgm: dict[str, Any] | None) -> float:
    """프로젝트 BGM 설정 → 비트 스냅에 쓸 실제 BPM. 수동 보정 > 자동 추정 > 내장 프리셋 순."""
    bgm = bgm if isinstance(bgm, dict) else {}
    kind = str(bgm.get("kind") or "none")
    try:
        manual = float(bgm.get("bpm") or 0.0)
    except (TypeError, ValueError):
        manual = 0.0
    if manual > 0:
        return manual
    if kind in config.BGM_BUILTIN_IDS:
        return preset_bpm(kind)
    return 0.0
