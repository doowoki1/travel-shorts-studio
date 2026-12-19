# 🎬 AI 여행 쇼츠 스튜디오 (`travel-shorts-studio`) — v1.6.0

유튜브 여행 쇼츠 제작 흐름을 5단계 작업실로 옮긴 **로컬 풀스택 웹앱**입니다.
**API 키 없이 무료로 바로 테스트**할 수 있고(ffmpeg + Edge-TTS + 내장 대본 공식), 원하면 **Google Veo · Kling · Runway · OpenAI · Gemini** 유료 API 키를 연결해 AI 생성으로 전환할 수 있습니다.

```
분석실 → 사진방 → 영상실 → 대본실 → 완성본실   (+ 완성 보관함 · 설정)
```

- **백엔드** FastAPI (`app/`) · **프론트엔드** 모던 한국어 싱글 페이지 UI (`static/`)
- **출력** 1080×1920 세로형(9:16) · 30fps · H.264 High + AAC · `+faststart` MP4 (lanczos 스케일 + unsharp 샤프닝)
- **실행 주소** `http://127.0.0.1:8000` (내 PC에서만 접근 가능)

---

## 🆕 v1.6.0 — 🎵 비트 스냅 · 단어별 카라오케 자막 · 다국어(EN/JA) · 커버+메타 ZIP 업그레이드

1. **트렌드 오디오 · BPM 비트 스냅 · 전환 SFX 4종 · 클립 원음 유지**
   - **BGM 팩 6종 (BPM·무드 태그 포함)**: 기존 `🌊 잔잔한 파도 앰비언트` · `🎹 몽환적 감성 패드 (Lo-fi, 80 BPM)` 에 ffmpeg 합성 4종을 추가했습니다 — `⚡ 업비트 하우스 (124 BPM · 신남·에너지)` · `🌴 트로피컬 릴스 (112 BPM · 청량·여름)` · `🎬 시네마틱 앰비언트 (85 BPM · 웅장·감성)` · `🎸 어쿠스틱 칠 (96 BPM · 편안·카페)`. 모두 36초 wav 로 자동 생성·캐시되며, `GET /api/settings` 의 `bgm_presets` 로 BPM·무드 메타를 내려줍니다(`app/config.py`, `app/tts_engine.py`).
   - **사용자 BGM 업로드 BPM 자동 추정** (`app/audio_analysis.py`): ffmpeg 로 모노 PCM(22.05kHz)을 추출한 뒤 순수 Python 표준 라이브러리만으로 20ms 프레임 에너지 엔벨로프 → 양의 차분(온셋 강도) → BPM 후보(60~180)별 **자기상관**을 계산해 120 BPM 중심 옥타브 사전분포로 추정합니다(numpy 없음). 완성본실에서 **🥁 BPM 수동 보정** 입력과 `↺ 자동 추정값` 되돌리기를 지원합니다(`PATCH /api/projects/{pid}/bgm {bpm}`, `bpm:0` → 자동값 복귀).
   - **비트 맞춤(Snap to Beat)** (영상실): BGM 의 BPM 기준 **2박 / 4박(1마디) 경계**에 각 컷 전환 시작 시각을 맞춰 타임라인을 계산합니다. 켜고 끄거나 간격을 바꾸면 기존 음성 타임라인을 오래된 상태(`tts.stale`)로 표시해 대본실에서 [음성·자막 생성]을 다시 실행하면 스냅된 타임라인·음성·자막이 한 번에 반영됩니다(`app/tts_engine.py`, `PATCH /api/projects/{pid}/video/options`).
   - **전환 SFX 4종 + 없음**: `whoosh`(기본) · `pop` · `ding` · `click` · `none` 을 ffmpeg 로 합성·캐시하고 컷 전환마다 -22dB 로 믹싱합니다. 완성본실에서 종류를 고릅니다(`sfx_kind`).
   - **업로드 동영상 클립 원본 현장음 유지**: 기존 `-an` 제거 대신 프로젝트 설정 `클립 원음 유지`(영상실) 또는 컷별 `클립 원음`(사진방: 프로젝트 설정 따름/원음 유지/원음 제거)을 켜면 클립 오디오를 **-10dB 덕킹**해 BGM·내레이션과 믹싱합니다. 배속·슬로우는 피치를 유지하는 atempo 체인으로 처리합니다. 클립 최대 원본 사용 구간도 3.5초 → **최대 8초(컷 길이·속도에 맞춤)** 로 완화했습니다.
2. **단어별 카라오케 ASS 자막 · 자막 스타일 4종 · 정보 그래픽 템플릿 5종**
   - **단어별 카라오케**: ASS `\k` 태그로 단어(한국어·영어) 또는 글자(일본어)별로 시간을 배분해, 현재 읽히는 단어부터 흰색 → 노랑/코랄로 색반전됩니다. 대본실에서 토글로 켜고 끄며, 스타일·카라오케 변경은 TTS 재합성 없이 ASS만 즉시 다시 씁니다(`app/subtitles.py`, `tts_engine.rewrite_subtitles`).
   - **자막 스타일 프리셋 4종**: `💛 트래블노트 노랑강조`(기본) · `💜 네온 글로우`(시안 외곽선 + 핑크 글로우) · `🧊 글래스 박스`(반투명 화이트 글래스 + 네이비 글씨) · `⚪ 미니멀 클린`(박스 없는 얇은 외곽선 + 코랄 강조).
   - **정보 그래픽 오버레이 5종** (`app/overlays.py` Pillow PNG → 최종 합성 오버레이): `💸 가격 스탬프(정가→특가)` · `✅ 3가지 체크리스트` · `⭐ 별점 배지` · `📍 위치 공개 카드` · `⚠️ 예약 전 팁 배지`. 대본실·영상실의 패널에서 문구와 대상을 고릅니다 — **전체 구간** 또는 **특정 컷**. 같은 시간대에 겹치는 그래픽은 세로로 자동 쌓아 서로 가리지 않게 배치합니다(`PUT /api/projects/{pid}/graphics`).
3. **화질 보강 · 클립 속도 · 다국어(EN/JA) · 포맷 템플릿 · 커버+메타 ZIP**
   - **사진 화질 보강**: 저해상도 사진용 ffmpeg `hqdn3d` + 강한 `unsharp` 를 컷별(✨ 화질 보강 토글) 또는 [✨ 전체 사진 화질 보강]으로 켭니다.
   - **동영상 클립 속도 조절**: 컷별 `0.5× 슬로우 ~ 2.0× 배속`(0.5·0.75·1·1.25·1.5·2×)으로 렌더링합니다.
   - **다국어 KO / EN / JA**: 대본실·영상실에서 언어를 고르면 해당 언어로 대본(무료 템플릿 + OpenAI/Gemini 프롬프트) · 자막 · Edge-TTS 음성(`ko-KR-SunHiNeural` 등 / `en-US-AriaNeural`·`en-US-GuyNeural`·`en-US-JennyNeural` / `ja-JP-NanamiNeural`·`ja-JP-KeitaNeural`)을 다시 만듭니다. 언어를 바꾸면 TTS 목소리도 그 언어 기본 목소리로 자동 전환됩니다.
   - **포맷 템플릿 4종**: `🤫 호기심 갭`(기본) · `🎯 위치/가격 맞히기(댓글 유도)` · `3️⃣ 이 3가지만 보세요(리스트형)` · `🧾 체크인 전후/예약 팁`.
   - **커버 썸네일 PNG + 업로드 패키지 ZIP**: 최종 합성 때 오프닝 훅이 보이는 시점에서 1080×1920 `cover.png` 를 자동 추출하고, 완성본실의 **🖼️ 썸네일 PNG 저장**(`GET /api/projects/{pid}/final/cover`) · **📦 업로드 패키지 ZIP**(`GET /api/projects/{pid}/final/package` — 완성 MP4 + `cover.png` + `metadata.txt`: 오프닝 훅·대본·해시태그·플랫폼별 캡션·적용 옵션)을 내려줍니다.
   - 정적 자산 캐시 버스팅 `?v=1.6.0`, 우측 상단 버전 배지 `v1.6.0`, `app.__version__ = "1.6.0"`, 테스트 `tests/test_v160.py`(26개 단위 테스트, `python -m unittest discover -s tests -v`).

---

## 🕘 v1.5.0 — 🔥 @travel___note 트래블노트 스타일 업그레이드 (2단 훅 배너 · 노란 키워드 자막 · 1.4초 숏컷 템포)

1. **대본 엔진 전면 개편 — "숙소 소개문" 폐기 → "바이럴 궁금증 후킹형"** (`app/script_engine.py`)
   - 무료 템플릿과 OpenAI/Gemini 프롬프트(일반 대본 + 동영상·Flow 프레임 비전 대본 모두)를 @travel___note 고조회수 숙소 릴스 벤치마킹 톤으로 교체했습니다: 비유(`한국의 삿포로 여기!`) · 반전 가격(`6명에 1박 10만원..??`) · 단정(`여기가면 됨!!`) · 체감 구어체(`문 열면 바로 바다`, `이 가격에 온수풀까지 실화?`).
   - 브로셔 문체(`~가 있습니다`, `~를 즐길 수 있습니다`, `~에 위치한`, `~제공합니다` 등)와 숙소명·지역 노출을 프롬프트에서 금지하고, LLM 출력에서도 자동으로 걷어냅니다(`이 숙소`/`여기`로 치환).
   - 1컷당 **10~18자 임팩트 구어체** 한 줄을 강제하고, 핵심 숫자·키워드를 `**강조**` 마크업으로 감싸 자막에서 노란색으로 표시합니다(TTS는 마크업을 벗겨 읽음).
   - **2단 훅 배너 카피**: `hook_title`(15자 이내 메인, 노랑/흰 대비) + `hook_sub`(18자 이내 서브 알약 박스, 예: `1박 이 가격 실화..??`)를 함께 생성하고 대본실에서 직접 수정할 수 있습니다.
   - **엔딩 댓글·저장 유도 CTA 프리셋** 탑재: `어디인지 궁금하면 댓글에 '숙소' 남겨주세요` · `저장해두고 다음 여행 때 바로 가기` · `댓글에 '숙소' 남기고 저장해두고 주말에 바로 가기` (`GET /api/settings`의 `viral.ending_ctas`).
2. **2단 대비 오프닝 훅 배너** (`app/overlays.py`) — 노란색(`#FFE600`) 1줄 + 흰색 2줄 굵은 메인 타이포(굵은 검정 외곽선·그림자) 아래 **흰색 알약 박스 + 검정 굵은 서브 카피**, 0.0~2.8초 상단 세이프존(y 220~420px) 배치.
3. **노란 키워드 강조 자막** (`app/subtitles.py`) — `**강조**` 구간과 숫자·키워드(`만원`, `실화`, `무료`, `프라이빗`, `온수풀`, `오션뷰`, `인피니티`, `자쿠지`, `온천`, `독채`, `가성비` 등)를 ASS 노란색(`&H00E6FF&`)으로 자동 강조하고 외곽선을 6px로 굵게 만듭니다. SRT·TTS·미리보기에는 평문을 사용합니다.
4. **트래블노트 숏컷 템포 + 오프닝 줌 펀치** (`app/composer.py`, `app/video_engine.py`, `app/tts_engine.py`)
   - 컷 리듬 프리셋 **`🔥 트래블노트 숏컷 (1.4초 빠른 컷)`** 추가 및 기본값(`DEFAULT_PACING = "travelnote_shortcut"`) 설정: 기본 패턴 1컷 1.4초 → 본문 1.6초 → 마지막 1.9초, 화면-자막 동기화 시 컷 최소 1.25초·꼬리 여유 0.05초로 바짝 당깁니다.
   - 첫 컷 시작 시 약 0.5초에 걸쳐 풀리는 **오프닝 줌 펀치**(`+0.14*exp(-on/7)`)를 적용합니다(`video_engine.render_clip(..., punch=True)`).
5. **대본실 UI** (`static/`) — **오프닝 서브 훅 카피 입력란**(18자 카운터) · **2단 훅 배너 미리보기 + 바이럴 톤 체크**(브로셔 문체 0건, 숙소명·지역 노출 없음, 10~18자 구어체 비율, 노란 강조 키워드, 엔딩 댓글·저장 CTA) 추가. 정적 자산 캐시 버스팅 `?v=1.5.0`, `app.__version__ = "1.5.0"`.

---

## 🕘 v1.4.0 — 드래그 순서 변경 · 리뷰 소구점 · Google Flow 연동 · 대본 버튼 복구

1. **사진·동영상 드래그 앤 드롭 순서 변경 (분석실 + 사진방)**
   - 분석실 **분석 결과 썸네일 그리드**와 사진방 **사진 카드 그리드** 모두에서 카드를 마우스로 끌어다 놓아 순서를 바꿀 수 있습니다(`draggable="true"`, `dragstart`/`dragover`/`drop`, `⠿` 드래그 핸들).
   - 순서를 바꾸면 즉시 `POST /api/projects/{pid}/photos/reorder` (`{"photo_ids": [...]}`)로 서버에 저장되고 `order` 순번이 1..N으로 갱신됩니다. 음성 생성 후 순서가 바뀌면 기존 타임라인은 오래된 상태(`tts.stale`)로 표시됩니다.
2. **분석실 리뷰·소구점 자동 추출 & AI 비전 사진 분류**
   - 숙소 URL 분석 시 `og:description`, JSON-LD `description`/`review`/`aggregateRating`, 본문의 리뷰·후기·특징 문구를 `review_snippets`로 수집합니다.
   - 설정에 OpenAI 또는 Gemini 키가 있으면 리뷰·소개를 요약해 `memo`(숙소 특징 메모)에 **핵심 소구점 3~5줄**을 자동으로 채웁니다. 키가 없으면 HTML에서 추출한 특징·리뷰 문구를 깔끔하게 조합(`• ...`)해 채웁니다. 사용자가 직접 쓴 메모는 덮어쓰지 않습니다.
   - OpenAI/Gemini **비전 API**로 수집·업로드된 사진을 한 번에 분석해 `category`(`water`/`room`/`signature`/`other` → `tag` 물/객실/시그니처/기타), `scene_type`, `caption_hint`를 실제 사진 내용에 맞게 분류합니다. **키가 없을 때는 3-2-2로 억지 배정하지 않고**, URL·파일명에 명확한 단서가 있을 때만 분류하며 나머지는 `기타`(미분류)로 둡니다.
3. **Google Flow(Veo) 프롬프트 자동 생성 + 결과 동영상(.mp4) 컷별 연결**
   - 사진방 카드와 영상실 컷 카드에 **`✨ Flow 프롬프트 생성`** · **`📋 프롬프트 복사`** · **`🎬 Flow 영상 연결 (.mp4)`** 버튼이 추가됐고, 상단에 **`✨ 전체 컷 Google Flow 프롬프트 일괄 생성`** 버튼이 있습니다.
   - OpenAI GPT / Gemini(`gemini-3.5-flash-lite` 폴백 포함) 비전 API가 해당 컷 이미지를 보고 **Google Flow Image-to-Video 에 바로 붙여넣는 영문 모션 프롬프트**(피사체 움직임, 물결·빛·커튼·김 움직임, 시네마틱 카메라 무빙, 9:16 세로 구도)를 만들어 컷(`flow_prompt`)에 저장합니다. 키가 없으면 `scene_type`·`caption_hint` 기반 기본 영문 프롬프트와 키 연결 안내를 함께 보여 줍니다.
   - `POST /api/projects/{pid}/photos/{photo_id}/attach-video`로 Flow에서 받은 `.mp4`/`.mov`를 올리면 해당 컷에 `flow_video_path`가 연결됩니다(원본 사진 보존). `video_engine.render_clip`·`composer`가 그 실제 Flow 영상을 **9:16 1080×1920 세로 크롭·트리밍**해 최종 영상에 이어 붙입니다(`GET`은 프로젝트 응답에 `flow_video_url`로 노출, `DELETE`로 연결 해제).
4. **대본실 GPT / Gemini / 무료 버튼 명시적 복구 + 동영상 장면 기반 자막 생성**
   - 대본실 상단에 **`🤖 OpenAI GPT로 대본 생성`** · **`✨ Gemini로 대본 생성`** · **`📝 무료 공식으로 생성`** 버튼 3개가 항상 한눈에 보이게 배치됐습니다(키 미설정 시 🔒 표시, 누르면 설정 안내).
   - `script_engine.py` LLM 대본 생성 시 동영상 클립·Flow 영상 연결 컷은 썸네일뿐 아니라 **그 동영상의 앞/중간 프레임 2장**을 ffmpeg로 추출해 비전 API에 함께 전달함으로써 실제 움직이는 장면에 맞는 자막·대본을 생성합니다.
   - 정적 자산 캐시 버스팅 `?v=1.4.0`, `app.__version__ = "1.4.0"`, 신규 모듈 `app/flow_helper.py`.

---

## 🕘 v1.3.0 — Gemini 3.5 수정 · 빈 화면 시작 · 영상 퀄리티 부스터

1. **Gemini API 404 오류 해결** — Google AI Studio 신규 키에서 `gemini-2.5-flash`가 HTTP 404(`is no longer available to new users. Please update your code to use models/gemini-3.5-flash-lite`)를 반환하던 문제를 고쳤습니다. 기본 `gemini_model`을 **`gemini-3.5-flash-lite`** 로 변경하고, 설정 모달의 모델 placeholder·안내를 업데이트했습니다. `script_engine.py` 는 설정 모델이 HTTP 404를 반환하면 **`gemini-3.5-flash-lite` → `gemini-2.5-flash` → `gemini-2.0-flash`** 후보를 순서대로 자동 폴백 재시도합니다(응답의 `model` 필드에 실제 사용한 모델 기록).
2. **초기 화면을 깨끗한 빈 분석실로** — 앱을 열면 마지막 프로젝트를 자동 복원하거나 큰 샘플 배너를 띄우지 않고, **숙소 URL 입력 · 숙소 특징 메모 · 사진/동영상 드래그앤드롭 업로드**가 바로 가능한 빈 분석실에서 시작합니다. 기존 프로젝트는 우측 상단 **🗂️ 완성 보관함**에서 언제든 열고, 샘플 데모는 보관함 안의 작은 **✨ 샘플 데모** 버튼으로만 최소화했습니다. 분석실·사진방에는 **“💡 추천 공식: 물·수영장 3장 → 객실 2장 → 시그니처(뷰·조식·외관) 2장 (총 7~9컷)”** 글자 가이드만 깔끔하게 남겼습니다.
3. **사진 삭제 `Not Found` 방지 & `run.bat` 포트 충돌 방지** — `DELETE /api/projects/{pid}/photos/{photo_id}` 라우트를 재확인하고, 정적 자산 캐시 버스팅을 `styles.css?v=1.3.0` · `app.js?v=1.3.0` 으로 올렸습니다. `run.bat` 은 PowerShell(`GetActiveTcpListeners`)로 점유 중인 포트를 확인해 **8000 → 8001 → 8002…** 중 빈 포트를 자동 선택해 서버를 띄우고 브라우저를 엽니다(직접 `set PORT=9000` 한 경우 그 값을 그대로 사용).
4. **무료 영상 퀄리티 부스터** (완성본실 체크박스 기본 ON)
   - **카메라 무빙 `핸드헬드 워크`**: 미세한 손떨림(고주파 사인 흔들림) + 부드러운 전진감(천천히 당기는 줌)으로 걷고 있는 듯한 핸드헬드 샷을 만듭니다.
   - **분위기 효과 `글로우/햇살 빛번짐`**: 밝은 부분을 크게 블러해 screen 블렌딩하는 따뜻한 햇살 번짐(글로우) 효과.
   - **상단 진행 바(Progress Bar)**: 화면 맨 위(`y=0`, 높이 `6px`)에 영상 진행률만큼 차오르는 **코랄색(`#ff6b4a`) 프로그레스 바** — 100만 뷰 릴스 스타일(ffmpeg color 소스 + geq 알파 마스크, 어두운 트랙 포함).
   - **컷 전환 효과음(Soft Whoosh SFX)**: `tts_engine.ensure_whoosh_sfx()` 가 ffmpeg로 아주 은은한 0.25초 우쉬음을 `data/cache/sfx/whoosh.wav` 에 생성·캐시하고, 완성본실에서 컷이 바뀔 때마다 음성과 겹치지 않게 낮은 볼륨(**-22dB**)으로 믹싱합니다.

---

## 🕘 v1.2.0 — 화면-자막 1:1 동기화 · 사진 삭제 · 클립 혼합 업그레이드

1. **분석실 사진 바로 삭제** — 분석 결과 카드의 각 사진·동영상 우측 상단 **✕** 버튼을 누르면 `DELETE /api/projects/{id}/photos/{photo_id}` 로 즉시 제거·저장됩니다(원본 파일·연결 클립·대본 `photo_id` 연결까지 정리).
2. **사진 + 실제 짧은 동영상 클립 혼합 업로드** — 분석실·사진방 파일 업로드가 이미지뿐 아니라 **.mp4 / .mov / .webm** 도 받습니다. 동영상은 ffmpeg 첫 프레임 썸네일을 추출해 사진방에 같이 표시되고, `video_engine.py` 가 Ken Burns 대신 **9:16 세로 크롭 · 최대 3.5초 구간 트림 · 배속/슬로우**로 컷 길이에 맞춰 합류시킵니다.
3. **화면-자막 1:1 동기화 & 숙소 특징 메모 100% 반영**
   - 각 사진/클립에 **장면 태그** (`야외 수영장` · `실내 온수풀` · `객실/침실` · `오션뷰/전망` · `자쿠지/스파` · `테라스/조식` · `외관/야경` · `기타`)와 **컷 한 줄 메모**(`caption_hint`, 예: “고래 타일 실내 온수풀”)를 사진방 카드에서 바로 입력합니다. 기본값은 파일명에서 명확한 단서가 있을 때만 추론하며, 엉뚱한 “오션뷰/조식” 단어를 억지로 붙이지 않습니다.
   - `script_engine.py` 무료 대본은 **선택한 컷 수·순서에 1:1로 맞춘 대본 라인**을 만듭니다(1번 컷=훅, 2~N-1번 컷=그 컷의 장면 태그·한 줄 메모 + **숙소 특징 메모 문구를 쪼개어 순서대로 배정**, 마지막 컷=CTA). 메모의 핵심 문구(예: “고래 벽화 실내 온수풀”, “평일 10만원대”, “루프탑 야경”)는 **본문 대본 라인에 그대로 100% 포함**됩니다.
   - OpenAI / Gemini 대본 엔진은 **선택한 각 컷 이미지를 비전(멀티모달) 입력으로 직접 전달**해 AI가 실제 사진을 보고 화면과 일치하는 대본을 씁니다. 설정 모달에 “💡 팁: Google AI Studio 무료 Gemini API 키만 넣어도 AI가 사진을 직접 보고 대본을 써줍니다” 안내가 추가됐습니다.
   - `tts_engine.py` + `composer.py` 가 **컷 타임라인**을 만듭니다: 각 컷의 대본 음성을 따로 합성해 **컷 길이 = max(1.8초, 그 컷 음성 길이 + 크로스페이드 + 0.15초)** 로 맞추고, 그 구간 안에 해당 컷 자막·음성을 배치합니다. 화면이 바뀌는 순간 그 화면의 자막·음성이 정확히 재생됩니다.
4. **무료 모드 설득력 강화**
   - 컷 전환이 `fade` 고정에서 **`zoomin` → `smoothup` → `wipeleft` → `fadewhite` → `circleopen` → `fade`** 리드미컬 순환으로 개선(전환이 실패하면 자동 `fade` 폴백).
   - 출력은 항상 **1080×1920 · lanczos 스케일 + 가벼운 `unsharp=5:5:0.5:5:5:0.0`** 선명한 화질로 유지합니다.
   - 컷 한 줄 메모가 있으면 그 컷이 보이는 동안 **좌상단 미니 포인트 태그(예: ● 실내 온수풀)** 를 표시합니다(완성본실에서 켜기/끄기 옵션).
   - **영상실 컷별 엔진 선택**: “💡 비용 절약 팁: 1~2번 오프닝 컷만 유료 AI 영상(Kling/Veo)으로 생성하고, 나머지 컷은 무료로 두면 비용은 1/4로 줄고 클릭률은 확 올라가요” — 컷마다 자동/무료/Veo/Kling/Runway 를 따로 지정해 섞어 생성할 수 있습니다.

---

## ✨ 주요 기능

### 🔥 100만 뷰 바이럴 공식 (인스타 릴스 · 틱톡 · 쇼츠)
인스타 릴스·틱톡 100만 조회수 이상 바이럴 여행·호텔 쇼츠 분석을 반영한 5가지 기능이 기본 탑재되어 있습니다.

1. **첫 2.5초 오프닝 후킹 타이틀 배너** — 영상 `0.0~2.6초` 동안 상단~중상단 세이프존(y≈250~380px)에 라운드 반투명 다크/포인트 박스 + 선명한 노란색/흰색 글씨 배너를 자동 삽입합니다. `대본실`에서 **오프닝 타이틀(15자 이내, 자동 생성 + 직접 수정 + 켜기/끄기 토글)**을 정할 수 있습니다.
2. **5가지 바이럴 훅 스타일 프리셋** — `🤫 호기심 갭` · `👀 POV 시점` · `💰 숫자·가성비` · `🌊 공감·감성` · `⚠️ 반전·주의`. 스타일을 누르면 오프닝 타이틀(15자 이내) · 3단계 대본 · 댓글/저장 CTA가 새로 생성되고, **인스타그램 릴스 / 틱톡 / 유튜브 쇼츠 업로드 캡션 + 핵심 해시태그 6~8개**가 함께 만들어져 원클릭 복사할 수 있습니다.
3. **바이럴 컷 템포 & 시네마틱 색감** — `사진방`/`영상실`에서 컷 리듬 프리셋(`🔥 바이럴 빠른 템포`: 첫 2컷 1.8초 → 중간 2.3초 → 마지막 2.5초, 음성 길이에 맞춰 중간 컷 자동 보정 / `🌿 감성 브이로그 템포`: 2.8~3.2초 균일 / `✍️ 직접 설정`)과 색감 프리셋(`기본`, `🌅 따뜻한 선셋`, `🌊 청량 오션`, `🎞️ 필름 무드`)을 고릅니다.
4. **무료 내장 BGM + -18dB 믹싱 + 내 BGM 업로드** — ffmpeg 필터(`anoisesrc` · `aevalsrc` · `lowpass` · `aecho` · `loudnorm`)로 무료 내장 BGM(`🌊 잔잔한 파도 앰비언트`, `🎹 몽환적 감성 패드 (Lo-fi)`)을 자동 생성·캐시합니다. `.mp3`/`.wav` 파일을 직접 올릴 수도 있고, 합성 시 TTS 음성 위에 BGM을 **-18dB**로 믹싱(`amix` + `volume` + 페이드아웃)합니다.
5. **릴스/틱톡 UI 세이프존 최적화** — 하단 자막을 세이프존 위(`MarginV 380`)로 올리고, `광고` 배지를 상단 UI를 피한 안전 여백(`x=W-w-44, y=96`)에 배치합니다. `완성본실`의 **📱 릴스/틱톡 UI 세이프존 미리보기** 토글로 영상 위에 우측 좋아요·댓글 아이콘과 하단 캡션 가이드라인을 겹쳐서 글자 가림 여부를 바로 확인할 수 있습니다.

---

### 1. 분석실 — 숙소 정보 모으기
- 숙소 URL을 넣으면 `httpx` + `BeautifulSoup` 으로 제목·소개·이미지(최대 9장)를 자동 추출합니다.
- 쿠팡 트래블 · 부킹닷컴 · 아고다처럼 **자동 접속(봇)을 차단하는 사이트**는 막힘을 친절하게 안내하고, 바로 옆의 **드래그앤드롭 다중 사진·동영상 클립 업로드 + 숙소 특징 메모** 입력으로 이어가게 해 줍니다(하이브리드 입력).
- 분석 결과 카드의 각 사진·동영상 우측 상단 **✕** 로 즉시 삭제할 수 있습니다.
- 앱을 열면 **빈 분석실**에서 바로 시작하고, 상단에는 “💡 추천 공식: 물·수영장 3장 → 객실 2장 → 시그니처(뷰·조식·외관) 2장 (총 7~9컷)” 글자 가이드만 보여 줍니다. 샘플 데모는 **🗂️ 완성 보관함 → ✨ 샘플 데모** 에서 체험할 수 있습니다.

### 2. 사진방 — 사진 고르기 & 컷 옵션
- 카드 그리드로 수집/업로드 사진과 동영상 클립을 보여 주고, **드래그** 또는 **순서 번호 입력**으로 정렬합니다.
- 체크박스로 **7~9장 선택** (추천 공식: `💧 물·수영장 3장 → 🛏 객실 2장 → ✨ 시그니처 2장`, 화면 상단에 실시간 카운트 표시).
- 컷마다 옵션:
  - **장면 태그**(`scene_type`) · **컷 한 줄 메모**(`caption_hint`, 예: “고래 타일 실내 온수풀”) — 대본·자막·포인트 태그에 그대로 반영
  - **카메라 무빙** `줌인` / `줌아웃` / `좌우패닝` / `드론상승` / `핸드헬드 워크` (동영상 클립엔 적용 안 됨)
  - **분위기 효과** `기본` / `온천 김·안개` / `반짝임` / `글로우/햇살 빛번짐`
  - **사람 넣기** 토글 — 무료 데모에서는 자연스러운 커플 실루엣 오버레이로 합성(유료 이미지 편집 API를 붙이면 자연스러운 인물 합성으로 교체되는 자리)
  - **이 컷 제외** · **컷 길이**(2.5 / 3.0 / 3.5초 — 최종 합성에선 화면-자막 1:1 동기화를 위해 그 컷 음성 길이에 맞춰 자동 계산)
- **컷 리듬 프리셋 · 시네마틱 색감 보정**을 사진방 상단에서 바로 고릅니다(영상실에서도 변경 가능).
- **[확정하고 영상·대본 만들기]** → 영상 클립과 대본이 자동으로 만들어지며 영상실로 이동합니다.

### 3. 영상실 — 사진 → 세로형 영상 클립
- **무료 기본 엔진**: `ffmpeg` Ken Burns 무빙으로 사진 1장을 1.8~6초(컷 리듬 프리셋) · 1080×1920 · 30fps MP4 클립으로 변환합니다. 동영상 클립은 **9:16 세로 크롭 · 최대 3.5초 원본 구간 · 배속/슬로우**로 처리합니다. (무빙: 줌인·줌아웃·좌우패닝·드론상승·**핸드헬드 워크** / 효과: 안개·김 텍스처 드리프트, 반짝임 스파클, **글로우·햇살 빛번짐**, 사람 실루엣 합성 / 색감: 선셋·오션·필름 무드)
- **컷별 엔진 선택**: 컷마다 자동(프로젝트 기본) / 무료 FFmpeg / Google Veo / Kling AI / Runway 를 따로 골라 섞어 생성합니다. 오프닝 1~2컷만 유료 AI로 올리는 비용 절약 팁 배너가 함께 표시됩니다.
- **어댑터 패턴**: 설정 화면이나 `.env` 에 키를 넣으면 **Google Veo / Kling AI / Runway** Image-to-Video API 를 실제로 호출합니다(`app/video_adapters.py`). 키가 없으면 해당 엔진은 🔒 로 표시됩니다.

### 4. 대본실 — 대본 · 한국어 TTS · 한 줄 자막
- **5가지 바이럴 훅 스타일**: `호기심 갭` · `POV 시점` · `숫자·가성비` · `공감·감성` · `반전·주의` — 스타일을 고르면 오프닝 타이틀(15자) · 3단계 대본 · CTA가 새로 생성됩니다.
- **오프닝 타이틀 배너** 입력란(15자, 자동 생성 + 수정 + 켜기/끄기 토글) — 최종 영상 0.0~2.6초에 자동 삽입됩니다.
- **플랫폼별 업로드 캡션**: 인스타그램 릴스 · 틱톡 · 유튜브 쇼츠 캡션과 핵심 해시태그 6~8개를 생성하고 원클릭으로 복사합니다.
- **무료 기본 대본(1컷=1줄)**: 선택한 컷 순서대로 `① 훅(1번 컷) → ② 각 컷의 장면 태그·컷 한 줄 메모 + 숙소 특징 메모 문구 → ③ 저장·댓글 유도 CTA(마지막 컷)`. 각 줄은 해당 컷 `photo_id` 와 연결되어 화면-자막이 1:1로 동기화됩니다.
- 문장별 **텍스트 박스에서 자유롭게 수정** 가능(자동 저장, 줄마다 “컷 N · 한 줄 메모” 배지 표시), 문장 추가·삭제·순서 변경·역할(훅/본문/CTA) 변경, 해시태그 편집.
- **OpenAI / Gemini API 키**를 넣으면 LLM 대본 생성으로 전환(JSON 출력 강제) — **선택한 각 컷 이미지를 비전 입력으로 직접 넘겨** 실제 사진과 일치하는 대본을 씁니다.
- **무료 한국어 TTS**: `edge-tts` — `선혜(여성)`, `인준(남성)`, `현수(남성, 다국어)` 선택.
  - 재생 속도 **기본 1.2x**(0.8~1.6 조절) → edge-tts `rate="+20%"`.
  - **문장 사이 묵음/쉼 구간 자동 제거**: 문장별로 합성해 앞뒤 묵음과 0.3초 넘는 긴 쉼을 `silenceremove` 로 걷어내고 짧은 간격(0.12초)으로 이어 붙입니다.
  - 문장마다 실제 길이를 재서 **컷 타임라인**(컷 길이 = max(1.8초, 그 컷 음성 길이 + 0.35 + 0.15초))과 정확한 자막 타이밍을 계산합니다.
- **한 줄 자막 자동 생성**: 문장을 쉼표·어절 경계에서 **한 줄 14~16자 내외**(기본 15자, 10~20자 조절)로 나눠 cue 를 만들고 **SRT · ASS** 파일로 저장합니다.
- Typecast · ElevenLabs API 키 입력 슬롯도 설정 화면에 준비되어 있습니다(ElevenLabs는 기본 voice id로 동작, Typecast는 슬롯만).

### 5. 완성본실 & 완성 보관함
- `ffmpeg` 로 클립들을 **리드미컬 전환(zoomin · smoothup · wipeleft · fadewhite · circleopen · fade)** 으로 잇고 + TTS 오디오(+ **BGM -18dB 믹싱·페이드아웃** + 컷 전환마다 **Soft Whoosh -22dB**) + **오프닝 훅 타이틀 배너(0.0~2.6초)** + **한 줄 자막 번인**(libass, `MarginV 380` — 릴스/틱톡 하단 UI 세이프존 위) + **컷 포인트 태그**(좌상단 미니 배지, 옵션) + **우측 상단 `광고` 배지**(`x=W-w-44, y=96` — 상단 UI 회피) + **상단 코랄 진행 바**(`y=0`, 6px, 옵션) → **1080×1920 H.264 MP4**.
- **합성 옵션 체크박스**: 한 줄 자막 번인 · 우측 상단 광고 표시 · 컷 포인트 태그 · **상단 진행 바(기본 ON)** · **컷 전환 효과음(기본 ON)** 을 각각 켜고 끌 수 있습니다.
- **BGM 선택**: `없음(음성만)` / `🌊 잔잔한 파도 앰비언트` / `🎹 몽환적 감성 패드 (Lo-fi)` / `🎵 내 BGM 업로드 (.mp3 · .wav)`. 내장 BGM은 ffmpeg 필터로 자동 생성해 `data/cache/bgm/`에 캐시합니다.
- **📱 릴스/틱톡 UI 세이프존 미리보기** 토글로 영상 위에 좋아요·댓글 아이콘과 하단 캡션 가이드라인을 겹쳐 확인합니다.
- **화면-자막 1:1 동기화**: TTS 단계의 컷 타임라인대로 클립을 다시 렌더링하고 xfade 오프셋·자막·음성·태그를 같은 시각 기준으로 배치합니다. 선택한 컷이 음성 생성 이후 바뀌면 대본실에서 [음성·자막 생성]을 다시 실행하라고 안내합니다.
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

그다음 pip 업그레이드 → `requirements.txt` 패키지 설치 → 서버 실행(2초 뒤 브라우저 자동 열림) 순으로 진행됩니다. 처음 한 번만 내려받고, 다음 실행부터는 바로 시작됩니다. `run.bat` 은 실행 시 **8000 포트가 이미 사용 중이면 PowerShell로 빈 포트(8001 → 8002…)를 자동 선택**해 그 주소로 브라우저를 엽니다(구버전 서버에 붙어 `Not Found`가 뜨는 문제 방지).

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
| 대본 | Google Gemini | `gemini` / `GEMINI_API_KEY` | Google AI Studio | `generateContent` (JSON MIME), 기본 `gemini-3.5-flash-lite` (404 시 자동 폴백) |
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
│  ├─ script_engine.py    # 4단계: 백코치 공식 템플릿 + OpenAI/Gemini (동영상 앞/중간 프레임 비전 입력)
│  ├─ flow_helper.py      # v1.4.0: Google Flow(Veo) 프롬프트 생성 + 비전 분류·리뷰 요약 공용 LLM 호출
│  ├─ tts_engine.py       # 4단계: edge-tts 문장별 합성 · silenceremove · cue 타이밍
│  ├─ subtitles.py        # 한 줄 자막 분할 · SRT/ASS 작성 · 컷 포인트 태그 ASS
│  ├─ composer.py         # 5단계: 리드미컬 xfade + 동기화 타임라인 + ASS 자막/태그 + 광고 배지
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
flow/               v1.4.0 Google Flow 결과 동영상 연결 파일 + 썸네일
audio/voice.wav     TTS 합성 음성 (44.1kHz) · voice_preview.mp3
subs/subtitles.srt  · subtitles.ass   한 줄 자막 파일
output/final.mp4    최종 완성본 · badge_ad.png(광고 배지) · hook_banner.png(오프닝 훅 배너)
fonts/              ASS 자막 번인용 폰트 복사본
```
무료 내장 BGM 캐시: `data/cache/bgm/wave.wav` · `lofi.wav` (ffmpeg 자동 생성) · 컷 전환 효과음 `data/cache/sfx/whoosh.wav`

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
| POST | `/api/projects/{id}/upload` | `multipart: files[], memo` 사진 + 동영상 클립(.mp4/.mov/.webm) 다중 업로드 |
| DELETE | `/api/projects/{id}/photos/{photo_id}` | 분석실·사진방 사진/동영상 클립 즉시 삭제(파일·연결 클립·대본 연결 정리) |
| PATCH | `/api/projects/{id}/photos` | 사진 순서·선택·태그·장면 태그(`scene_type`)·컷 한 줄 메모(`caption_hint`)·컷별 엔진(`clip_engine`)·무빙·효과·사람·제외·길이 저장 (+ 메모) |
| POST | `/api/projects/{id}/photos/reorder` | `{photo_ids: [...]}` 드래그로 바뀐 사진·동영상 순서를 즉시 저장(`order` 1..N 갱신) |
| POST | `/api/projects/{id}/photos/{photo_id}/flow-prompt` | 컷 1개 Google Flow(Veo) 영문 모션 프롬프트 생성(`flow_prompt`, 키 없으면 기본 템플릿 + 안내) |
| POST | `/api/projects/{id}/flow-prompts` | `{photo_ids?: [...]}` 전체(또는 선택) 컷 Google Flow 프롬프트 일괄 생성 |
| POST | `/api/projects/{id}/photos/{photo_id}/attach-video` | `multipart: file` Google Flow 결과 동영상(.mp4/.mov/.webm)을 해당 컷에 연결(`flow_video_path`, 원본 사진 보존) |
| DELETE | `/api/projects/{id}/photos/{photo_id}/attach-video` | 해당 컷의 Flow 영상 연결 해제 |
| POST | `/api/projects/{id}/photos/confirm` | 선택 검증(최대 9컷, 최소 3컷) 후 영상 단계로 |
| POST | `/api/projects/{id}/video/generate` | `{provider}` 무료 클립 생성 / 유료 어댑터 호출 |
| POST | `/api/projects/{id}/script/generate` | `{provider, hook_style?}` 대본·훅 타이틀·플랫폼 캡션 생성(free/openai/gemini) |
| POST | `/api/projects/{id}/script/update` | 대본·해시태그·오프닝 타이틀(`hook_title`, `hook_title_enabled`)·TTS 옵션 저장 |
| PATCH | `/api/projects/{id}/video/options` | `{pacing, color_grade}` 컷 리듬 프리셋 · 시네마틱 색감 저장 |
| PATCH | `/api/projects/{id}/bgm` | `{kind}` 배경음악 선택 (`none`/`wave`/`lofi`/`custom`) |
| POST | `/api/projects/{id}/bgm/upload` | `multipart: file` 사용자 BGM 업로드 (.mp3 · .wav) |
| GET | `/api/bgm/preview/{kind}` | 무료 내장 BGM(`wave`/`lofi`) 자동 생성·미리듣기 |
| POST | `/api/projects/{id}/audio/generate` | edge-tts 음성 + 한 줄 자막 cue/SRT/ASS 생성 |
| GET | `/api/projects/{id}/subs/srt\|ass` | 자막 파일 다운로드 |
| POST | `/api/projects/{id}/final/compose` | `{burn_subtitles, show_ad, show_hint_tags, show_progress, show_whoosh}` 최종 합성(화면-자막 1:1 동기화 타임라인 사용) |
| GET | `/api/projects/{id}/final/download` | 완성 MP4 다운로드 |
| GET | `/media/{id}/...` | 프로젝트 미디어(사진·클립·음성·영상) 정적 서빙 |

---

## 🩺 문제 해결

- **"ffmpeg 없음" 칩이 보여요** → `pip install -r requirements.txt` 를 다시 실행하세요(`imageio-ffmpeg` 설치). 또는 시스템 ffmpeg 설치 후 `.env` 에 `TSS_FFMPEG=C:\ffmpeg\bin\ffmpeg.exe` 처럼 지정.
- **URL 분석이 "자동 수집이 막혔어요"로 나와요** → 쿠팡 트래블·부킹닷컴·아고다 등은 봇을 차단합니다. 정상 동작이며, 아래 사진 드래그앤드롭 업로드 + 숙소 특징 메모로 바로 이어가면 됩니다.
- **"Edge-TTS 합성 실패"** → 인터넷 연결을 확인하세요(edge-tts는 Microsoft 음성 서비스에 접속). 잠시 후 다시 시도해도 됩니다.
- **자막 글자가 네모(□)로 보여요** → `assets/fonts/NotoSansKR-Bold.otf` 파일이 있는지 확인하세요. (없으면 OS 기본 한글 폰트로 대체 시도)
- **최종 합성이 느려요** → 1080×1920 30fps x264 인코딩이라 7~8컷 기준 대략 40~60초 걸립니다(4코어 기준).
- **`gemini-2.5-flash` 에서 HTTP 404가 나요** → 신규 Google AI Studio 키는 구 모델을 막아 두었습니다. 기본값 `gemini-3.5-flash-lite` 를 쓰거나, 자동 폴백(3.5-flash-lite → 2.5-flash → 2.0-flash)이 동작하도록 업데이트된 v1.3.0 이상을 사용하세요.
- **브라우저에 `Not Found`가 떠요** → 8000 포트에 구버전 서버가 떠 있을 수 있습니다. `run.bat` 을 다시 실행하면 빈 포트(8001…)로 자동 전환되고, 페이지 캐시는 `?v=1.4.0` 버전 쿼리로 함께 갱신됩니다.
- **“선택한 컷(개수·순서)이 음성 생성 이후 바뀌었습니다”** → 사진 선택·순서를 바꾼 뒤에는 대본실에서 **[음성·자막 생성]** 을 다시 실행해 컷 타임라인을 새로 만들어 주세요.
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
