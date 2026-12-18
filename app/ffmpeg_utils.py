"""ffmpeg / ffprobe 자동 탐색과 실행·미디어 정보 조회 유틸."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


class FFmpegNotFoundError(RuntimeError):
    pass


class FFmpegRunError(RuntimeError):
    def __init__(self, message: str, stderr: str = ""):
        super().__init__(message)
        self.stderr = stderr


_ffmpeg_cache: tuple[str | None, str] | None = None
_ffprobe_cache: tuple[str | None, str] | None = None


def _exe(name: str) -> str:
    return f"{name}.exe" if os.name == "nt" else name


def _candidate_dirs() -> list[Path]:
    dirs: list[Path] = []
    # PyInstaller 등 번들 환경
    if hasattr(sys, "_MEIPASS"):
        dirs.append(Path(sys._MEIPASS))
    dirs += [
        Path(__file__).resolve().parent.parent / "bin",
        Path.cwd() / "bin",
        Path("C:/ffmpeg/bin"),
        Path("C:/Program Files/ffmpeg/bin"),
        Path("/usr/local/bin"),
        Path("/usr/bin"),
        Path("/opt/homebrew/bin"),
    ]
    local = Path(os.environ.get("LOCALAPPDATA", "")) if os.environ.get("LOCALAPPDATA") else None
    if local:
        dirs.append(local / "Microsoft" / "WinGet" / "Links")
    return dirs


def find_ffmpeg(refresh: bool = False) -> tuple[str | None, str]:
    """(경로, 출처) 반환. 출처: env | system | imageio-ffmpeg | bundled"""
    global _ffmpeg_cache
    if _ffmpeg_cache is not None and not refresh:
        return _ffmpeg_cache
    env = os.environ.get("TSS_FFMPEG") or os.environ.get("FFMPEG_BINARY")
    if env and Path(env).exists():
        _ffmpeg_cache = (str(Path(env)), "env")
        return _ffmpeg_cache
    w = shutil.which("ffmpeg")
    if w:
        _ffmpeg_cache = (w, "system")
        return _ffmpeg_cache
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            _ffmpeg_cache = (exe, "imageio-ffmpeg")
            return _ffmpeg_cache
    except Exception:  # noqa: BLE001
        pass
    for d in _candidate_dirs():
        for cand in (d / _exe("ffmpeg"), d / "ffmpeg"):
            try:
                if cand.exists():
                    _ffmpeg_cache = (str(cand), "bundled")
                    return _ffmpeg_cache
            except OSError:
                continue
    _ffmpeg_cache = (None, "")
    return _ffmpeg_cache


def find_ffprobe(refresh: bool = False) -> tuple[str | None, str]:
    global _ffprobe_cache
    if _ffprobe_cache is not None and not refresh:
        return _ffprobe_cache
    env = os.environ.get("TSS_FFPROBE")
    if env and Path(env).exists():
        _ffprobe_cache = (str(Path(env)), "env")
        return _ffprobe_cache
    w = shutil.which("ffprobe")
    if w:
        _ffprobe_cache = (w, "system")
        return _ffprobe_cache
    ff, _ = find_ffmpeg()
    if ff:
        p = Path(ff)
        for cand in (p.parent / _exe("ffprobe"), p.parent / "ffprobe"):
            if cand.exists():
                _ffprobe_cache = (str(cand), "alongside-ffmpeg")
                return _ffprobe_cache
    for d in _candidate_dirs():
        for cand in (d / _exe("ffprobe"), d / "ffprobe"):
            try:
                if cand.exists():
                    _ffprobe_cache = (str(cand), "bundled")
                    return _ffprobe_cache
            except OSError:
                continue
    _ffprobe_cache = (None, "")
    return _ffprobe_cache


def ffmpeg_exe() -> str:
    exe, _ = find_ffmpeg()
    if not exe:
        raise FFmpegNotFoundError(
            "ffmpeg를 찾을 수 없습니다. `pip install -r requirements.txt`(imageio-ffmpeg 포함)로 설치하거나 "
            "시스템 ffmpeg를 PATH에 추가해 주세요."
        )
    return exe


def run_ffmpeg(args: list[str], *, cwd: str | Path | None = None, timeout: int = 900) -> subprocess.CompletedProcess:
    exe = ffmpeg_exe()
    cmd = [exe, "-hide_banner", "-nostdin", *args]
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:  # noqa: PERF203
        raise FFmpegRunError(f"ffmpeg 작업이 {timeout}초 안에 끝나지 않았습니다.", str(exc)) from exc
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-12:])
        raise FFmpegRunError("ffmpeg 실행 실패:\n" + tail, proc.stderr or "")
    return proc


def _parse_rate(rate: str) -> float:
    try:
        if "/" in rate:
            a, b = rate.split("/", 1)
            return float(a) / float(b) if float(b) else 0.0
        return float(rate)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_media(path: str | Path) -> dict[str, Any]:
    """영상/오디오 미디어 정보. ffprobe가 없으면 ffmpeg -i 출력을 파싱한다."""
    path = str(path)
    exe, _ = find_ffprobe()
    if exe:
        try:
            proc = subprocess.run(
                [exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            )
            if proc.returncode == 0:
                data = json.loads(proc.stdout or "{}")
                fmt = data.get("format") or {}
                streams = data.get("streams") or []
                v = next((s for s in streams if s.get("codec_type") == "video"), None)
                a = next((s for s in streams if s.get("codec_type") == "audio"), None)
                info: dict[str, Any] = {
                    "duration": float(fmt.get("duration") or 0),
                    "size": int(fmt.get("size") or 0),
                    "bit_rate": int(fmt.get("bit_rate") or 0),
                    "format_name": fmt.get("format_name", ""),
                    "has_video": bool(v),
                    "has_audio": bool(a),
                }
                if v:
                    info.update({
                        "width": int(v.get("width") or 0),
                        "height": int(v.get("height") or 0),
                        "video_codec": v.get("codec_name", ""),
                        "fps": round(_parse_rate(str(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1")), 3),
                        "pix_fmt": v.get("pix_fmt", ""),
                        "nb_frames": int(v.get("nb_frames") or 0) if str(v.get("nb_frames", "")).isdigit() else None,
                    })
                if a:
                    info.update({
                        "audio_codec": a.get("codec_name", ""),
                        "audio_channels": int(a.get("channels") or 0),
                        "audio_sample_rate": int(a.get("sample_rate") or 0),
                    })
                return info
        except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
            pass
    # fallback: ffmpeg -i 파싱
    try:
        proc = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60)
    except Exception:  # noqa: BLE001
        return {"duration": 0.0, "has_video": False, "has_audio": False}
    err = proc.stderr or ""
    info = {"duration": 0.0, "size": 0, "has_video": False, "has_audio": False}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    if m:
        info.update({"has_video": True, "width": int(m.group(1)), "height": int(m.group(2))})
    if "Audio:" in err:
        info["has_audio"] = True
    try:
        info["size"] = Path(path).stat().st_size
    except OSError:
        pass
    return info
