# 🎬 AI 여행 쇼츠 스튜디오 (`travel-shorts-studio`)

유튜브 여행 쇼츠 제작 흐름을 5단계 작업실로 옮긴 **로컬 풀스택 웹앱**입니다.
**API 키 없이 무료로 바로 테스트**할 수 있고(ffmpeg + Edge-TTS + 내장 대본 공식), 원하면 **Google Veo · Kling · Runway · OpenAI · Gemini** 유료 API 키를 연결해 AI 생성으로 전환할 수 있습니다.

```
분석실 → 사진방 → 영상실 → 대본실 → 완성본실   (+ 완성 보관함 · 설정)
```

- **백엔드** FastAPI (`app/`) · **프론트엔드** 모던 한국어 싱글 페이지 UI (`static/`)
- **출력** 1080×1920 세로형(9:16) · 30fps · H.264 High + AAC · `+faststart` MP4
- **실행 주소** `http://127.0.0.1:8000` (내 PC에서만 접근 가능)

---

## ✨ 주요 기능

### 1. 분석실 — 숙소 정보 모으기
- 숙소 URL을 넣으면 `httpx` + `BeautifulSoup` 으로 제목·소개·이미지(최대 9장)를 자동 추출합니다.
- 쿠팡 트래블 · 부킹닷컴 · 아고다처럼 **자동 접속(봇)을 차단하는 사이트**는 막힘을 친절하게 안내하고, 바로 옆의 **드래그앤드롭 다중 사진 업로드 + 숙소 특징 메모** 입력으로 이어가게 해 줍니다(하이브리드 입력).
- **[✨ 샘플 여수 오션뷰 풀빌라로 바로 테스트]** 버튼: 클릭 한 번으로 사진 8장(추천 공식대로 7장 선택 완료)이 준비되어 전체 흐름을 바로 체험할 수 있습니다.

### 2. 사진방 — 사진 고르기 & 컷 옵션
- 카드 그리드로 수집/업로드 사진을 보여 주고, **드래그** 또는 **순서 번호 입력**으로 정렬합니다.
- 체크박스로 **7~9장 선택** (추천 공식: `💧 물·수영장 3장 → 🛏 객실 2장 → ✨ 시그니처 2장`, 화면 상단에 실시간 카운트 표시).
- 컷마다 옵션:
  - **카메라 무빙** `줌인` / `줌아웃` / `좌우패닝` / `드론상승`
  - **분위기 효과** `기본` / `온천 김·안개` / `반짝임`
  - **사람 넣기** 토글 — 무료 데모에서는 자연스러운 커플 실루엣 오버레이로 합성(유료 이미지 편집 API를 붙이면 자연스러운 인물 합성으로 교체되는 자리)
  - **이 컷 제외** · **컷 길이**(2.5 / 3.0 / 3.5초)
- **[확정하고 영상·대본 만들기]** → 영상 클립과 대본이 자동으로 만들어지며 영상실로 이동합니다.

### 3. 영상실 — 사진 → 세로형 영상 클립
- **무료 기본 엔진**: `ffmpeg` Ken Burns 무빙으로 사진 1장을 2.5~3.5초 · 1080×1920 · 30fps MP4 클립으로 변환합니다. (효과: 안개/김 텍스처 드리프트, 반짝임 스파클, 사람 실루엣 합성)
- **어댑터 패턴**: 설정 화면이나 `.env` 에 키를 넣으면 **Google Veo / Kling AI / Runway** Image-to-Video API 를 실제로 호출합니다(`app/video_adapters.py`). 키가 없으면 해당 엔진은 🔒 로 표시됩니다.

### 4. 대본실 — 대본 · 한국어 TTS · 한 줄 자막
- **무료 기본 대본**: 백코치 3단계 공식 — `① 지역·숙소명을 숨긴 호기심 훅 → ② 물·객실·시그니처 소구점 → ③ 저장·댓글 유도 CTA`. 숙소 메모의 키워드(인피니티 풀, 자쿠지, 조식, 독채, 가격, 지역 등)를 읽어 문장을 만듭니다.
- 문장별 **텍스트 박스에서 자유롭게 수정** 가능(자동 저장), 문장 추가·삭제·순서 변경·역할(훅/본문/CTA) 변경, 해시태그 편집.
- **OpenAI / Gemini API 키**를 넣으면 LLM 대본 생성으로 전환(JSON 출력 강제).
- **무료 한국어 TTS**: `edge-tts` — `선혜(여성)`, `인준(남성)`, `현수(남성, 다국어)` 선택.
  - 재생 속도 **기본 1.2x**(0.8~1.6 조절) → edge-tts `rate="+20%"`.
  - **문장 사이 묵음/쉼 구간 자동 제거**: 문장별로 합성해 앞뒤 묵음과 0.3초 넘는 긴 쉼을 `silenceremove` 로 걷어내고 짧은 간격(0.12초)으로 이어 붙입니다.
  - 문장마다 실제 길이를 재서 **정확한 자막 타이밍**을 계산합니다.
- **한 줄 자막 자동 생성**: 문장을 쉼표·어절 경계에서 **한 줄 14~16자 내외**(기본 15자, 10~20자 조절)로 나눠 cue 를 만들고 **SRT · ASS** 파일로 저장합니다.
- Typecast · ElevenLabs API 키 입력 슬롯도 설정 화면에 준비되어 있습니다(ElevenLabs는 기본 voice id로 동작, Typecast는 슬롯만).

### 5. 완성본실 & 완성 보관함
- `ffmpeg` 로 클립들을 **크로스페이드(0.35초)** 로 잇고 + TTS 오디오 합성 + **한 줄 자막 번인**(libass: 굵은 흰 글씨 + 검은 테두리 + 반투명 박스) + **우측 상단 `광고` 배지** 자동 삽입 → **1080×1920 H.264 MP4**.
- 음성 길이에 맞춰 컷 길이를 다시 계산해 클립을 렌더링하므로 영상과 음성 길이가 자연스럽게 맞습니다.
- 웹 UI에서 바로 **영상 재생**, **MP4 다운로드**, **대본/해시태그 복사**, SRT/ASS 다운로드, **완성 보관함**(프로젝트 목록·열기·MP4·삭제) 관리.

---

## 🚀 설치 & 실행

### 준비물
- **Python 3.10 이상** — Windows는 Python이 설치돼 있지 않아도 `run.bat`이 폴더 내부 `.python\`에 포터블 Python 3.12를 자동으로 구성합니다. (python.org 설치 시에는 "Add python.exe to PATH" 체크)
- **인터넷 연결** — Edge-TTS 음성 합성과 선택적 API 호출에 필요(영상 렌더링 자체는 오프라인 가능)
- **ffmpeg** — 따로 설치하지 않아도 됩니다. 아래 순서로 자동 탐색합니다.
  1. 환경변수 `TSS_FFMPEG`
  2. 시스템 `PATH` 의 `ffmpeg`
  3. `requirements.txt` 에 포함된 **`imageio-ffmpeg`** 내장 바이너리 (fallback)
  4. 프로젝트의 `bin/` 폴더, Windows `C:\ffmpeg\bin` 등 일반 경로
  > `ffprobe` 가 없으면 `ffmpeg -i` 출력을 파싱해 미디어 정보를 대신 읽습니다.

### Windows — 원클릭
`run.bat` 더블클릭. **Python이 설치돼 있지 않아도 `run.bat`을 더블클릭하면 폴더 내부 `.python\`에 포터블 Python을 자동 구성해 실행됩니다.**

실행 순서는 이렇습니다.
1. 폴더 안에 `.python\python.exe`가 이미 있으면 그대로 사용(포터블 모드)
2. 시스템 `python` 또는 `py -3`(3.10 이상)가 있으면 `.venv` 가상환경을 만들어 사용
3. 둘 다 없으면 `.python\` 폴더에 Python 3.12 embeddable을 내려받아 압축 해제 → `python312._pth`의 `import site` 활성화 → `get-pip.py`로 pip 설치 후 진행

그다음 pip 업그레이드 → `requirements.txt` 패키지 설치 → 서버 실행(2초 뒤 브라우저 자동 열림) 순으로 진행됩니다. 처음 한 번만 내려받고, 다음 실행부터는 바로 시작됩니다.

### Mac / Linux — 원클릭
```bash
chmod +x run.sh
./run.sh
```

### 수동 실행 (모든 OS 공통)
```bash
cd travel-shorts-studio
python -m venv .venv
# Windows: .venv\Scripts\activate     Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 브라우저에서 http://127.0.0.1:8000 열기
```
포트 변경: `PORT=9000 ./run.sh` (Windows: `set PORT=9000 && run.bat`)

### 환경변수 / `.env` (선택)
```bash
cp .env.example .env        # Windows: copy .env.example .env
```
`.env` 에 키를 적어 두거나, 앱의 **⚙️ 설정** 화면에서 입력할 수 있습니다.
우선순위: **설정 화면(`data/settings.json`) 값 → `.env`/환경변수**. 키는 화면/응답에 원문이 아니라 `••••••1234` 처럼 마스킹해서만 표시됩니다.

---

## 🔑 API 키 연결 가이드 (선택)

키가 없어도 **무료 모드**로 분석 → 사진 → 영상 → 대본 → TTS → 완성본 전체 흐름이 동작합니다.

| 단계 | 제공자 | 설정 화면 키 / `.env` | 발급처 | 동작 |
|---|---|---|---|---|
| 영상 | **무료 FFmpeg 엔진** | 없음 | — | Ken Burns 무빙 · 효과 필터 · 크로스페이드 (기본) |
| 영상 | Google Veo | `google_veo` / `GOOGLE_API_KEY` | Google AI Studio | `veo-3.0-generate-preview` 등 `predictLongRunning` Image-to-Video |
| 영상 | Kling AI | `kling_access_key`, `kling_secret_key` / `KLING_ACCESS_KEY`, `KLING_SECRET_KEY` | Kling 개발자 콘솔 | HS256 JWT 서명 → `image2video` 태스크 폴링 |
| 영상 | Runway | `runway` / `RUNWAY_API_KEY` | dev.runwayml.com | `gen4_turbo` Image-to-Video 태스크 폴링 |
| 대본 | 무료 백코치 공식 | 없음 | — | 키워드 규칙 기반 템플릿 (기본) |
| 대본 | OpenAI GPT | `openai` / `OPENAI_API_KEY` | platform.openai.com | Chat Completions (JSON 모드), 기본 `gpt-4o-mini` |
| 대본 | Google Gemini | `gemini` / `GEMINI_API_KEY` | Google AI Studio | `generateContent` (JSON MIME), 기본 `gemini-2.5-flash` |
| TTS | Edge-TTS (무료 기본) | 없음 | — | `ko-KR-SunHiNeural` · `ko-KR-InJoonNeural` · `ko-KR-HyunsuMultilingualNeural` |
| TTS | ElevenLabs | `elevenlabs` / `ELEVENLABS_API_KEY` | elevenlabs.io | 기본 voice id 로 문장별 합성 |
| TTS | Typecast | `typecast` / `TYPECAST_API_KEY` | typecast.ai | **설정 슬롯만 준비** (현재는 Edge-TTS 사용 안내) |

> 유료 영상 엔진은 사진 1장당 수십 초~수 분이 걸리고, 제공자 정책/모델 이름은 바뀔 수 있습니다.
> 모델 이름은 설정 화면(또는 `data/settings.json`)에서 바꿀 수 있습니다: `veo_model`, `openai_model`, `gemini_model`.

---

## 🗂 프로젝트 구조
```
travel-shorts-studio/
├─ app/
│  ├─ main.py             # FastAPI 라우트 · 정적/미디어 마운트
│  ├─ config.py           # 경로 · 설정(settings.json/.env) · API 키 마스킹
│  ├─ store.py            # 프로젝트 저장소(data/projects/<id>/project.json)
│  ├─ analyzer.py         # 1단계: URL 메타·이미지 추출, 봇 차단 감지, 업로드/샘플
│  ├─ overlays.py         # Pillow: 사람 실루엣 · 안개 · 스파클 · 광고 배지
│  ├─ video_engine.py     # 3단계: ffmpeg Ken Burns 클립 렌더러
│  ├─ video_adapters.py   # Veo / Kling / Runway 어댑터
│  ├─ script_engine.py    # 4단계: 백코치 공식 템플릿 + OpenAI/Gemini
│  ├─ tts_engine.py       # 4단계: edge-tts 문장별 합성 · silenceremove · cue 타이밍
│  ├─ subtitles.py        # 한 줄 자막 분할 · SRT/ASS 작성
│  ├─ composer.py         # 5단계: xfade + 오디오 + ASS 자막 번인 + 광고 배지
│  └─ ffmpeg_utils.py     # ffmpeg/ffprobe 자동 탐색 · 실행 · probe
├─ static/                # index.html · styles.css · app.js (SPA)
├─ assets/
│  ├─ samples/            # 샘플 여수 오션풀빌라 사진 8장 (1×9:16)
│  └─ fonts/NotoSansKR-Bold.otf   # 한글 자막용 폰트 (SIL OFL)
├─ data/                  # 실행 데이터 (프로젝트 · settings.json · cache) — 자동 생성
├─ requirements.txt · .env.example · run.sh · run.bat · README.md
```

### 프로젝트 데이터 (`data/projects/<id>/`)
```
project.json        프로젝트 상태(분석·사진 옵션·대본·TTS·클립·완성본 메타)
source/             수집·업로드 사진(JPEG 정규화)
clips/clip_XX.mp4   영상 클립 (2.5~3.5초, 1080×1920)
audio/voice.wav     TTS 합성 음성 (44.1kHz) · voice_preview.mp3
subs/subtitles.srt  · subtitles.ass   한 줄 자막 파일
output/final.mp4    최종 완성본 · badge_ad.png(광고 배지)
fonts/              ASS 자막 번인용 폰트 복사본
```

---

## 🔌 REST API 요약

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/health` | ffmpeg/ffprobe/폰트 상태, 규격 |
| GET / PUT | `/api/settings` | 설정·API키(마스킹) 조회 / 저장 (`clear_keys` 로 삭제) |
| GET / POST | `/api/projects` | 프로젝트 목록(보관함) / 새 프로젝트 |
| POST | `/api/projects/sample` | 샘플 프로젝트 생성(여수 오션뷰 풀빌라) |
| GET / PATCH / DELETE | `/api/projects/{id}` | 조회 / 제목·메모 수정 / 삭제 |
| POST | `/api/projects/{id}/analyze` | `{url, memo}` URL 분석(차단 시 `result.blocked=true` 로 200 응답) |
| POST | `/api/projects/{id}/upload` | `multipart: files[], memo` 사진 다중 업로드 |
| PATCH | `/api/projects/{id}/photos` | 사진 순서·선택·태그·무빙·효과·사람·제외·길이 저장 (+ 메모) |
| POST | `/api/projects/{id}/photos/confirm` | 선택 검증(최대 9컷, 최소 3컷) 후 영상 단계로 |
| POST | `/api/projects/{id}/video/generate` | `{provider}` 무료 클립 생성 / 유료 어댑터 호출 |
| POST | `/api/projects/{id}/script/generate` | `{provider}` 대본 생성(free/openai/gemini) |
| POST | `/api/projects/{id}/script/update` | 대본·해시태그·TTS 옵션 저장 |
| POST | `/api/projects/{id}/audio/generate` | edge-tts 음성 + 한 줄 자막 cue/SRT/ASS 생성 |
| GET | `/api/projects/{id}/subs/srt\|ass` | 자막 파일 다운로드 |
| POST | `/api/projects/{id}/final/compose` | `{burn_subtitles, show_ad}` 최종 합성 |
| GET | `/api/projects/{id}/final/download` | 완성 MP4 다운로드 |
| GET | `/media/{id}/...` | 프로젝트 미디어(사진·클립·음성·영상) 정적 서빙 |

---

## 🩺 문제 해결

- **"ffmpeg 없음" 칩이 보여요** → `pip install -r requirements.txt` 를 다시 실행하세요(`imageio-ffmpeg` 설치). 또는 시스템 ffmpeg 설치 후 `.env` 에 `TSS_FFMPEG=C:\ffmpeg\bin\ffmpeg.exe` 처럼 지정.
- **URL 분석이 "자동 수집이 막혔어요"로 나와요** → 쿠팡 트래블·부킹닷컴·아고다 등은 봇을 차단합니다. 정상 동작이며, 아래 사진 드래그앤드롭 업로드 + 숙소 특징 메모로 바로 이어가면 됩니다.
- **"Edge-TTS 합성 실패"** → 인터넷 연결을 확인하세요(edge-tts는 Microsoft 음성 서비스에 접속). 잠시 후 다시 시도해도 됩니다.
- **자막 글자가 네모(□)로 보여요** → `assets/fonts/NotoSansKR-Bold.otf` 파일이 있는지 확인하세요. (없으면 OS 기본 한글 폰트로 대체 시도)
- **최종 합성이 느려요** → 1080×1920 30fps x264 인코딩이라 7컷 기준 대략 30~50초 걸립니다(4코어 기준).
- **Windows에서 `python` 이 없대요** → 이제 `run.bat` 이 알아서 폴더 내부 `.python\`에 포터블 Python 3.12를 내려받아 구성합니다. 자동 설치가 실패하면 인터넷 연결(python.org · bootstrap.pypa.io 접속 가능 여부)을 확인하거나 python.org 설치 시 "Add python.exe to PATH" 를 체크해 주세요. `.python` 폴더를 지우면 다음 실행 때 다시 설치됩니다.
- **저장된 데이터 초기화** → 앱 종료 후 `data/` 폴더를 지우면 됩니다(프로젝트·설정 모두 초기화).

---

## 🔒 프라이버시 · 라이선스
- 서버는 `127.0.0.1` 에만 바인딩되며 프로젝트 파일과 설정은 이 PC의 `data/` 폴더에만 저장됩니다.
- API 키는 설정 화면/응답에서 마스킹되며 로그·프론트엔드로 원문이 나가지 않습니다.
- URL 분석은 로컬/사설 네트워크 주소를 차단합니다(SSRF 방지).
- 자막 폰트: **Noto Sans CJK KR Bold** (SIL Open Font License 1.1) — `assets/fonts/` 참고.

## ✅ 무료 모드 한 줄 요약
> API 키 0개로 — URL 분석(또는 샘플/업로드) → 사진 7컷 선택 → ffmpeg Ken Burns 클립 → 백코치 공식 대본 → Edge-TTS 한국어 음성 + 한 줄 자막 → 1080×1920 `광고` 표시 MP4 완성 → 다운로드.
