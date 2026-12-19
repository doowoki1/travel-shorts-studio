"""한 줄 자막: 문장 → 14~16자 내외 줄바꿈 청크 → cue 타이밍 → SRT / ASS 파일.

v1.5.0 @travel___note 스타일 자막 강조:
- **강조** 마크업과 핵심 숫자/키워드(만원, 실화, 무료, 프라이빗, 온수풀, 오션뷰 등)를
  ASS 노란색(&H00E6FF& · #FFE600) 하이라이트로 번인한다.
- TTS·SRT·화면 미리보기에는 마크업을 벗긴 평문을 쓴다.

v1.6.0:
- 단어별 카라오케 자막(`\\k` 태그) — 현재 읽히는 단어부터 노랑/코랄로 색반전(토글 가능)
- 자막 스타일 프리셋 4종: 트래블노트 노랑강조(기본) · 네온 글로우 · 글래스 박스 · 미니멀 클린
- 다국어(ko/en/ja) 청크 분할 — 일본어는 공백이 없어 글자 단위로 분할
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import config
from .overlays import subtitle_font_size
from .script_engine import HIGHLIGHT_KEYWORDS, HIGHLIGHT_NUM_RE, strip_emphasis

ASS_HIGHLIGHT_COLOR = "{\\c&H00E6FF&}"     # 노란색 #FFE600 (ASS BGR)
ASS_CORAL_COLOR = "{\\c&H4A6BFF&}"         # 코랄 #FF6B4A (ASS BGR)
ASS_WHITE_COLOR = "{\\c&HFFFFFF&}"
_KW_RE = re.compile("|".join(sorted((re.escape(k) for k in HIGHLIGHT_KEYWORDS), key=len, reverse=True)))

# v1.6.0 자막 스타일 프리셋 4종 (UI·/api/settings 노출 메타 + ASS 스타일 정의)
SUBTITLE_STYLES: list[dict[str, str]] = [
    {"id": "travelnote", "icon": "💛", "label": "트래블노트 노랑강조",
     "desc": "반투명 박스 + 노란 키워드 강조 (기본 · @travel___note 스타일)"},
    {"id": "neon", "icon": "💜", "label": "네온 글로우",
     "desc": "박스 없이 시안 외곽선 + 핑크 네온 글로우"},
    {"id": "glass", "icon": "🧊", "label": "글래스 박스",
     "desc": "반투명 화이트 글래스 카드 + 진한 네이비 글씨"},
    {"id": "minimal", "icon": "⚪", "label": "미니멀 클린",
     "desc": "박스 없이 깔끔한 흰 글씨 + 얇은 외곽선 · 코랄 강조"},
]
SUBTITLE_STYLE_IDS: list[str] = [s["id"] for s in SUBTITLE_STYLES]
DEFAULT_SUBTITLE_STYLE = "travelnote"


def subtitle_style_meta(style_id: str | None) -> dict[str, str]:
    for s in SUBTITLE_STYLES:
        if s["id"] == style_id:
            return s
    return SUBTITLE_STYLES[0]


def _plen(s: str) -> int:
    """**강조** 마크업을 뺀 표시 글자 수(공백 포함)."""
    return len(strip_emphasis(s or ""))


def visible_len(s: str) -> int:
    return len(re.sub(r"\s+", "", strip_emphasis(s or "")))


def _split_marked(text: str) -> list[tuple[str, bool]]:
    """**...** 를 (문구, 강제강조) 구간으로 나눈다."""
    out: list[tuple[str, bool]] = []
    for part in re.split(r"(\*\*.+?\*\*)", str(text or "")):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            out.append((part[2:-2], True))
        else:
            out.append((part, False))
    return out


def _auto_spans(seg: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for m in HIGHLIGHT_NUM_RE.finditer(seg):
        spans.append((m.start(), m.end()))
    for m in _KW_RE.finditer(seg):
        spans.append((m.start(), m.end()))
    return spans


def ass_highlight(text: str, hi_color: str = ASS_HIGHLIGHT_COLOR,
                  base_color: str = ASS_WHITE_COLOR) -> str:
    """자막용 ASS 본문 — **강조** 구간과 숫자·키워드를 강조색으로 바꿔 ASS 태그를 입힌다."""
    segs = _split_marked(text)
    if not segs:
        return ""
    chars: list[str] = []
    flags: list[bool] = []
    for seg, forced in segs:
        base = len(chars)
        chars.extend(list(seg))
        flags.extend([forced] * len(seg))
        if not forced:
            for a, b in _auto_spans(seg):
                for k in range(base + a, min(base + b, len(flags))):
                    flags[k] = True
    runs: list[tuple[bool, str]] = []
    cur_hi = flags[0]
    buf = [chars[0]]
    for ch, fl in zip(chars[1:], flags[1:]):
        if fl == cur_hi:
            buf.append(ch)
        else:
            runs.append((cur_hi, "".join(buf)))
            cur_hi, buf = fl, [ch]
    runs.append((cur_hi, "".join(buf)))
    out: list[str] = []
    for hi, txt in runs:
        esc = _ass_escape(txt)
        out.append(f"{hi_color}{esc}{base_color}" if hi else esc)
    return "".join(out)


def _split_phrases(text: str) -> list[str]:
    # 문장부호 뒤 공백, 또는 CJK 구두점(。！？、)은 공백 없이도 분할. "₩350,000" 같은 천단위 콤마는 분할하지 않는다.
    parts = re.split(r"(?<=[.!?…])\s+|(?<=[。！？])\s*|(?<=[、])\s*|(?<=[,·])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _is_cjk_no_space(text: str) -> bool:
    """일본어처럼 공백 없이 쓰는 문자 비중이 높은지."""
    s = strip_emphasis(text or "")
    if " " in s.strip():
        return False
    kana_kanji = len(re.findall(r"[ぁ-んァ-ヶー一-龥]", s))
    return kana_kanji >= max(1, int(len(s) * 0.5))


def split_into_chunks(text: str, max_chars: int = 15, language: str | None = None) -> list[str]:
    """문장 하나를 한 줄 자막용 청크들로 나눈다. 쉼표·문장부호 우선, 다음은 어절 경계.

    **강조** 마크업은 길이 계산에서 빼고 청크 안에 그대로 보존한다.
    일본어(공백 없음)는 글자 수 기준으로 균등 분할한다.
    """
    text = re.sub(r"\s+", " ", (text or "").strip())
    max_chars = max(6, int(max_chars or 15))
    if not text:
        return []
    if _plen(text) <= max_chars:
        return [text]
    if language == "ja" or _is_cjk_no_space(text):
        # 일본어(공백 없음) — 구두점(。！？、) 단위로 먼저 나누고, 길면 글자 수 기준으로 균등 분할
        plain = strip_emphasis(text)
        chunks: list[str] = []
        for ph in _split_phrases(plain):
            if len(ph) <= max_chars:
                if chunks and len(chunks[-1]) + len(ph) <= max_chars:
                    chunks[-1] = chunks[-1] + ph
                else:
                    chunks.append(ph)
                continue
            n_chunks = max(1, -(-len(ph) // max_chars))
            size = -(-len(ph) // n_chunks)
            for i in range(0, len(ph), size):
                seg = ph[i:i + size].strip()
                if seg:
                    chunks.append(seg)
        return chunks
    chunks: list[str] = []
    cur = ""
    for ph in _split_phrases(text):
        cand = ph if not cur else f"{cur} {ph}"
        if _plen(cand) <= max_chars:
            cur = cand
            continue
        if cur:
            chunks.append(cur)
            cur = ""
        if _plen(ph) <= max_chars:
            cur = ph
            continue
        for word in ph.split(" "):
            while _plen(word) > max_chars:
                if cur:
                    chunks.append(cur)
                    cur = ""
                plain_w = strip_emphasis(word)
                chunks.append(plain_w[:max_chars])
                word = plain_w[max_chars:]
            if not word:
                continue
            cand2 = word if not cur else f"{cur} {word}"
            if _plen(cand2) <= max_chars:
                cur = cand2
            else:
                if cur:
                    chunks.append(cur)
                cur = word
    if cur:
        chunks.append(cur)
    # 너무 짧은 꼬리(2글자 이하)는 앞 청크에 합친다 (약간의 여유 허용)
    if len(chunks) >= 2 and visible_len(chunks[-1]) <= 2 and _plen(chunks[-2]) + 1 + _plen(chunks[-1]) <= max_chars + 4:
        tail = chunks.pop()
        chunks[-1] = chunks[-1] + " " + tail
    return [c.strip() for c in chunks if c.strip()]


def _karaoke_tokens(text: str, language: str | None = None) -> list[str]:
    """카라오케 단어 토큰 — ko/en 은 어절 단위, ja 는 글자 단위."""
    plain = re.sub(r"\s+", " ", strip_emphasis(text or "")).strip()
    if not plain:
        return []
    if language == "ja" or _is_cjk_no_space(plain):
        return [ch for ch in plain if ch != " "]
    return plain.split(" ")


def _words_for_cue(cue: dict[str, Any], language: str | None = None) -> list[dict[str, Any]]:
    """cue 안에서 단어별 타이밍을 글자 수 비율로 배분한다."""
    tokens = _karaoke_tokens(cue.get("ass_text") or cue.get("text") or "", language)
    if not tokens:
        return []
    start = float(cue.get("start") or 0.0)
    end = float(cue.get("end") or start)
    dur = max(end - start, 0.05)
    weights = [max(visible_len(t), 1) for t in tokens]
    total = sum(weights)
    t = start
    words: list[dict[str, Any]] = []
    for i, (tok, w) in enumerate(zip(tokens, weights)):
        wd = dur * w / total
        w_end = end if i == len(tokens) - 1 else t + wd
        words.append({"text": tok, "start": round(t, 3), "end": round(w_end, 3)})
        t += wd
    return words


def _karaoke_text(cue: dict[str, Any], language: str | None = None) -> str:
    """ASS \\k 태그로 단어별 색반전 카라오케 문자열을 만든다(노래 시작 전=Secondary, 지나면=Primary)."""
    tokens = _karaoke_tokens(cue.get("ass_text") or cue.get("text") or "", language)
    if not tokens:
        return ""
    start = float(cue.get("start") or 0.0)
    end = float(cue.get("end") or start)
    total_cs = max(int(round((end - start) * 100)), 1)
    weights = [max(visible_len(t), 1) for t in tokens]
    wsum = sum(weights)
    cs_list: list[int] = []
    used = 0
    for i, w in enumerate(weights):
        if i == len(tokens) - 1:
            cs = max(total_cs - used, 1)
        else:
            cs = max(int(round(total_cs * w / wsum)), 1)
            if used + cs > total_cs - (len(tokens) - 1 - i):
                cs = max(total_cs - used - (len(tokens) - 1 - i), 1)
        cs_list.append(cs)
        used += cs
    is_word_lang = not (language == "ja" or _is_cjk_no_space("".join(tokens)))
    parts: list[str] = []
    for i, (tok, cs) in enumerate(zip(tokens, cs_list)):
        sep = " " if (is_word_lang and i < len(tokens) - 1) else ""
        parts.append(f"{{\\k{cs}}}{_ass_escape(tok)}{sep}")
    return "".join(parts)


def allocate_cues(line_times: list[dict[str, Any]], max_chars: int = 15,
                  language: str | None = None) -> list[dict[str, Any]]:
    """TTS 줄별 [start,end] 안에서 청크 길이 비율로 cue 시간을 배분한다."""
    cues: list[dict[str, Any]] = []
    for li, lt in enumerate(line_times):
        text = lt.get("text") or ""
        start = float(lt.get("start") or 0.0)
        end = float(lt.get("end") or start)
        dur = max(end - start, 0.05)
        chunks = split_into_chunks(text, max_chars, language)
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
                "text": strip_emphasis(c),
                "ass_text": c,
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
    for cue in cues:
        cue["words"] = _words_for_cue(cue, language)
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
        out.append(f"{i}\n{_srt_time(c['start'])} --> {_srt_time(c['end'])}\n{strip_emphasis(c['text'])}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def _ass_escape(text: str) -> str:
    return text.replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", " ")


# --------------------------------------------------------------------------- #
# v1.6.0 자막 스타일별 ASS 헤더/대화 줄
# --------------------------------------------------------------------------- #
def _style_header(style_id: str, size: int, mv: int) -> str:
    """스타일 프리셋별 [V4+ Styles] 블록. (ASS 색상 = &HAABBGGRR)"""
    font = "Noto Sans CJK KR"
    if style_id == "neon":
        # 네온 글로우 — 외곽선 시안(#00E5FF → &HFFE500&), 발광 레이어 핑크(#FF3D81 → &H813DFF&)
        styles = (
            f"Style: NeonGlow,{font},{size},&H813DFF,&H813DFF,&H813DFF,&H813DFF,-1,0,0,0,100,100,0,0,1,8,0,2,40,40,{mv},1\n"
            f"Style: Text,{font},{size},&H00FFFFFF,&H00FFFFFF,&HFFE500,&H00000000,-1,0,0,0,100,100,0,0,1,4,0,2,40,40,{mv},1\n"
            f"Style: Kara,{font},{size},&H00E6FF,&H00FFFFFF,&HFFE500,&H00000000,-1,0,0,0,100,100,0,0,1,4,0,2,40,40,{mv},1\n"
        )
    elif style_id == "glass":
        # 글래스 박스 — 반투명 화이트 패널(OutlineColour=테두리, BackColour=채움) + 네이비 글씨
        styles = (
            f"Style: Box,{font},{size},&H5CFFFFFF,&H80FFFFFF,&H80FFFFFF,&H5CFFFFFF,-1,0,0,0,100,100,0,0,3,24,0,2,40,40,{mv},1\n"
            f"Style: Text,{font},{size},&H26170E,&H26170E,&HFFFFFFFF,&H66000000,-1,0,0,0,100,100,0,0,1,2,0,2,40,40,{mv},1\n"
            f"Style: Kara,{font},{size},&H4A6BFF,&H26170E,&HFFFFFFFF,&H66000000,-1,0,0,0,100,100,0,0,1,2,0,2,40,40,{mv},1\n"
        )
    elif style_id == "minimal":
        # 미니멀 클린 — 박스 없이 얇은 외곽선, 코랄 강조(#FF6B4A → &H4A6BFF&)
        styles = (
            f"Style: Text,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,40,40,{mv},1\n"
            f"Style: Kara,{font},{size},&H4A6BFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,40,40,{mv},1\n"
        )
    else:  # travelnote (기본)
        styles = (
            f"Style: Box,{font},{size},&H66000000,&H66000000,&H66000000,&H66000000,-1,0,0,0,100,100,0,0,3,16,0,2,40,40,{mv},1\n"
            f"Style: Text,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,40,40,{mv},1\n"
            f"Style: Kara,{font},{size},&H00E6FF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,40,40,{mv},1\n"
        )
    return (
        "[Script Info]\n"
        "Title: AI 여행 쇼츠 스튜디오 자막\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {config.VIDEO_W}\n"
        f"PlayResY: {config.VIDEO_H}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n"
        "YCbCr Matrix: TV.709\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        + styles +
        "\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )


def write_ass(cues: list[dict[str, Any]], path: Path, max_chars: int = 15,
              style: str | None = None, karaoke: bool = True,
              language: str | None = None) -> Path:
    style_id = style if style in SUBTITLE_STYLE_IDS else DEFAULT_SUBTITLE_STYLE
    size_off = {"neon": 2, "glass": 0, "minimal": -2}.get(style_id, 2)
    size = max(40, subtitle_font_size(max_chars) + size_off)
    # 인스타 릴스 / 틱톡 하단 캡션·계정 UI(하단 ~320px)에 가리지 않도록
    # 자막 MarginV 를 세이프존 위(하단 360~400px 위치)로 올린다.
    mv = int(config.SUBTITLE_MARGIN_V)
    header = _style_header(style_id, size, mv)
    hi_color = {"minimal": ASS_CORAL_COLOR}.get(style_id, ASS_HIGHLIGHT_COLOR)
    rows = []
    for c in cues:
        st, en = _ass_time(c["start"]), _ass_time(c["end"])
        plain = _ass_escape(strip_emphasis(c["text"]))
        marked = c.get("ass_text") or c.get("text") or ""
        if style_id in ("travelnote", "glass"):
            rows.append(f"Dialogue: 0,{st},{en},Box,,0,0,0,,{plain}")
        if style_id == "neon":
            rows.append(f"Dialogue: 0,{st},{en},NeonGlow,,0,0,0,,{{\\blur8\\fscx104\\fscy104}}{plain}")
        if karaoke:
            body = _karaoke_text(c, language)
            rows.append(f"Dialogue: 1,{st},{en},Kara,,0,0,0,,{body}")
        else:
            hl = ass_highlight(marked, hi_color=hi_color)
            rows.append(f"Dialogue: 1,{st},{en},Text,,0,0,0,,{hl}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def cue_duration(cues: list[dict[str, Any]]) -> float:
    return max((c["end"] for c in cues), default=0.0)


TAG_POS_X = config.HINT_TAG_X
TAG_POS_Y = config.HINT_TAG_Y + 6


def write_tag_ass(events: list[dict[str, Any]], path: Path) -> Path:
    """v1.2.0 컷 포인트 태그 레이어(좌상단 미니 배지) — 예: ● 실내 온수풀

    events: [{start, end, text}] — 각 컷이 화면에 보이는 구간 동안만 표시한다.
    libass 로 그리므로 추가 입력 스트림 없이 가볍게 번인된다.
    """
    header = f"""[Script Info]
Title: AI 여행 쇼츠 스튜디오 컷 포인트 태그
ScriptType: v4.00+
PlayResX: {config.VIDEO_W}
PlayResY: {config.VIDEO_H}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Tag,Noto Sans CJK KR,40,&H00FFFFFF,&H00FFFFFF,&H301A0E0A,&H80000000,-1,0,0,0,100,100,0,0,3,12,0,7,{TAG_POS_X},{TAG_POS_X},96,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for ev in events:
        txt = _ass_escape(str(ev.get("text") or "").strip())
        if not txt:
            continue
        # ● 핀 대체 점을 코랄색으로 (ASS 색은 &HBBGGRR&)
        body = f"{{\\an7\\pos({TAG_POS_X},{TAG_POS_Y})\\c&H4A6BFF&}}●{{\\c&HFFFFFF&}} {txt}"
        rows.append(f"Dialogue: 0,{_ass_time(float(ev['start']))},{_ass_time(float(ev['end']))},Tag,,0,0,0,,{body}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def estimate_audio_duration(lines: list[dict[str, Any]], rate: float = 1.2,
                            language: str | None = None) -> float:
    """대략적인 예상 길이(초). 언어별 글자당 발음 길이(한국어 실측 기준) / 속도배율 + 줄당 0.28초."""
    meta = config.language_meta(language)
    sec_per_char = float(meta.get("sec_per_char") or 0.14)
    chars = sum(visible_len(ln.get("text", "")) for ln in lines)
    return max(1.0, chars * sec_per_char / max(rate, 0.5) + len(lines) * 0.28 + 0.4)
