"""한 줄 자막: 문장 → 14~16자 내외 줄바꿈 청크 → cue 타이밍 → SRT / ASS 파일."""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from . import config
from .overlays import subtitle_font_size


def visible_len(s: str) -> int:
    return len(re.sub(r"\s+", "", s or ""))


def _split_phrases(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+|(?<=[,·])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def split_into_chunks(text: str, max_chars: int = 15) -> list[str]:
    """문장 하나를 한 줄 자막용 청크들로 나눈다. 쉼표·문장부호 우선, 다음은 어절 경계."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    max_chars = max(6, int(max_chars or 15))
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    cur = ""
    for ph in _split_phrases(text):
        cand = ph if not cur else f"{cur} {ph}"
        if len(cand) <= max_chars:
            cur = cand
            continue
        if cur:
            chunks.append(cur)
            cur = ""
        if len(ph) <= max_chars:
            cur = ph
            continue
        for word in ph.split(" "):
            while len(word) > max_chars:
                if cur:
                    chunks.append(cur)
                    cur = ""
                chunks.append(word[:max_chars])
                word = word[max_chars:]
            if not word:
                continue
            cand2 = word if not cur else f"{cur} {word}"
            if len(cand2) <= max_chars:
                cur = cand2
            else:
                if cur:
                    chunks.append(cur)
                cur = word
    if cur:
        chunks.append(cur)
    # 너무 짧은 꼬리(2글자 이하)는 앞 청크에 합친다 (약간의 여유 허용)
    if len(chunks) >= 2 and visible_len(chunks[-1]) <= 2 and len(chunks[-2]) + 1 + len(chunks[-1]) <= max_chars + 4:
        tail = chunks.pop()
        chunks[-1] = chunks[-1] + " " + tail
    # 공백만 남은 청크 제거
    return [c.strip() for c in chunks if c.strip()]


def allocate_cues(line_times: list[dict[str, Any]], max_chars: int = 15) -> list[dict[str, Any]]:
    """TTS 줄별 [start,end] 안에서 청크 길이 비율로 cue 시간을 배분한다."""
    cues: list[dict[str, Any]] = []
    for li, lt in enumerate(line_times):
        text = lt.get("text") or ""
        start = float(lt.get("start") or 0.0)
        end = float(lt.get("end") or start)
        dur = max(end - start, 0.05)
        chunks = split_into_chunks(text, max_chars)
        if not chunks:
            continue
        weights = [max(visible_len(c), 1) for c in chunks]
        total = sum(weights)
        t = start
        for ci, (c, w) in enumerate(zip(chunks, weights)):
            cd = dur * w / total
            c_start = t
            c_end = end if ci == len(chunks) - 1 else t + cd
            cues.append({
                "index": len(cues) + 1,
                "start": round(c_start, 3),
                "end": round(c_end, 3),
                "text": c,
                "line": li,
                "type": lt.get("type", "body"),
            })
            t += cd
    # 아주 짧은 cue 는 최소 0.35초 확보(다음 cue 시작을 넘지 않게)
    for i, cue in enumerate(cues):
        if cue["end"] - cue["start"] < 0.35:
            cue["end"] = round(cue["start"] + 0.35, 3)
        if i + 1 < len(cues) and cue["end"] > cues[i + 1]["start"]:
            cue["end"] = cues[i + 1]["start"]
    return cues


def _srt_time(t: float) -> str:
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ass_time(t: float) -> str:
    cs = int(round(max(t, 0) * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def write_srt(cues: list[dict[str, Any]], path: Path) -> Path:
    out = []
    for i, c in enumerate(cues, 1):
        out.append(f"{i}\n{_srt_time(c['start'])} --> {_srt_time(c['end'])}\n{c['text']}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def _ass_escape(text: str) -> str:
    return text.replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", " ")


def write_ass(cues: list[dict[str, Any]], path: Path, max_chars: int = 15) -> Path:
    size = subtitle_font_size(max_chars) + 2
    # 인스타 릴스 / 틱톡 하단 캡션·계정 UI(하단 ~320px)에 가리지 않도록
    # 자막 MarginV 를 세이프존 위(하단 360~400px 위치)로 올린다.
    mv = int(config.SUBTITLE_MARGIN_V)
    header = f"""[Script Info]
Title: AI 여행 쇼츠 스튜디오 자막
ScriptType: v4.00+
PlayResX: {config.VIDEO_W}
PlayResY: {config.VIDEO_H}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Box,Noto Sans CJK KR,{size},&H66000000,&H66000000,&H66000000,&H66000000,-1,0,0,0,100,100,0,0,3,16,0,2,40,40,{mv},1
Style: Text,Noto Sans CJK KR,{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,40,40,{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for c in cues:
        txt = _ass_escape(c["text"])
        rows.append(f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(c['end'])},Box,,0,0,0,,{txt}")
        rows.append(f"Dialogue: 1,{_ass_time(c['start'])},{_ass_time(c['end'])},Text,,0,0,0,,{txt}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def cue_duration(cues: list[dict[str, Any]]) -> float:
    return max((c["end"] for c in cues), default=0.0)


def estimate_audio_duration(lines: list[dict[str, Any]], rate: float = 1.2) -> float:
    """대략적인 예상 길이(초). 한국어 Edge-TTS 실측 기준 — 공백 제외 글자당 약 0.14초 / 속도배율 + 줄당 0.28초."""
    chars = sum(visible_len(ln.get("text", "")) for ln in lines)
    return max(1.0, chars * 0.14 / max(rate, 0.5) + len(lines) * 0.28 + 0.4)
