"""설정, 경로, API 키 관리.

- 실행 중 바뀌는 API 키/기본값은 `data/settings.json` 에 저장한다.
- `settings.json` 에 값이 없으면 프로젝트 루트의 `.env` (또는 환경변수) 값을 사용한다.
- API 키는 화면/응답으로 절대 원문을 돌려주지 않고 마스킹해서만 보여 준다.
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = BASE_DIR / "assets"
STATIC_DIR = BASE_DIR / "static"
SAMPLES_DIR = ASSETS_DIR / "samples"
FONTS_DIR = ASSETS_DIR / "fonts"
ENV_FILE = BASE_DIR / ".env"

DATA_DIR = Path(os.environ.get("TSS_DATA_DIR") or (BASE_DIR / "data"))
PROJECTS_DIR = DATA_DIR / "projects"
CACHE_DIR = DATA_DIR / "cache"
SETTINGS_FILE = DATA_DIR / "settings.json"

# 최종 영상 규격 (9:16 세로형)
VIDEO_W, VIDEO_H = 1080, 1920
FPS = 30
AUDIO_RATE = 44100
SAMPLE_DURATION = 3.0          # 기본 컷 길이(초)
MIN_CUT_DURATION, MAX_CUT_DURATION = 2.5, 3.5
CUT_HARD_MIN, CUT_HARD_MAX = 1.2, 6.0   # 바이럴 템포(첫 컷 1.8초 등)까지 허용하는 절대 범위
CUT_RENDER_MAX = 15.0          # 화면-자막 1:1 동기화 컷 렌더링 절대 상한(긴 대본 줄 대비)
CROSSFADE = 0.35               # 클립 간 크로스페이드(초)

# v1.2.0 화면-자막 1:1 동기화
SYNC_CUT_MIN = 1.8             # 컷 최소 길이(초) — 컷 길이 = max(1.8, 음성 길이 + 크로스페이드 + 0.15)
SYNC_CUT_TAIL = 0.15           # 음성이 끝난 뒤 컷이 넘어가기까지 여유(초)
AUDIO_LEAD = 0.12              # 컷 시작 → 해당 컷 음성 시작 지연(초, 전환 페이드 여유)
# v1.5.0 템포 프리셋별 동기화 컷 최소 길이·꼬리 여유 (트래블노트 숏컷 = 1.3~2.0초 빠른 컷)
PACING_SYNC_MIN: dict[str, float] = {"travelnote_shortcut": 1.25}
PACING_SYNC_TAIL: dict[str, float] = {"travelnote_shortcut": 0.05}

# v1.2.0 무료 모드 전환 효과 (컷 순서대로 번갈아 적용)
XFADE_TRANSITIONS: list[str] = ["zoomin", "smoothup", "wipeleft", "fadewhite", "circleopen", "fade"]

# v1.3.0 무료 영상 퀄리티 부스터 — 상단 진행 바 + 컷 전환 우쉬 효과음
PROGRESS_BAR_HEIGHT = 6                 # 화면 맨 위(y=0) 코랄 프로그레스 바 높이(px)
PROGRESS_BAR_COLOR = "0xff6b4a"         # 코랄 (#ff6b4a)
PROGRESS_BAR_RGB = (255, 107, 74)
SFX_DIR = CACHE_DIR / "sfx"
WHOOSH_DURATION = 0.25                  # 부드러운 우쉬 전환 효과음 길이(초)
WHOOSH_VOLUME_DB = -22.0                # 컷 전환마다 음성과 겹치지 않게 낮은 볼륨으로 믹싱
# v1.6.0 전환 SFX 4종 + 없음
SFX_PRESETS: list[dict[str, str]] = [
    {"id": "whoosh", "label": "💨 우쉬 (기본)", "desc": "0.25초 부드러운 바람 소리 — 차분한 전환"},
    {"id": "pop", "label": "🫧 팝", "desc": "짧고 통통 튀는 팝 — 빠른 숏컷 전환에 경쾌"},
    {"id": "ding", "label": "🔔 딩", "desc": "맑은 벨 소리 — 포인트 강조 전환"},
    {"id": "click", "label": "🖱️ 클릭", "desc": "짧은 타격음 — 리듬감 있는 스냅"},
    {"id": "none", "label": "🔇 없음", "desc": "전환 효과음을 넣지 않습니다"},
]
SFX_IDS: list[str] = [s["id"] for s in SFX_PRESETS]
DEFAULT_SFX = "whoosh"

# v1.6.0 비트 스냅 — BGM BPM 기준 2박/4박(1마디) 경계에 컷 전환을 맞춘다
SNAP_BEATS_OPTIONS: list[dict[str, Any]] = [
    {"id": 2, "label": "2박 경계", "desc": "빠른 비트감 — 2박마다 컷 전환"},
    {"id": 4, "label": "4박(1마디)", "desc": "자연스러운 마디 경계 — 1마디마다 컷 전환"},
]
SNAP_BEAT_DEFAULT = 4
BPM_MIN, BPM_MAX = 40, 220              # BGM BPM 추정·입력 범위

# Gemini 모델 후보 — 신규 Google AI Studio 키에서 구 모델이 HTTP 404 를 반환하면 순서대로 자동 폴백
GEMINI_MODEL_FALLBACKS: list[str] = ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]

# v1.2.0 컷 장면 태그 · 클립당 영상 엔진 선택
SCENE_TYPES: list[str] = [
    "야외 수영장", "실내 온수풀", "객실/침실", "오션뷰/전망", "자쿠지/스파", "테라스/조식", "외관/야경", "기타",
]
CLIP_ENGINES: list[str] = ["", "free", "veo", "kling", "runway"]   # "" = 프로젝트 기본 엔진(자동)
VIDEO_EXTENSIONS = (".mp4", ".mov", ".webm")
VIDEO_MAX_BYTES = 120 * 1024 * 1024    # 동영상 클립 업로드 상한
VIDEO_CLIP_MAX_SOURCE = 8.0            # v1.6.0 동영상 클립은 원본 최대 8초 구간까지 사용(컷 길이·속도에 맞춤)
VIDEO_CLIP_MAX_SOURCE_LEGACY = 3.5    # v1.5.0 이하 기본값(참고용)
CLIP_SPEED_MIN, CLIP_SPEED_MAX = 0.5, 2.0      # v1.6.0 동영상 클립 속도(0.5× 슬로우 ~ 2.0× 배속)
CLIP_AUDIO_DUCK_DB = -10.0            # v1.6.0 클립 원음 유지 시 덕킹 레벨(dB)
ENHANCE_HQDN3D = "hqdn3d=4:3:6:4.5"   # v1.6.0 저해상도 사진 화질 보강 — 노이즈 제거
ENHANCE_UNSHARP = "unsharp=7:7:1.1:7:7:0.0"   # 화질 보강 시 샤프닝
FLOW_CLIP_MAX_SOURCE = 12.0           # v1.4.0 Google Flow 결과 영상은 최대 12초까지 실시간 구간을 사용해 컷 길이에 맞춤
HINT_TAG_X = 44                        # 컷 포인트 태그 좌상단 x
HINT_TAG_Y = 104                       # 우측 상단 광고 배지(y=96)와 같은 줄, 겹치지 않게 좌측 배치

# 바이럴 공식 기본값 (100만 뷰 여행·호텔 릴스/틱톡 분석 + @travel___note 벤치마킹 반영)
DEFAULT_PACING = "travelnote_shortcut"  # 컷 리듬 프리셋 기본값 (v1.5.0 · 1.4초 빠른 컷)
DEFAULT_COLOR_GRADE = "none"           # 시네마틱 색감 기본값
DEFAULT_HOOK_STYLE = "curiosity"       # 훅 스타일 기본값
HOOK_TITLE_MAX = 15                    # 오프닝 훅 메인 타이틀 최대 글자 수
HOOK_SUB_MAX = 18                      # v1.5.0 오프닝 서브 훅(알약 박스) 최대 글자 수
HOOK_BANNER_DURATION = 2.8             # 오프닝 훅 배너 노출 시간(0.0 ~ 2.8초)
HOOK_PUNCH_DECAY = 7.0                 # v1.5.0 첫 컷 오프닝 줌 펀치 감쇠 프레임 상수(30fps 기준 약 0.5초)

# 인스타 릴스 / 틱톡 UI 세이프존 (1080×1920 기준)
SAFE_ZONE_BOTTOM = 320                 # 하단 캡션·계정 UI가 가리는 영역(px)
SUBTITLE_MARGIN_V = 380                # 자막 MarginV — 세이프존 위(하단 360~400px 위치)
AD_BADGE_Y = 96                        # 우측 상단 광고 배지 상단 여백 (상단 UI 회피)
AD_BADGE_MARGIN_X = 44

# 무료 내장 BGM (ffmpeg 합성 · 캐시)
BGM_DIR = CACHE_DIR / "bgm"
BGM_VOLUME_DB = -18.0                  # TTS 음성 위에 깔리는 BGM 기본 음량
BGM_BUILTIN_SECONDS = 36.0             # 내장 BGM 1회 생성 길이(초) — 필요 시 루프 재생
# v1.6.0 BGM 팩 6종 — BPM·무드 태그 포함(트렌드 오디오 · 비트 스냅용)
BGM_PRESETS: list[dict[str, Any]] = [
    {"id": "none", "label": "없음 (음성만)", "desc": "TTS 음성만 재생합니다.", "bpm": 0, "mood": "", "builtin": False},
    {"id": "wave", "label": "🌊 잔잔한 파도 앰비언트", "desc": "핑크노이즈 + 저역 LFO 파도 리듬 (무료 생성·캐시)",
     "bpm": 0, "mood": "잔잔·힐링", "builtin": True},
    {"id": "lofi", "label": "🎹 몽환적 감성 패드 (Lo-fi)", "desc": "따뜻한 코드 사인파 패드 + 로우패스 (무료 생성·캐시)",
     "bpm": 80, "mood": "몽환·감성", "builtin": True},
    {"id": "house124", "label": "⚡ 업비트 하우스 (124 BPM)",
     "desc": "4박 쿵쿵 킥 + 오프비트 하이햇 + 베이스 + 코드 스탭 (무료 생성·캐시)",
     "bpm": 124, "mood": "신남·에너지", "builtin": True},
    {"id": "tropical112", "label": "🌴 트로피컬 릴스 (112 BPM)",
     "desc": "트로피컬 코드 플럭 + 셰이커 + 부드러운 킥 (무료 생성·캐시)",
     "bpm": 112, "mood": "청량·여름", "builtin": True},
    {"id": "cinematic85", "label": "🎬 시네마틱 앰비언트 (85 BPM)",
     "desc": "웅장한 저역 패드 + 느린 펄스 드럼 (무료 생성·캐시)",
     "bpm": 85, "mood": "웅장·감성", "builtin": True},
    {"id": "acoustic96", "label": "🎸 어쿠스틱 칠 (96 BPM)",
     "desc": "따뜻한 어쿠스틱 코드 플럭 + 소프트 셰이커 (무료 생성·캐시)",
     "bpm": 96, "mood": "편안·카페", "builtin": True},
]
BGM_BUILTIN_IDS: list[str] = [p["id"] for p in BGM_PRESETS if p.get("builtin")]

# v1.6.0 다국어(대본·자막·TTS) — KO / EN / JA
DEFAULT_LANGUAGE = "ko"
LANGUAGES: list[dict[str, Any]] = [
    {"id": "ko", "label": "한국어", "flag": "🇰🇷", "short": "KO", "default_voice": "ko-KR-SunHiNeural",
     "title_max": 15, "sub_max": 18, "sec_per_char": 0.14, "max_chars_scale": 1.0},
    {"id": "en", "label": "영어", "flag": "🇺🇸", "short": "EN", "default_voice": "en-US-AriaNeural",
     "title_max": 28, "sub_max": 34, "sec_per_char": 0.065, "max_chars_scale": 2.2},
    {"id": "ja", "label": "일본어", "flag": "🇯🇵", "short": "JA", "default_voice": "ja-JP-NanamiNeural",
     "title_max": 16, "sub_max": 20, "sec_per_char": 0.11, "max_chars_scale": 0.85},
]
LANGUAGE_IDS: list[str] = [l["id"] for l in LANGUAGES]


def language_meta(lang: str | None) -> dict[str, Any]:
    for l in LANGUAGES:
        if l["id"] == lang:
            return l
    return LANGUAGES[0]


def hook_title_max(lang: str | None) -> int:
    return int(language_meta(lang)["title_max"])


def hook_sub_max(lang: str | None) -> int:
    return int(language_meta(lang)["sub_max"])

# 설정 화면/저장에 쓰는 API 키 슬롯 (key -> 메타)
API_KEY_FIELDS: dict[str, dict[str, str]] = {
    "google_veo": {"label": "Google Veo API 키", "env": "GOOGLE_API_KEY", "group": "video",
                   "hint": "Google AI Studio에서 발급한 키. Veo 영상 생성에 사용합니다."},
    "kling_access_key": {"label": "Kling Access Key", "env": "KLING_ACCESS_KEY", "group": "video",
                         "hint": "Kling AI 개발자 콘솔의 Access Key."},
    "kling_secret_key": {"label": "Kling Secret Key", "env": "KLING_SECRET_KEY", "group": "video",
                         "hint": "Kling AI 개발자 콘솔의 Secret Key (JWT 서명용)."},
    "runway": {"label": "Runway API 키", "env": "RUNWAY_API_KEY", "group": "video",
               "hint": "Runway 개발자 페이지에서 발급한 API 키."},
    "openai": {"label": "OpenAI API 키", "env": "OPENAI_API_KEY", "group": "llm",
               "hint": "대본 생성을 GPT로 만들 때 사용합니다."},
    "gemini": {"label": "Google Gemini API 키", "env": "GEMINI_API_KEY", "group": "llm",
               "hint": "대본 생성을 Gemini로 만들 때 사용합니다."},
    "typecast": {"label": "Typecast API 키", "env": "TYPECAST_API_KEY", "group": "tts",
                 "hint": "유료 한국어 TTS 연결용 슬롯입니다."},
    "elevenlabs": {"label": "ElevenLabs API 키", "env": "ELEVENLABS_API_KEY", "group": "tts",
                   "hint": "ElevenLabs 음성 합성 연결용 슬롯입니다."},
}

TTS_PROVIDERS: dict[str, dict[str, str]] = {
    "edge": {"label": "Edge-TTS (무료 기본)", "key": ""},
    "typecast": {"label": "Typecast (API 키 필요)", "key": "typecast"},
    "elevenlabs": {"label": "ElevenLabs (API 키 필요)", "key": "elevenlabs"},
}

VOICES: list[dict[str, str]] = [
    {"id": "ko-KR-SunHiNeural", "label": "선혜 · 여성 (밝고 친근한 톤)", "lang": "ko"},
    {"id": "ko-KR-InJoonNeural", "label": "인준 · 남성 (차분한 내레이션)", "lang": "ko"},
    {"id": "ko-KR-HyunsuMultilingualNeural", "label": "현수 · 남성 (다국어 멀티)", "lang": "ko"},
    {"id": "en-US-AriaNeural", "label": "Aria · 여성 (밝고 또렷한 톤)", "lang": "en"},
    {"id": "en-US-GuyNeural", "label": "Guy · 남성 (차분한 나레이션)", "lang": "en"},
    {"id": "en-US-JennyNeural", "label": "Jenny · 여성 (친근한 여행 톤)", "lang": "en"},
    {"id": "ja-JP-NanamiNeural", "label": "Nanami · 여성 (밝고 자연스러운 톤)", "lang": "ja"},
    {"id": "ja-JP-KeitaNeural", "label": "Keita · 남성 (차분한 나레이션)", "lang": "ja"},
]


def voices_for_language(lang: str | None) -> list[dict[str, str]]:
    lid = language_meta(lang)["id"]
    return [v for v in VOICES if v.get("lang") == lid] or VOICES[:1]

DEFAULT_SETTINGS: dict[str, Any] = {
    "video_provider": "free",
    "llm_provider": "free",
    "tts_provider": "edge",
    "api_keys": {k: "" for k in API_KEY_FIELDS},
    "openai_model": "gpt-4o-mini",
    "gemini_model": "gemini-3.5-flash-lite",
    "veo_model": "veo-3.0-generate-preview",
    "default_voice": "ko-KR-SunHiNeural",
    "default_rate": 1.2,
    "remove_silence": True,
    "max_chars": 15,
    "default_pacing": DEFAULT_PACING,
    "default_color_grade": DEFAULT_COLOR_GRADE,
    "default_bgm": "none",
}

_lock = threading.RLock()


def parse_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    try:
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                out[k] = v
    except OSError:
        pass
    return out


def env_value(name: str) -> str:
    """환경변수 우선, 없으면 .env 파일 값."""
    v = os.environ.get(name, "").strip()
    if v:
        return v
    return parse_env_file(ENV_FILE).get(name, "").strip()


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict[str, Any]:
    with _lock:
        data: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
        merged = _deep_merge(DEFAULT_SETTINGS, data if isinstance(data, dict) else {})
        merged["api_keys"] = {k: str((merged.get("api_keys") or {}).get(k, "") or "") for k in API_KEY_FIELDS}
        return merged


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        cur = load_settings()
        if isinstance(patch.get("api_keys"), dict):
            for k, v in patch["api_keys"].items():
                if k in API_KEY_FIELDS and v is not None:
                    cur["api_keys"][k] = str(v).strip()
        for k in ("video_provider", "llm_provider", "tts_provider", "openai_model", "gemini_model",
                  "veo_model", "default_voice", "default_rate", "remove_silence", "max_chars",
                  "default_pacing", "default_color_grade", "default_bgm"):
            if k in patch and patch[k] is not None:
                cur[k] = patch[k]
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS_FILE)
        return cur


def clear_api_keys(names: list[str]) -> dict[str, Any]:
    with _lock:
        cur = load_settings()
        for n in names:
            if n in API_KEY_FIELDS:
                cur["api_keys"][n] = ""
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        return cur


def get_api_key(name: str, settings: dict[str, Any] | None = None) -> str:
    """settings.json 값 → .env/환경변수 순으로 API 키 조회."""
    if name not in API_KEY_FIELDS:
        return ""
    s = settings or load_settings()
    v = str((s.get("api_keys") or {}).get(name, "") or "").strip()
    if v:
        return v
    return env_value(API_KEY_FIELDS[name]["env"])


def api_key_source(name: str, settings: dict[str, Any] | None = None) -> str:
    s = settings or load_settings()
    if str((s.get("api_keys") or {}).get(name, "") or "").strip():
        return "settings"
    if env_value(API_KEY_FIELDS[name]["env"]):
        return ".env"
    return ""


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "••••••"
    return "••••••" + value[-4:]


def public_settings() -> dict[str, Any]:
    """프론트엔드로 내보내는 안전한 설정 (키 원문 제외)."""
    s = load_settings()
    keys_public = {}
    for name, meta in API_KEY_FIELDS.items():
        val = get_api_key(name, s)
        keys_public[name] = {
            "label": meta["label"],
            "hint": meta["hint"],
            "group": meta["group"],
            "configured": bool(val),
            "masked": mask_secret(val),
            "source": api_key_source(name, s),
        }
    providers = {
        "video": {
            "free": {"label": "무료 FFmpeg 엔진", "available": True, "requires": []},
            "veo": {"label": "Google Veo", "available": bool(get_api_key("google_veo", s)), "requires": ["google_veo"]},
            "kling": {"label": "Kling AI", "available": bool(get_api_key("kling_access_key", s) and get_api_key("kling_secret_key", s)),
                      "requires": ["kling_access_key", "kling_secret_key"]},
            "runway": {"label": "Runway", "available": bool(get_api_key("runway", s)), "requires": ["runway"]},
        },
        "llm": {
            "free": {"label": "무료 백코치 공식", "available": True, "requires": []},
            "openai": {"label": "OpenAI GPT", "available": bool(get_api_key("openai", s)), "requires": ["openai"]},
            "gemini": {"label": "Google Gemini", "available": bool(get_api_key("gemini", s)), "requires": ["gemini"]},
        },
        "tts": {
            pid: {"label": p["label"], "available": (not p["key"]) or bool(get_api_key(p["key"], s)),
                  "requires": [p["key"]] if p["key"] else []}
            for pid, p in TTS_PROVIDERS.items()
        },
    }
    return {
        "video_provider": s["video_provider"],
        "llm_provider": s["llm_provider"],
        "tts_provider": s["tts_provider"],
        "openai_model": s["openai_model"],
        "gemini_model": s["gemini_model"],
        "veo_model": s["veo_model"],
        "default_voice": s["default_voice"],
        "default_rate": s["default_rate"],
        "remove_silence": s["remove_silence"],
        "max_chars": s["max_chars"],
        "default_pacing": s.get("default_pacing", DEFAULT_PACING),
        "default_color_grade": s.get("default_color_grade", DEFAULT_COLOR_GRADE),
        "default_bgm": s.get("default_bgm", "none"),
        "bgm_presets": BGM_PRESETS,
        "sfx_presets": SFX_PRESETS,
        "languages": LANGUAGES,
        "snap_beats_options": SNAP_BEATS_OPTIONS,
        "keys": keys_public,
        "providers": providers,
        "voices": VOICES,
        "env_file": str(ENV_FILE),
        "settings_file": str(SETTINGS_FILE),
    }
