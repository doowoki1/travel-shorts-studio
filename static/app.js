/* AI 여행 쇼츠 스튜디오 — 프론트엔드 SPA (바닐라 JS) */
(() => {
  'use strict';

  const STAGES = [
    { id: 'analysis', n: 1, icon: '🔍', label: '분석실', desc: '숙소 정보 모으기' },
    { id: 'photos', n: 2, icon: '🖼️', label: '사진방', desc: '사진 고르고 옵션 정하기' },
    { id: 'video', n: 3, icon: '🎞️', label: '영상실', desc: '세로형 클립 만들기' },
    { id: 'script', n: 4, icon: '🎙️', label: '대본실', desc: '대본 · 음성 · 자막' },
    { id: 'final', n: 5, icon: '🎬', label: '완성본실', desc: '최종 합성 · 다운로드' },
  ];
  const CAMERAS = { zoom_in: '줌인', zoom_out: '줌아웃', pan_lr: '좌우패닝', drone_up: '드론상승', handheld_walk: '핸드헬드 워크' };
  const EFFECTS = { none: '기본', mist: '온천 김/안개', sparkle: '반짝임', glow: '글로우/햇살 빛번짐' };
  const TAGS = ['물', '객실', '시그니처', '기타'];
  // v1.2.0 컷 장면 태그 · 컷별 영상 엔진 · 동영상 클립 업로드
  const SCENE_TYPES = ['야외 수영장', '실내 온수풀', '객실/침실', '오션뷰/전망', '자쿠지/스파', '테라스/조식', '외관/야경', '기타'];
  const CLIP_ENGINE_OPTIONS = [
    ['', '자동 (프로젝트 기본 엔진)'],
    ['free', '무료 FFmpeg (Ken Burns·세로 크롭)'],
    ['veo', 'Google Veo (유료 AI)'],
    ['kling', 'Kling AI (유료 AI)'],
    ['runway', 'Runway (유료 AI)'],
  ];
  const VIDEO_ACCEPT = '.mp4,.mov,.webm,video/mp4,video/quicktime,video/webm';
  const isVideoFile = (f) => /\.(mp4|mov|webm)$/i.test(f.name || '') || /^video\/(mp4|quicktime|webm)$/i.test(f.type || '');
  const isVideoPhoto = (ph) => ph && ph.kind === 'video';
  const isFlowVideo = (ph) => Boolean(ph && ph.flow_video_url);
  const TYPE_LABELS = { hook: '① 훅', body: '② 본문', cta: '③ CTA' };
  const STAGE_LABELS = Object.fromEntries(STAGES.map((s) => [s.id, s.label]));

  // 서버 /api/settings 가 내려주기 전에 쓰는 기본값 (바이럴 공식 프리셋)
  const DEFAULT_HOOK_STYLES = [
    { id: 'curiosity', label: '호기심 갭', icon: '🤫', desc: "'한국의 삿포로'·'여기 어디게?' 같은 비유와 궁금증으로 숙소명·위치를 끝까지 숨깁니다", examples: ['한국의 삿포로 여기!', '객실마다 가족탕이..??'] },
    { id: 'pov', label: 'POV 시점', icon: '👀', desc: "'문 열면 바로 바다'처럼 보는 사람을 그 순간에 데려다 놓는 1인칭 체감 훅", examples: ['POV: 문 열자마자 바다가 펼쳐질 때'] },
    { id: 'number', label: '숫자·가성비', icon: '💰', desc: "'6명에 1박 10만원..??' 반전 가격 숫자로 '어디지?!' 궁금증을 만듭니다", examples: ['6명에 1박 10만원..??'] },
    { id: 'emotion', label: '공감·감성', icon: '🌊', desc: "'아무도 몰랐으면 하는 곳' 같은 감정·공감 구어체로 저장과 공유를 부릅니다", examples: ['아무도 몰랐으면 하는 곳'] },
    { id: 'twist', label: '반전·주의', icon: '⚠️', desc: "'이 조건 모르면 손해..!!' 반전·주의 문구로 예약 전 확인 욕구를 자극합니다", examples: ['예약 전에 꼭 보세요'] },
  ];
  const DEFAULT_PACINGS = [
    { id: 'travelnote_shortcut', label: '🔥 트래블노트 숏컷 (1.4초 빠른 컷)', desc: '1컷 1.4초 기본 + 오프닝 줌 펀치 → 본문 1.4~2.0초 빠른 컷 (대사 길이에 맞춰 자동 동기화 · 추천 기본값)' },
    { id: 'viral_fast', label: '🔥 바이럴 빠른 템포', desc: '첫 2컷 1.8초 → 중간 2.3초 → 마지막 2.5초' },
    { id: 'vlog_calm', label: '🌿 감성 브이로그 템포', desc: '2.8~3.2초 균일한 여유로운 컷' },
    { id: 'custom', label: '✍️ 직접 설정 (컷별 길이)', desc: '사진 카드에서 정한 컷 길이(2.5~3.5초)를 그대로 사용' },
  ];
  const DEFAULT_GRADES = [
    { id: 'none', label: '기본(원본)', desc: '색감 보정 없음' },
    { id: 'sunset', label: '🌅 따뜻한 선셋', desc: '따뜻한 골든아워 톤 — 노을·바다 사진에 잘 어울려요' },
    { id: 'ocean', label: '🌊 청량 오션', desc: '맑고 시원한 블루 톤 — 수영장·오션뷰에 잘 어울려요' },
    { id: 'film', label: '🎞️ 필름 무드', desc: '살짝 낮은 채도 + 비네팅으로 영화 같은 분위기' },
  ];
  const DEFAULT_BGM_PRESETS = [
    { id: 'none', label: '없음 (음성만)', desc: 'TTS 음성만 재생합니다.', bpm: 0, mood: '', builtin: false },
    { id: 'wave', label: '🌊 잔잔한 파도 앰비언트', desc: '핑크노이즈 + 저역 LFO 파도 리듬 (무료 생성·캐시)', bpm: 0, mood: '잔잔·힐링', builtin: true },
    { id: 'lofi', label: '🎹 몽환적 감성 패드 (Lo-fi)', desc: '따뜻한 코드 사인파 패드 + 로우패스 (무료 생성·캐시)', bpm: 80, mood: '몽환·감성', builtin: true },
    { id: 'house124', label: '⚡ 업비트 하우스 (124 BPM)', desc: '4박 쿵쿵 킥 + 오프비트 하이햇 + 베이스 + 코드 스탭 (무료 생성·캐시)', bpm: 124, mood: '신남·에너지', builtin: true },
    { id: 'tropical112', label: '🌴 트로피컬 릴스 (112 BPM)', desc: '트로피컬 코드 플럭 + 셰이커 + 부드러운 킥 (무료 생성·캐시)', bpm: 112, mood: '청량·여름', builtin: true },
    { id: 'cinematic85', label: '🎬 시네마틱 앰비언트 (85 BPM)', desc: '웅장한 저역 패드 + 느린 펄스 드럼 (무료 생성·캐시)', bpm: 85, mood: '웅장·감성', builtin: true },
    { id: 'acoustic96', label: '🎸 어쿠스틱 칠 (96 BPM)', desc: '따뜻한 어쿠스틱 코드 플럭 + 소프트 셰이커 (무료 생성·캐시)', bpm: 96, mood: '편안·카페', builtin: true },
  ];
  // v1.6.0 프리셋 기본값 (서버 /api/settings 로드 전 fallback)
  const DEFAULT_SUBTITLE_STYLES = [
    { id: 'travelnote', icon: '💛', label: '트래블노트 노랑강조', desc: '반투명 박스 + 노란 키워드 강조 (기본)' },
    { id: 'neon', icon: '💜', label: '네온 글로우', desc: '박스 없이 시안 외곽선 + 핑크 네온 글로우' },
    { id: 'glass', icon: '🧊', label: '글래스 박스', desc: '반투명 화이트 글래스 카드 + 진한 네이비 글씨' },
    { id: 'minimal', icon: '⚪', label: '미니멀 클린', desc: '박스 없이 깔끔한 흰 글씨 + 얇은 외곽선 · 코랄 강조' },
  ];
  const DEFAULT_LANGUAGES = [
    { id: 'ko', label: '한국어', flag: '🇰🇷', short: 'KO', default_voice: 'ko-KR-SunHiNeural', title_max: 15, sub_max: 18 },
    { id: 'en', label: '영어', flag: '🇺🇸', short: 'EN', default_voice: 'en-US-AriaNeural', title_max: 28, sub_max: 34 },
    { id: 'ja', label: '일본어', flag: '🇯🇵', short: 'JA', default_voice: 'ja-JP-NanamiNeural', title_max: 16, sub_max: 20 },
  ];
  const DEFAULT_FORMAT_TEMPLATES = [
    { id: 'curiosity_gap', icon: '🤫', label: '호기심 갭', desc: "숙소명·위치를 끝까지 숨기고 '어디게?' 궁금증으로 댓글을 유도합니다 (기본)" },
    { id: 'guess_location_price', icon: '🎯', label: '위치/가격 맞히기', desc: "'여기 어디일까?'·'1박 얼마일까?' 퀴즈처럼 맞히게 해 댓글을 부릅니다" },
    { id: 'three_things', icon: '3️⃣', label: '이 3가지만 보세요', desc: '핵심 포인트를 ① ② ③ 리스트로 정리해 저장·공유를 부릅니다' },
    { id: 'checkin_tips', icon: '🧾', label: '체크인 전후/예약 팁', desc: '체크인 전 꼭 알아야 할 예약·이용 팁 중심으로 안내합니다' },
  ];
  const DEFAULT_GRAPHIC_TEMPLATES = [
    { id: 'price_stamp', icon: '💸', label: '가격 스탬프', desc: '정가에 취소선 → 특가 스탬프', fields: [
      { key: 'original', label: '정가', default: '25만원', max: 14 }, { key: 'sale', label: '특가', default: '12만원', max: 14 }, { key: 'note', label: '보조 문구 (선택)', default: '', max: 24 }] },
    { id: 'checklist3', icon: '✅', label: '3가지 체크리스트', desc: '체크 포인트 3가지', fields: [
      { key: 'title', label: '제목', default: '체크포인트 3', max: 22 }, { key: 'item1', label: '항목 1', default: '실내 온수풀', max: 24 },
      { key: 'item2', label: '항목 2', default: '조식 포함', max: 24 }, { key: 'item3', label: '항목 3', default: '오션뷰 테라스', max: 24 }] },
    { id: 'rating_badge', icon: '⭐', label: '별점 배지', desc: '★ 별점과 리뷰 수', fields: [
      { key: 'score', label: '별점 (0~5)', default: '4.9', max: 4 }, { key: 'label', label: '라벨', default: '리뷰 2,300개', max: 24 }] },
    { id: 'location_card', icon: '📍', label: '위치 공개 카드', desc: '위치를 공개하는 밝은 카드', fields: [
      { key: 'place', label: '위치', default: '여수 돌산', max: 20 }, { key: 'detail', label: '상세 (선택)', default: '차로 5분 · 오션뷰', max: 28 }] },
    { id: 'prebooking_tip', icon: '⚠️', label: '예약 전 팁 배지', desc: '예약 전 확인할 팁 경고 배지', fields: [
      { key: 'title', label: '라벨', default: '예약 전 팁', max: 14 }, { key: 'text', label: '내용', default: '주말엔 조기 마감!', max: 28 }] },
  ];
  const DEFAULT_SFX_PRESETS = [
    { id: 'whoosh', label: '💨 우쉬 (기본)', desc: '0.25초 부드러운 바람 소리' },
    { id: 'pop', label: '🫧 팝', desc: '짧고 통통 튀는 팝' },
    { id: 'ding', label: '🔔 딩', desc: '맑은 벨 소리' },
    { id: 'click', label: '🖱️ 클릭', desc: '짧은 타격음' },
    { id: 'none', label: '🔇 없음', desc: '전환 효과음 없음' },
  ];

  const state = {
    health: null,
    settings: null,
    project: null,
    projects: [],
    stage: 'analysis',
    modal: null, // 'archive' | 'settings'
    settingsDraft: null,
    videoProvider: 'free',
    scriptProvider: 'free',
    finalOpts: { burn: true, ad: true, hint: true, progress: true, whoosh: true, sfx: null },
    safeZonePreview: localStorage.getItem('tss_safezone') === '1',
    graphicDraft: null,
    dragId: null,
    photoSaveTimer: null,
    scriptSaveTimer: null,
    initialized: false,
  };

  // v1.6.0 설정 프리셋 헬퍼
  const settingList = (key, fallback) => (state.settings && Array.isArray(state.settings[key]) && state.settings[key].length ? state.settings[key] : fallback);
  const subtitleStyles = () => settingList('subtitle_styles', DEFAULT_SUBTITLE_STYLES);
  const languages = () => settingList('languages', DEFAULT_LANGUAGES);
  const formatTemplates = () => settingList('format_templates', DEFAULT_FORMAT_TEMPLATES);
  const graphicTemplates = () => settingList('graphics_templates', DEFAULT_GRAPHIC_TEMPLATES);
  const sfxPresets = () => settingList('sfx_presets', DEFAULT_SFX_PRESETS);
  const langMeta = (id) => languages().find((l) => l.id === id) || languages()[0];
  const projLang = () => (state.project && state.project.script && state.project.script.language) || 'ko';

  // ---------------------------------------------------------------- utils
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function fmtClock(sec) {
    sec = Math.max(0, Number(sec) || 0);
    const m = Math.floor(sec / 60);
    const s = sec - m * 60;
    return `${m}:${s.toFixed(1).padStart(4, '0')}`;
  }
  function fmtDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  async function api(path, { method = 'GET', json, form } = {}) {
    const opts = { method, headers: {} };
    if (json !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(json);
    }
    if (form) opts.body = form;
    const res = await fetch(path, opts);
    let data = null;
    try { data = await res.json(); } catch (_) { /* ignore */ }
    if (!res.ok) {
      let msg = (data && (data.detail || data.message)) || `요청 실패 (${res.status})`;
      if (typeof msg !== 'string') msg = JSON.stringify(msg);
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // ---------------------------------------------------------------- busy / toast
  let busyCount = 0;
  function showBusy(text) {
    busyCount += 1;
    $('#overlay-text').textContent = text || '작업 중…';
    $('#overlay').classList.remove('hidden');
  }
  function hideBusy() {
    busyCount = Math.max(0, busyCount - 1);
    if (busyCount === 0) $('#overlay').classList.add('hidden');
  }
  async function withBusy(text, fn) {
    showBusy(text);
    try { return await fn(); } finally { hideBusy(); }
  }
  function toast(msg, type = 'info', ms = 4200) {
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    $('#toasts').appendChild(el);
    setTimeout(() => {
      el.style.transition = 'opacity .3s';
      el.style.opacity = '0';
      setTimeout(() => el.remove(), 330);
    }, ms);
  }

  // ---------------------------------------------------------------- state helpers
  function setProject(project, stage) {
    state.project = project;
    if (project) {
      localStorage.setItem('tss_project', project.id);
      const st = stage || project.stage || 'analysis';
      state.stage = STAGES.some((s) => s.id === st) ? st : 'analysis';
      state.videoProvider = (project.video && project.video.provider && project.video.provider !== 'mixed') ? project.video.provider : 'free';
      state.scriptProvider = (project.script && project.script.provider) || 'free';
    } else {
      localStorage.removeItem('tss_project');
      state.stage = 'analysis';
    }
  }
  function updateProject(project) {
    if (!project) return;
    state.project = project;
    localStorage.setItem('tss_project', project.id);
  }

  function selectedPhotos() {
    const p = state.project;
    if (!p) return [];
    return (p.photos || []).filter((x) => x.selected && !x.excluded)
      .sort((a, b) => (a.order || 0) - (b.order || 0));
  }

  function photoCountLabel(photos) {
    const arr = photos || [];
    const v = arr.filter((x) => x.kind === 'video').length;
    const i = arr.length - v;
    return `사진 ${i}장${v ? ` · 동영상 ${v}개` : ''}`;
  }

  function stageAvailable(id) {
    const p = state.project;
    if (id === 'analysis') return true;
    if (!p) return false;
    if (id === 'photos') return (p.photos || []).length > 0;
    if (id === 'video') return (p.video && p.video.clips && p.video.clips.length > 0) || p.stage === 'video' || p.stage === 'script' || p.stage === 'final';
    if (id === 'script') return (p.script && p.script.lines && p.script.lines.length > 0) || p.stage === 'script' || p.stage === 'final';
    if (id === 'final') return Boolean(p.tts && p.tts.audio_file) || Boolean(p.final);
    return false;
  }
  function stageDone(id) {
    const p = state.project;
    if (!p) return false;
    if (id === 'analysis') return (p.photos || []).length > 0;
    if (id === 'photos') return Boolean(p.video && p.video.clips && p.video.clips.length);
    if (id === 'video') return Boolean(p.video && p.video.clips && p.video.clips.length) && Boolean(p.script && p.script.lines && p.script.lines.length);
    if (id === 'script') return Boolean(p.tts && p.tts.audio_file && !p.tts.stale);
    if (id === 'final') return Boolean(p.final && p.final.url);
    return false;
  }

  async function refreshProjects() {
    try {
      const r = await api('/api/projects');
      state.projects = r.projects || [];
    } catch (e) { /* ignore */ }
    const cnt = $('#archive-count');
    if (cnt) cnt.textContent = String(state.projects.length);
  }

  // ---------------------------------------------------------------- render
  function render(opts = {}) {
    const y = window.scrollY;
    renderHeader();
    renderStepper();
    renderMain();
    renderModal();
    if (opts.keepScroll !== false) window.scrollTo(0, y);
    requestAnimationFrame(() => $$('.line-text').forEach(autoGrow));
  }

  function renderHeader() {
    const chip = $('#health-chip');
    const vb = $('#version-badge');
    if (vb && state.health && state.health.version) vb.textContent = `v${state.health.version}`;
    if (state.health) {
      if (state.health.ffmpeg && state.health.ffmpeg.found) {
        chip.className = 'chip ok';
        chip.textContent = `ffmpeg 준비됨 · ${state.health.ffmpeg.source}`;
        chip.title = state.health.ffmpeg.path;
      } else {
        chip.className = 'chip bad';
        chip.textContent = 'ffmpeg 없음';
        chip.title = 'requirements.txt 설치(imageio-ffmpeg) 또는 시스템 ffmpeg가 필요합니다';
      }
    }
    const dot = $('#settings-dot');
    const anyKey = state.settings && Object.values(state.settings.keys || {}).some((k) => k.configured);
    dot.classList.toggle('on', Boolean(anyKey));
    const cnt = $('#archive-count');
    if (cnt) cnt.textContent = String(state.projects.length);
  }

  function renderStepper() {
    const el = $('#stepper');
    if (!el) return;
    el.innerHTML = STAGES.map((s, i) => {
      const active = state.stage === s.id;
      const done = stageDone(s.id);
      const locked = !stageAvailable(s.id);
      return `<li>
        <button class="step ${active ? 'active' : ''} ${done ? 'done' : ''} ${locked ? 'locked' : ''}"
          data-action="go-step" data-stage="${s.id}" ${locked ? 'aria-disabled="true"' : ''} title="${esc(s.label)} · ${esc(s.desc)}">
          <span class="step-num">${done && !active ? '✓' : s.n}</span>
          <span class="step-text">
            <span class="step-label" style="display:block">${s.label}</span>
            <span class="step-desc" style="display:block">${s.desc}</span>
          </span>
        </button>
      </li>`;
    }).join('');
  }

  function renderMain() {
    const main = $('#main');
    const bar = state.project ? projectBar() : '';
    let body = '';
    if (state.stage === 'analysis') body = viewAnalysis();
    else if (state.stage === 'photos') body = viewPhotos();
    else if (state.stage === 'video') body = viewVideo();
    else if (state.stage === 'script') body = viewScript();
    else if (state.stage === 'final') body = viewFinal();
    main.innerHTML = bar + body;
  }

  function projectBar() {
    const p = state.project;
    if (!p) return '';
    return `<div class="project-bar">
      <span class="pb-label">프로젝트</span>
      <input id="project-title" type="text" value="${esc(p.title || '')}" maxlength="80" title="프로젝트 이름 (클릭해서 수정)">
      <span class="pb-meta">${esc(STAGE_LABELS[p.stage] || p.stage)} · ${fmtDate(p.updated_at)}</span>
    </div>`;
  }

  // ================================================================ STEP 1: 분석실
  function viewAnalysis() {
    const p = state.project;
    const a = (p && p.analysis) || {};
    const photos = (p && p.photos) || [];
    const memo = a.memo || '';
    return `
    <div class="stage-head">
      <div>
        <div class="stage-kicker">STEP 1 · 분석실</div>
        <h1>🔍 숙소 정보를 모으는 곳</h1>
        <p>숙소 URL을 붙여넣으면 제목·소개·사진을 자동으로 가져옵니다. 봇 차단 사이트는 사진 업로드 + 숙소 특징 메모로 바로 이어가세요.</p>
      </div>
    </div>

    <div class="formula-guide"><span>💡</span><span>추천 공식: <b>물·수영장 3장 → 객실 2장 → 시그니처(뷰·조식·외관) 2장</b> (총 7~9컷)</span></div>

    ${a.blocked ? `<div class="banner error"><span>🚫</span><div><b>URL 자동 수집이 막혔어요.</b><br>${esc(a.message || '')}</div></div>` : ''}
    ${(!a.blocked && a.message && photos.length) ? `<div class="banner success"><span>✅</span><div>${esc(a.message)}</div></div>` : ''}

    <div class="grid2">
      <section class="card">
        <div class="card-head">
          <div>
            <h2 class="card-title">1 · 숙소 URL로 분석</h2>
            <p class="card-sub">httpx + BeautifulSoup 으로 메타정보·이미지를 추출합니다</p>
          </div>
        </div>
        <label class="field-label" for="url-input">숙소 페이지 주소</label>
        <div class="field-row">
          <input id="url-input" class="input" type="url" placeholder="https://... 숙소 소개 페이지" value="${esc(a.url || '')}">
          <button class="btn primary" data-action="analyze-url">분석하기</button>
        </div>
        <p class="hint">💡 쿠팡 트래블 · 부킹닷컴 · 아고다 등은 자동 접속을 차단합니다. 막히면 오른쪽 <b>사진 업로드</b>와 <b>숙소 특징 메모</b>로 이어가면 됩니다.</p>
      </section>

      <section class="card">
        <div class="card-head">
          <div>
            <h2 class="card-title">2 · 사진 직접 올리기 + 숙소 특징 메모</h2>
            <p class="card-sub">드래그앤드롭 다중 업로드 — 여러 장을 한 번에</p>
          </div>
        </div>
        <div class="dropzone" id="dropzone" data-action="pick-files">
          <div class="dz-icon">📸🎬</div>
          <div class="dz-title">사진 또는 짧은 동영상을 여기에 드래그앤드롭</div>
          <div class="dz-sub">또는 클릭해서 파일 선택 (JPG · PNG · WEBP + 동영상 MP4 · MOV · WEBM, 여러 개 가능)</div>
          <input type="file" id="file-input" accept="image/*,${VIDEO_ACCEPT}" multiple hidden>
        </div>
        <div style="margin-top:12px">
          <label class="field-label" for="memo-input">숙소 특징 메모 <span style="color:var(--muted);font-weight:600">(대본·소구점에 반영)</span></label>
          <textarea id="memo-input" class="input" rows="3" placeholder="예) 고래 벽화 실내 온수풀, 평일 10만원대, 루프탑 야경">${esc(memo)}</textarea>
          <div class="btn-row" style="margin-top:8px">
            <button class="btn" data-action="save-memo">💾 메모 저장</button>
          </div>
        </div>
      </section>
    </div>

    ${p ? `
    <section class="card" style="margin-top:16px">
      <div class="card-head">
        <div>
          <h2 class="card-title">📋 분석 결과 <span class="count-pill">${photoCountLabel(photos)}</span></h2>
          <p class="card-sub">이 정보가 4단계 대본의 재료가 됩니다 · 사진은 ⠿ 드래그로 순서 변경, 우측 상단 ✕ 로 바로 삭제할 수 있어요</p>
        </div>
        ${photos.length ? `<button class="btn primary big" data-action="go-step" data-stage="photos">사진방으로 →</button>` : `<span class="hint">사진을 분석하거나 업로드해 주세요</span>`}
      </div>
      <div class="meta-list">
        <div class="meta-row"><span class="k">사이트</span><span class="v">${esc(a.site_name || (a.source === 'sample' ? '샘플 팩' : a.source === 'upload' ? '직접 업로드' : '-'))}</span></div>
        <div class="meta-row"><span class="k">숙소명</span><span class="v">${esc(a.title || '-')}</span></div>
        <div class="meta-row"><span class="k">소개</span><span class="v">${esc(a.description || '-')}</span></div>
        <div class="meta-row"><span class="k">특징 메모</span><span class="v">${esc(a.memo || '-')}</span></div>
        <div class="meta-row"><span class="k">지역 추정</span><span class="v">${a.region ? `<span class="tag tag-물">${esc(a.region)}</span>` : `<span style="color:var(--muted)">미상 — 메모에 지역명을 적으면 CTA에 반영돼요</span>`}</span></div>
        ${(a.memo_source) ? `<div class="meta-row"><span class="k">소구점 출처</span><span class="v">${a.memo_source === 'openai' ? '🤖 OpenAI GPT가 리뷰·소개를 요약' : a.memo_source === 'gemini' ? '✨ Gemini가 리뷰·소개를 요약' : '📝 페이지의 특징·리뷰 문구로 자동 조합'}</span></div>` : ''}
      </div>
      ${(a.review_snippets && a.review_snippets.length) ? `<details class="review-snippets"><summary>📝 페이지에서 수집한 리뷰·특징 문구 <b>${a.review_snippets.length}개</b></summary><ul>${a.review_snippets.slice(0, 12).map((s) => `<li>${esc(s)}</li>`).join('')}</ul></details>` : ''}
      ${photos.length ? `<div style="margin-top:16px"><div class="field-label">수집·업로드된 사진·동영상 ${photos.length}개 <span class="hint tiny" style="display:inline;font-weight:600">— ⠿ 카드를 드래그해서 순서를 바꾸면 즉시 저장 · ✕ 를 누르면 즉시 삭제됩니다</span></div>
        <div class="thumbs-row" id="analysis-thumbs">${photos.map((ph, i) => `<div class="thumb ${isVideoPhoto(ph) ? 'is-video' : ''}" draggable="true" data-photo-id="${ph.id}" data-analysis-thumb="1" title="⠿ 드래그해서 순서 변경">
          <img src="${ph.url}" alt="" loading="lazy" draggable="false">
          ${isVideoPhoto(ph) ? '<span class="media-badge">🎬 동영상</span>' : ''}
          <span class="tag tag-${esc(ph.tag)}">${esc(ph.tag === '기타' && !ph.ai_classified ? '미분류' : ph.tag)}</span>
          <span class="thumb-order" title="⠿ 드래그해서 순서 변경">⠿ #${i + 1}</span>
          <button class="thumb-del" data-action="delete-photo" data-id="${ph.id}" title="${esc(ph.name || '')} 삭제" aria-label="사진 삭제">✕</button>
        </div>`).join('')}</div>
      </div>` : ''}
    </section>` : ''}
    `;
  }

  // ================================================================ 공용: 컷 리듬 · 시네마틱 색감 선택
  function visualStyleBar() {
    const p = state.project;
    const v = (p && p.video) || {};
    const pacings = (state.settings && state.settings.pacings) || DEFAULT_PACINGS;
    const grades = (state.settings && state.settings.color_grades) || DEFAULT_GRADES;
    const pacing = pacings.some((x) => x.id === v.pacing) ? v.pacing : 'travelnote_shortcut';
    const grade = grades.some((x) => x.id === v.color_grade) ? v.color_grade : 'none';
    const pm = pacings.find((x) => x.id === pacing) || {};
    const gm = grades.find((x) => x.id === grade) || {};
    return `<section class="card style-card">
      <div class="style-row">
        <div class="style-group">
          <span class="field-label" style="margin:0 0 6px">⏱️ 컷 리듬 프리셋</span>
          <div class="pills">
            ${pacings.map((x) => `<button class="pill ${pacing === x.id ? 'active' : ''}" data-action="pick-pacing" data-pacing="${x.id}" title="${esc(x.desc)}">${esc(x.label)}</button>`).join('')}
          </div>
          <p class="hint tiny" style="margin:6px 0 0">${esc(pm.desc || '')}</p>
        </div>
        <div class="style-group">
          <span class="field-label" style="margin:0 0 6px">🎨 시네마틱 색감 보정</span>
          <div class="pills">
            ${grades.map((x) => `<button class="pill ${grade === x.id ? 'active' : ''}" data-action="pick-grade" data-grade="${x.id}" title="${esc(x.desc)}">${esc(x.label)}</button>`).join('')}
          </div>
          <p class="hint tiny" style="margin:6px 0 0">${esc(gm.desc || '')}</p>
        </div>
      </div>
    </section>`;
  }

  // ================================================================ v1.6.0 영상실: 비트 스냅 · 클립 원음 · 언어
  function languagePills() {
    const cur = projLang();
    return `<div class="style-group">
      <span class="field-label" style="margin:0 0 6px">🌐 대본·자막·TTS 언어</span>
      <div class="pills">
        ${languages().map((l) => `<button class="pill ${cur === l.id ? 'active' : ''}" data-action="pick-language" data-lang="${l.id}" title="${esc(l.label)} (${l.short}) — 대본·자막·TTS 음성을 이 언어로 다시 만듭니다">${l.flag} ${esc(l.label)} <span class="hint tiny" style="margin:0">${l.short}</span></button>`).join('')}
      </div>
    </div>`;
  }

  function beatSnapBar() {
    const p = state.project;
    const v = p.video || {};
    const t = p.tts || {};
    const bgm = (t.bgm && typeof t.bgm === 'object') ? t.bgm : {};
    const bgmKind = bgm.kind || 'none';
    const bpm = Number(bgm.effective_bpm || 0);
    const preset = ((state.settings && state.settings.bgm_presets) || DEFAULT_BGM_PRESETS).find((x) => x.id === bgmKind) || {};
    const snapOn = Boolean(v.snap_to_beat);
    const beats = Number(v.snap_beats) || 4;
    const keep = Boolean(v.keep_clip_audio);
    const grid = bpm > 0 ? (beats * 60 / bpm).toFixed(2) : '';
    return `<section class="card style-card beat-card">
      <div class="style-row">
        <div class="style-group">
          <span class="field-label" style="margin:0 0 6px">🥁 비트 맞춤(Snap to Beat)</span>
          <div class="pills">
            <button class="pill ${snapOn ? 'active' : ''}" data-action="toggle-snap">${snapOn ? '🎵 비트 맞춤 ON' : '비트 맞춤 OFF'}</button>
            ${[2, 4].map((b) => `<button class="pill ${snapOn && beats === b ? 'active' : ''}" data-action="pick-snap-beats" data-beats="${b}" title="${b === 2 ? '2박마다 컷 전환' : '4박(1마디)마다 컷 전환'}">${b === 2 ? '2박' : '4박(1마디)'}</button>`).join('')}
          </div>
          <p class="hint tiny" style="margin:6px 0 0">${snapOn
            ? (bpm > 0 ? `BGM <b>${esc(preset.label || bgmKind)}</b> · <b>${bpm} BPM</b> → ${beats}박 경계 ${grid}초마다 컷 전환을 맞춥니다. (대본실 [음성·자막 생성] 때 타임라인에 적용)`
              : '<b>이 BGM은 BPM이 없어 비트 맞춤이 적용되지 않습니다.</b> 비트 있는 BGM을 고르고 완성본실에서 [최종 영상 합성]을 실행하면 타임라인에 반영됩니다.')
            : '컷 전환 시점을 BGM의 2박/4박(1마디) 경계에 맞춰 자연스럽게 끊어지게 맞춥니다.'}</p>
        </div>
        <div class="style-group">
          <span class="field-label" style="margin:0 0 6px">🎙 동영상 클립 원본 현장음</span>
          <div class="pills">
            <button class="pill ${keep ? 'active' : ''}" data-action="toggle-keep-audio">${keep ? '🎙 클립 원음 유지 ON' : '클립 원음 유지 OFF'}</button>
          </div>
          <p class="hint tiny" style="margin:6px 0 0">ON이면 업로드한 동영상 클립의 현장음을 <b>-10dB 덕킹</b>해 BGM·내레이션과 믹싱합니다 (컷 카드에서 개별 설정도 가능 · 최대 8초 원본 구간 · 0.5×~2.0× 속도).</p>
        </div>
        ${languagePills()}
      </div>
    </section>`;
  }

  // ================================================================ STEP 2: 사진방
  function viewPhotos() {
    const p = state.project;
    const photos = p.photos || [];
    const sel = selectedPhotos();
    const counts = { 물: 0, 객실: 0, 시그니처: 0 };
    sel.forEach((x) => { if (counts[x.tag] !== undefined) counts[x.tag] += 1; });
    const total = sel.length;
    const good = total >= 7 && total <= 9;
    const need = total > 9 ? `최대 9컷! ${total - 9}컷을 풀어 주세요` : total < 7 ? `추천은 7~9컷이에요 (${7 - total}컷 더 골라보세요)` : '추천 공식에 딱 맞아요';
    const memo = (p.analysis && p.analysis.memo) || '';
    return `
    <div class="stage-head">
      <div>
        <div class="stage-kicker">STEP 2 · 사진방</div>
        <h1>🖼️ 사진을 고르고 컷을 다듬는 곳</h1>
        <p>드래그하거나 순서 번호로 정렬하고, 체크박스로 7~9컷을 고르세요. 각 사진에 <b>장면 태그</b>와 <b>컷 한 줄 메모</b>(예: “고래 타일 실내 온수풀”)를 적으면 대본·자막·포인트 태그가 바로 그 화면을 정확히 설명해요. 동영상 클립은 세로 크롭·배속으로 그대로 합류합니다.</p>
      </div>
    </div>

    <div class="formula-guide"><span>💡</span><span>추천 공식: <b>물·수영장 3장 → 객실 2장 → 시그니처(뷰·조식·외관) 2장</b> (총 7~9컷)</span></div>

    <div class="photos-toolbar">
      <div>
        <div class="formula-chips">
          <span class="fchip 물">💧 물·수영장 <span class="cnt ${counts.물 === 3 ? 'ok' : ''}">${counts.물} / 3</span></span>
          <span class="farrow">→</span>
          <span class="fchip 객실">🛏 객실 <span class="cnt ${counts.객실 === 2 ? 'ok' : ''}">${counts.객실} / 2</span></span>
          <span class="farrow">→</span>
          <span class="fchip 시그니처">✨ 시그니처 <span class="cnt ${counts.시그니처 === 2 ? 'ok' : ''}">${counts.시그니처} / 2</span></span>
          <span class="farrow">·</span>
          <span class="fchip">총 7~9컷 추천</span>
        </div>
        <div class="selection-summary ${good ? 'good' : 'bad'}" style="margin-top:6px">선택 ${total} / 9컷 · ${need}</div>
      </div>
      <div class="btn-row">
        <button class="btn" data-action="go-step" data-stage="analysis">← 분석실</button>
        <button class="btn" data-action="toggle-enhance-all" title="모든 사진 컷의 화질 보강(hqdn3d + unsharp)을 한 번에 켜거나 끕니다">✨ 전체 사진 화질 보강</button>
        <button class="btn coral" data-action="flow-prompts-all" title="Google Flow(Veo) Image-to-Video 에 바로 붙여넣을 영문 모션 프롬프트를 전체 컷에 만듭니다">✨ 전체 컷 Google Flow 프롬프트 일괄 생성</button>
        <button class="btn primary big" data-action="confirm-photos" ${total ? '' : 'disabled'}>확정하고 영상·대본 만들기 →</button>
      </div>
    </div>

    ${visualStyleBar()}

    ${photos.length ? `<div class="photo-grid">${photos.map((ph, i) => photoCard(ph, i, photos.length)).join('')}</div>` : `
      <div class="card"><div class="empty-state"><div class="es-ico">📸</div><div class="es-title">사진이 없습니다</div>분석실에서 URL 분석 또는 사진 업로드를 해 주세요.</div></div>`}

    <div class="card" style="margin-top:16px">
      <label class="field-label" for="memo-input-photos">숙소 특징 메모 <span style="color:var(--muted);font-weight:600">(대본 재료 — 핵심 문구가 본문 줄에 100% 그대로 포함됩니다 · 수정하면 대본 다시 생성에 반영)</span></label>
      <textarea id="memo-input-photos" class="input" rows="2" placeholder="예) 고래 벽화 실내 온수풀, 평일 10만원대, 루프탑 야경">${esc(memo)}</textarea>
    </div>
    <div class="btn-row" style="margin-top:16px; justify-content:flex-end">
      <button class="btn primary big" data-action="confirm-photos" ${total ? '' : 'disabled'}>확정하고 영상·대본 만들기 →</button>
    </div>
    `;
  }

  // v1.4.0 Google Flow 프롬프트 생성 · 복사 · 결과 동영상(.mp4) 연결 컨트롤 (사진방 카드·영상실 컷 공용)
  function flowControls(ph) {
    const hasPrompt = Boolean(ph.flow_prompt);
    const hasFlow = Boolean(ph.flow_video_url);
    const srcLabel = { openai: '🤖 OpenAI GPT', gemini: '✨ Gemini', template: '기본 템플릿', 'template-fallback': '기본 템플릿(대체)' }[ph.flow_prompt_source] || '';
    return `<div class="flow-box">
      <div class="flow-head">
        <b>✨ Google Flow 프롬프트</b>
        ${hasPrompt ? `<span class="flow-src">${esc(srcLabel)}</span>` : `<span class="hint tiny" style="margin:0">Google Flow(Veo) Image-to-Video 에 바로 붙여넣기</span>`}
      </div>
      ${hasPrompt ? `<textarea class="input flow-prompt-text" rows="3" readonly data-flow-text="${ph.id}" title="클릭해서 전체 선택 → 📋 프롬프트 복사">${esc(ph.flow_prompt)}</textarea>` : ''}
      ${ph.flow_prompt_notice ? `<p class="hint tiny flow-notice">${esc(ph.flow_prompt_notice)}</p>` : ''}
      <div class="btn-row flow-btns">
        <button class="btn sm" data-action="flow-prompt" data-id="${ph.id}">${hasPrompt ? '🔄 프롬프트 다시 생성' : '✨ Flow 프롬프트 생성'}</button>
        ${hasPrompt ? `<button class="btn sm" data-action="copy-flow-prompt" data-id="${ph.id}">📋 프롬프트 복사</button>` : ''}
        <button class="btn sm coral" data-action="pick-flow-video" data-id="${ph.id}">🎬 Flow 영상 연결 (.mp4)</button>
        ${hasFlow ? `<button class="btn sm danger" data-action="detach-flow-video" data-id="${ph.id}">연결 해제</button>` : ''}
        <input type="file" class="flow-video-input" data-flow-video="${ph.id}" accept=".mp4,.mov,.webm,video/mp4,video/quicktime" hidden>
      </div>
      ${hasFlow ? `<div class="flow-video-attached">
        <video src="${ph.flow_video_url}" poster="${ph.flow_video_thumb_url || ''}" muted loop playsinline preload="metadata" controls></video>
        <div class="hint tiny" style="margin:0">✅ Flow 영상 연결됨 · ${Number(ph.flow_video_duration || 0).toFixed(1)}초${ph.flow_video_name ? ' · ' + esc(ph.flow_video_name) : ''} — 영상 생성·최종 합성 때 이 영상을 9:16 세로 크롭·트리밍해서 이어 붙여요.</div>
      </div>` : ''}
    </div>`;
  }

  function photoCard(ph, idx, total) {
    const sel = ph.selected && !ph.excluded;
    const dur = Number(ph.duration) || 3.0;
    const pacing = (state.project.video && state.project.video.pacing) || 'travelnote_shortcut';
    const customPacing = pacing === 'custom';
    const video = isVideoPhoto(ph);
    const scene = SCENE_TYPES.includes(ph.scene_type) ? ph.scene_type : '기타';
    return `<article class="photo-card ${sel ? 'selected' : ''} ${ph.excluded ? 'excluded' : ''}" data-id="${ph.id}" draggable="true">
      <div class="pc-media">
        ${video && ph.video_url
          ? `<video src="${ph.video_url}" muted loop playsinline preload="metadata" poster="${ph.url}" title="동영상 클립 미리보기 (마우스를 올리면 재생)"></video>`
          : `<img src="${ph.url}" alt="${esc(ph.name)}" loading="lazy">`}
        ${ph.flow_video_url ? '<span class="flow-chip" title="Google Flow 결과 영상이 이 컷에 연결됨">🎬 Flow 영상 연결</span>' : ''}
        <div class="pc-top">
          <label class="pc-check" title="이 컷 선택"><input type="checkbox" data-action="toggle-select" ${sel ? 'checked' : ''} ${ph.excluded ? 'disabled' : ''}></label>
          <span class="order-badge">#${idx + 1}</span>
          <input class="order-input" type="number" min="1" max="${total}" value="${idx + 1}" data-action="order-input" title="순서 번호로 정렬">
        </div>
        ${video ? '<span class="media-badge in-card">🎬 동영상 클립</span>' : ''}
        <span class="tag tag-${esc(ph.tag)}">${esc(ph.tag)}</span>
        ${ph.excluded ? '<div class="pc-excluded">제외됨</div>' : ''}
        <span class="drag-hint">⠿ 드래그</span>
      </div>
      <div class="pc-body">
        <div class="pc-row">
          <label>분류<select class="input" data-field="tag">${TAGS.map((t) => `<option ${ph.tag === t ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
          <label>장면 태그<select class="input" data-field="scene_type">${SCENE_TYPES.map((t) => `<option ${scene === t ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
        </div>
        <label class="pc-hint-label">컷 한 줄 메모 <span class="hint tiny">(그 화면에 보이는 것만 — 대본·자막·포인트 태그에 그대로 반영)</span>
          <input class="input" type="text" data-field="caption_hint" data-hint-input="1" maxlength="40" value="${esc(ph.caption_hint || '')}" placeholder="예) 고래 타일 실내 온수풀 · 커튼 너머 시티뷰">
        </label>
        ${video ? `<p class="hint tiny pc-video-note">🎬 동영상 클립 — 9:16 세로 크롭 · 최대 8초 구간을 컷 길이·속도에 맞춰 합류시켜요 (${ph.src_duration ? Number(ph.src_duration).toFixed(1) + '초 원본' : '원본 동영상'}) · 원본 현장음을 살리려면 ‘클립 원음 유지’를 켜세요</p>
        <div class="pc-row">
          <label>클립 속도<select class="input" data-field="speed">${[0.5, 0.75, 1, 1.25, 1.5, 2].map((s) => `<option value="${s}" ${Math.abs((Number(ph.speed) || 1) - s) < 0.01 ? 'selected' : ''}>${s}×${s === 0.5 ? ' 슬로우' : s === 2 ? ' 배속' : ''}</option>`).join('')}</select></label>
          <label>클립 원음<select class="input" data-field="clip_audio">
            <option value="" ${!ph.clip_audio ? 'selected' : ''}>프로젝트 설정 따름 (${state.project.video && state.project.video.keep_clip_audio ? '유지' : '제거'})</option>
            <option value="keep" ${ph.clip_audio === 'keep' ? 'selected' : ''}>원음 유지 (-10dB 덕킹)</option>
            <option value="mute" ${ph.clip_audio === 'mute' ? 'selected' : ''}>원음 제거</option>
          </select></label>
        </div>` : `
        <div class="pc-row">
          <label>컷 길이<select class="input" data-field="duration" ${customPacing ? '' : 'disabled title="화면-자막 1:1 동기화가 기본이라 최종 합성 땐 그 컷 음성 길이에 맞춰 자동으로 정해져요. 직접 설정 프리셋일 때만 여기 값이 참고로 쓰입니다"'}>${[2.5, 3.0, 3.5].map((d) => `<option value="${d}" ${Math.abs(dur - d) < 0.01 ? 'selected' : ''}>${d.toFixed(1)}초</option>`).join('')}</select></label>
          <label>분위기 효과<select class="input" data-field="effect">${Object.entries(EFFECTS).map(([k, v]) => `<option value="${k}" ${ph.effect === k ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
        </div>
        <div class="pc-row">
          <label>카메라 무빙<select class="input" data-field="camera">${Object.entries(CAMERAS).map(([k, v]) => `<option value="${k}" ${ph.camera === k ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
          <div class="pc-empty-cell"></div>
        </div>`}
        <div class="pc-toggles">
          ${video ? '' : `<button class="toggle-btn people ${ph.people ? 'on' : ''}" data-action="toggle-people" title="사람 넣기 토글">👥 사람 넣기 ${ph.people ? 'ON' : 'OFF'}</button>
          <button class="toggle-btn enhance ${ph.enhance ? 'on' : ''}" data-action="toggle-enhance" title="저해상도 사진 화질 보강(hqdn3d + 강한 unsharp)">✨ 화질 보강 ${ph.enhance ? 'ON' : 'OFF'}</button>`}
          <button class="toggle-btn exclude ${ph.excluded ? 'on' : ''}" data-action="toggle-exclude">${ph.excluded ? '↩ 복구' : '✂ 이 컷 제외'}</button>
        </div>
        ${(!video && ph.enhance) ? '<p class="hint tiny">✨ 화질 보강 ON: ffmpeg hqdn3d 노이즈 제거 + 강한 unsharp 샤프닝으로 저해상도 사진을 다듬습니다.</p>' : ''}
        ${(!video && ph.people) ? '<p class="hint tiny">무료 데모: 자연스러운 커플 실루엣 오버레이로 합성돼요. 유료 이미지 편집 API를 연결하면 자연스러운 인물 합성으로 바뀝니다.</p>' : ''}
        ${flowControls(ph)}
      </div>
    </article>`;
  }

  // ================================================================ STEP 3: 영상실
  function viewVideo() {
    const p = state.project;
    const v = p.video || {};
    const clips = v.clips || [];
    const providers = (state.settings && state.settings.providers && state.settings.providers.video) || {};
    const selected = providers[state.videoProvider] ? state.videoProvider : ((providers[v.provider] && v.provider !== 'mixed') ? v.provider : 'free');
    const engineLabel = v.provider === 'mixed' ? '컷별 혼합 (무료 + 유료 AI)' : ((providers[v.provider] && providers[v.provider].label) || v.provider || 'free');
    const cuts = selectedPhotos();
    const cutEngineRow = (ph, i) => {
      const cur = ph.clip_engine || '';
      const hint = ph.caption_hint || ph.scene_type || '컷 한 줄 메모 없음';
      return `<div class="cut-engine-row" data-id="${ph.id}">
        <div class="ce-info">
          <span class="ce-num">#${i + 1}</span>
          ${isVideoPhoto(ph) ? '<span class="ce-kind">🎬 동영상</span>' : `<img class="ce-thumb" src="${ph.url}" alt="" loading="lazy">`}
          <span class="ce-hint" title="${esc(hint)}">${esc(hint)}</span>
        </div>
        <select class="input ce-select" data-cut-engine="${ph.id}" title="이 컷만 다른 영상 엔진으로 만들기">
          ${CLIP_ENGINE_OPTIONS.map(([id, label]) => {
            const info = id ? providers[id] : null;
            const locked = Boolean(info && !info.available);
            return `<option value="${id}" ${cur === id ? 'selected' : ''}>${esc(label)}${locked ? ' 🔒 키 필요' : ''}</option>`;
          }).join('')}
        </select>
        <div class="cut-flow-wrap">${flowControls(ph)}</div>
      </div>`;
    };
    return `
    <div class="stage-head">
      <div>
        <div class="stage-kicker">STEP 3 · 영상실</div>
        <h1>🎞️ 사진을 세로형 영상 클립으로</h1>
        <p>사진은 9:16(1080×1920) Ken Burns 무빙, 업로드한 동영상 클립은 9:16 세로 크롭·최대 3.5초 트림·배속으로 합류해요. 최종 합성 땐 컷 길이가 그 컷 대본 음성에 맞춰 자동으로 맞춰져 <b>화면-자막이 1:1로 동기화</b>됩니다.</p>
      </div>
    </div>

    ${visualStyleBar()}
    ${beatSnapBar()}
    ${graphicsPanel()}

    <section class="card">
      <div class="card-head">
        <div class="provider-row">
          <span class="field-label" style="margin:0">영상 엔진 <span class="hint tiny" style="display:inline;font-weight:600">(자동 컷 기본값)</span></span>
          <div class="pills">
            ${Object.entries(providers).map(([id, info]) => {
              const reqNames = (info.requires || []).map((k) => (state.settings.keys[k] && state.settings.keys[k].label) || k).join(', ');
              return `<button class="pill ${selected === id ? 'active' : ''} ${info.available ? '' : 'locked'}"
                data-action="pick-video-provider" data-provider="${id}"
                title="${info.available ? info.label : 'API 키 필요: ' + reqNames}">${esc(info.label)}${info.available ? '' : ' 🔒'}</button>`;
            }).join('')}
          </div>
        </div>
        <button class="btn primary" data-action="generate-video">${clips.length ? '🔄 영상 클립 다시 생성' : '🎞️ 영상 클립 생성'}</button>
      </div>
      <p class="hint">무료 엔진은 ffmpeg 기반이라 API 키 없이 바로 동작합니다. Google Veo · Kling · Runway 키를 <b>설정</b>에서 입력하면 AI Image-to-Video로 전환할 수 있어요.</p>
    </section>

    <section class="card" style="margin-top:16px">
      <div class="card-head">
        <div>
          <h2 class="card-title">🎛️ 컷별 영상 엔진 선택 <span class="count-pill">${cuts.length}컷</span></h2>
          <p class="card-sub">위 “영상 엔진”은 <b>자동</b>으로 둔 컷에만 적용됩니다. 컷마다 무료 / 유료 AI를 따로 고를 수 있어요.</p>
        </div>
        <button class="btn coral" data-action="flow-prompts-all" title="Google Flow(Veo) Image-to-Video 에 바로 붙여넣을 영문 모션 프롬프트를 전체 컷에 만듭니다">✨ 전체 컷 Google Flow 프롬프트 일괄 생성</button>
      </div>
      <div class="banner info" style="margin-bottom:12px"><span>💡</span><div><b>비용 절약 팁:</b> 1~2번 오프닝 컷만 유료 AI 영상(Kling/Veo)으로 생성하고, 나머지 컷은 무료로 두면 비용은 1/4로 줄고 클릭률은 확 올라가요</div></div>
      <div class="banner info" style="margin-bottom:12px"><span>🎬</span><div><b>Google Flow(Veo)로 만든 컷:</b> 각 컷의 <b>✨ Flow 프롬프트 생성</b> → <b>📋 프롬프트 복사</b> → Google Flow에 그 컷 이미지를 넣고 프롬프트를 붙여넣어 영상을 생성한 뒤, <b>🎬 Flow 영상 연결 (.mp4)</b>로 이 컷에 올리면 영상 생성·최종 합성 때 원본 사진 대신 그 영상을 9:16 세로 크롭·트리밍해서 이어 붙여요.</div></div>
      ${cuts.length ? `<div class="cut-engine-list">${cuts.map(cutEngineRow).join('')}</div>` : `<p class="hint">선택한 컷이 없습니다. 사진방에서 7~9컷을 선택해 주세요.</p>`}
    </section>

    ${clips.length ? `
    <section class="card" style="margin-top:16px">
      <div class="card-head">
        <div>
          <h2 class="card-title">생성된 클립 ${clips.length}개</h2>
          <p class="card-sub">총 영상 길이 약 ${Number(v.duration || 0).toFixed(1)}초 (크로스페이드 0.35초 반영) · 엔진: ${esc(engineLabel)} · 최종 합성 때 음성 길이에 맞춰 자동 재정렬</p>
        </div>
        <button class="btn primary big" data-action="go-step" data-stage="script">대본실로 →</button>
      </div>
      <div class="clip-grid">
        ${clips.map((c, i) => {
          const ph = (p.photos || []).find((x) => x.id === c.photo_id) || {};
          const eng = c.engine || c.provider || 'free';
          const engLabel = (providers[eng] && providers[eng].label) || eng;
          return `<div class="clip-card">
            <div class="clip-video-wrap">
              <video src="${c.url}" muted loop playsinline preload="metadata" controls></video>
              <span class="clip-num">#${i + 1}</span>
            </div>
            <div class="clip-meta">
              ${isVideoPhoto(ph) ? '<span class="mini-tag">🎬 동영상</span>' : `<span class="mini-tag">${esc(CAMERAS[c.camera] || c.camera || '')}</span>`}
              <span class="mini-tag eff">${esc(EFFECTS[c.effect] || c.effect || '')}</span>
              ${c.people ? '<span class="mini-tag people">👥 사람</span>' : ''}
              <span class="mini-tag">${Number(c.duration || 0).toFixed(1)}초</span>
              <span class="mini-tag">${esc(ph.tag || '')}</span>
              <span class="mini-tag engine ${eng !== 'free' ? 'paid' : ''}">${esc(engLabel)}</span>
              ${ph.caption_hint ? `<span class="mini-tag hint">📍 ${esc(ph.caption_hint)}</span>` : ''}
            </div>
          </div>`;
        }).join('')}
      </div>
    </section>` : `
    <section class="card" style="margin-top:16px">
      <div class="empty-state"><div class="es-ico">🎞️</div><div class="es-title">아직 클립이 없습니다</div>위의 [영상 클립 생성]을 눌러 보세요.</div>
    </section>`}

    <div class="btn-row" style="margin-top:16px">
      <button class="btn" data-action="go-step" data-stage="photos">← 사진방</button>
    </div>
    `;
  }

  // ================================================================ v1.6.0 정보 그래픽 오버레이 패널 (대본실·영상실 공용)
  function graphicDraftState() {
    const tmpls = graphicTemplates();
    if (!state.graphicDraft) {
      const t0 = tmpls[0];
      const fields = {};
      (t0.fields || []).forEach((f) => { fields[f.key] = f.default || ''; });
      state.graphicDraft = { template: t0.id, target: 'all', fields };
    }
    if (!tmpls.some((t) => t.id === state.graphicDraft.template)) state.graphicDraft.template = tmpls[0].id;
    return state.graphicDraft;
  }

  function graphicsPanel() {
    const p = state.project;
    if (!p) return '';
    const items = (p.graphics && p.graphics.items) || [];
    const d = graphicDraftState();
    const tmpls = graphicTemplates();
    const tmpl = tmpls.find((t) => t.id === d.template) || tmpls[0];
    const cuts = selectedPhotos();
    const itemsHtml = items.length ? `<ul class="graphic-list">${items.map((g) => {
      const tm = tmpls.find((t) => t.id === g.template) || {};
      const idx = cuts.findIndex((x) => x.id === g.target);
      const tg = g.target === 'all' ? '전체 구간' : (idx >= 0 ? `컷 #${idx + 1}` : '컷');
      const summary = Object.values(g.fields || {}).filter(Boolean).slice(0, 3).join(' / ');
      return `<li class="${g.enabled === false ? 'off' : ''}"><span>${tm.icon || '🏷️'} <b>${esc(tm.label || g.template)}</b> · ${esc(tg)}${summary ? ' · ' + esc(summary) : ''}</span><span class="btn-row"><button class="btn sm" data-action="toggle-graphic" data-id="${g.id}">${g.enabled === false ? '↩ 켜기' : '✓ 켜짐'}</button><button class="btn danger sm" data-action="remove-graphic" data-id="${g.id}">삭제</button></span></li>`;
    }).join('')}</ul>` : '<p class="hint" style="margin:8px 0 0">아직 얹은 그래픽이 없습니다. 위에서 템플릿·문구·대상을 고르고 [＋ 이 그래픽 얹기]를 누르세요.</p>';
    return `<section class="card" style="margin-top:16px">
      <div class="card-head">
        <div>
          <h2 class="card-title">🏷️ 정보 그래픽 오버레이 <span class="count-pill">${items.length}</span></h2>
          <p class="card-sub">가격 스탬프 · 3가지 체크리스트 · 별점 배지 · 위치 공개 카드 · 예약 전 팁 배지 — 특정 컷 또는 전체 구간에 얹습니다 (Pillow PNG → 최종 합성에 오버레이)</p>
        </div>
      </div>
      <div class="pills">
        ${tmpls.map((t) => `<button class="pill ${d.template === t.id ? 'active' : ''}" data-action="pick-graphic-template" data-template="${t.id}" title="${esc(t.desc || '')}">${t.icon || ''} ${esc(t.label)}</button>`).join('')}
      </div>
      <p class="hint tiny" style="margin:6px 0 0">${esc(tmpl.desc || '')}</p>
      <div class="graphic-fields">
        ${(tmpl.fields || []).map((f) => `<label class="field-label">${esc(f.label)}<input class="input" type="text" maxlength="${f.max || 30}" data-graphic-field="${f.key}" value="${esc((d.fields || {})[f.key] ?? f.default ?? '')}" placeholder="${esc(f.placeholder || '')}"></label>`).join('')}
        <label class="field-label">적용 대상<select class="input" id="graphic-target">
          <option value="all" ${d.target === 'all' ? 'selected' : ''}>전체 구간 (모든 컷)</option>
          ${cuts.map((ph, i) => `<option value="${ph.id}" ${d.target === ph.id ? 'selected' : ''}>컷 #${i + 1}${ph.caption_hint ? ' · ' + esc(ph.caption_hint.slice(0, 16)) : (ph.scene_type ? ' · ' + esc(ph.scene_type) : '')}</option>`).join('')}
        </select></label>
      </div>
      <div class="btn-row" style="margin-top:10px">
        <button class="btn primary sm" data-action="add-graphic">＋ 이 그래픽 얹기</button>
        ${cuts.length ? '' : `<span class="hint tiny" style="margin:0">사진방에서 컷을 선택하면 특정 컷을 고를 수 있어요.</span>`}
      </div>
      ${itemsHtml}
    </section>`;
  }

  // ================================================================ STEP 4: 대본실
  // v1.5.0 바이럴 톤 미리보기/체크 (@travel___note 궁금증 후킹형)
  function viralToneReport(s) {
    const p = state.project || {};
    const raw = (s.lines || []).map((l) => String(l.text || ''));
    const plain = raw.map((t) => t.replace(/\*\*/g, ''));
    const bannedRe = /(있습니다|입니다|제공합니다|제공됩니다|즐길 수 있습니다|위치한|자랑합니다|추천합니다|~에 위치)/;
    const bannedHits = plain.filter((t) => bannedRe.test(t));
    const masks = [];
    const a = p.analysis || {};
    const title = String(a.title || '').replace(/\(샘플\)|샘플/g, '').trim();
    if (title) masks.push(title);
    const region = String(a.region || '').trim();
    if (region && region.length >= 2) masks.push(region);
    const leaked = masks.length ? plain.filter((t) => masks.some((m) => t.includes(m))) : [];
    const ideal = plain.filter((t) => { const n = t.trim().length; return n >= 10 && n <= 18; }).length;
    const okLen = plain.filter((t) => { const n = t.trim().length; return n >= 10 && n <= 24; }).length;
    const hlRe = /\*\*[^*]+\*\*|만원|실화|무료|프라이빗|온수풀|오션뷰|인피니티|자쿠지|온천|독채|가성비/;
    const hl = raw.filter((t) => hlRe.test(t)).length;
    const cta = plain.length ? /(댓글|저장)/.test(plain[plain.length - 1]) : false;
    const sub = String(s.hook_sub || '').trim();
    const ttl = String(s.hook_title || '').trim();
    const words = ttl.split(/\s+/).filter(Boolean);
    let main1 = ttl, main2 = '';
    if (words.length >= 2) {
      let best = 1, bestDiff = Infinity;
      for (let i = 1; i < words.length; i++) {
        const d = Math.abs(i - words.length / 2);
        if (d < bestDiff) { bestDiff = d; best = i; }
      }
      main1 = words.slice(0, best).join(' ');
      main2 = words.slice(best).join(' ');
    }
    return { plain, bannedHits, leaked, ideal, okLen, hl, cta, subOk: sub.length > 0, titleOk: ttl.length > 0, sub, ttl, main1, main2 };
  }

  function viewScript() {
    const p = state.project;
    const s = p.script || {};
    const t = p.tts || {};
    const lines = s.lines || [];
    const providers = (state.settings && state.settings.providers && state.settings.providers.llm) || {};
    const llmProv = providers;
    const selected = state.scriptProvider || s.provider || 'free';
    const lang = projLang();
    const lm = langMeta(lang);
    const allVoices = (state.settings && state.settings.voices) || [];
    const voices = allVoices.filter((v) => !v.lang || v.lang === lang).length ? allVoices.filter((v) => !v.lang || v.lang === lang) : allVoices;
    const cues = t.cues || [];
    const rate = Number(t.rate) || 1.2;
    const maxChars = Number(t.max_chars) || 15;
    const hookStyles = (state.settings && state.settings.hook_styles) || DEFAULT_HOOK_STYLES;
    const hookStyle = hookStyles.some((h) => h.id === s.hook_style) ? s.hook_style : 'curiosity';
    const hookMeta = hookStyles.find((h) => h.id === hookStyle) || hookStyles[0] || {};
    const fmtTemplates = formatTemplates();
    const fmtCur = fmtTemplates.some((f) => f.id === s.format_template) ? s.format_template : 'curiosity_gap';
    const fmtMeta = fmtTemplates.find((f) => f.id === fmtCur) || fmtTemplates[0] || {};
    const subStyles = subtitleStyles();
    const subStyle = subStyles.some((x) => x.id === t.subtitle_style) ? t.subtitle_style : 'travelnote';
    const karaokeOn = t.karaoke !== false;
    const hookTitle = s.hook_title || '';
    const hookSub = s.hook_sub || '';
    const hookEnabled = s.hook_title_enabled !== false;
    const tone = viralToneReport(s);
    const toneRow = (ok, txt) => `<li class="${ok ? 'ok' : 'warn'}"><span class="mk">${ok ? '✓' : '⚠'}</span>${txt}</li>`;
    const captions = s.captions || {};
    const captionTexts = (p.texts && p.texts.captions) || {};
    const platforms = [
      ['instagram', '인스타그램 릴스', '📸'], ['tiktok', '틱톡', '🎵'], ['shorts', '유튜브 쇼츠', '▶️'],
    ];
    return `
    <div class="stage-head">
      <div>
        <div class="stage-kicker">STEP 4 · 대본실</div>
        <h1>🎙️ 대본 · TTS · 한 줄 자막 · 카라오케</h1>
        <p>훅 스타일 5종 + 포맷 템플릿 4종 + 언어(한국어/영어/일본어)를 고르면 2단 훅 배너 카피·바이럴 구어체 대본·댓글/저장 CTA·플랫폼 캡션이 새로 생성됩니다. 자막 스타일 4종과 단어별 카라오케는 음성 재합성 없이 바로 바꿀 수 있어요.</p>
      </div>
    </div>

    <section class="card script-gen-bar">
      <div class="card-head" style="margin-bottom:10px">
        <div>
          <h2 class="card-title">✍️ 대본 생성 엔진</h2>
          <p class="card-sub">버튼을 누르면 그 엔진으로 대본을 바로 새로 씁니다 · OpenAI/Gemini 는 선택한 컷 사진과 <b>동영상·Flow 영상의 앞/중간 프레임</b>을 직접 보고 화면과 일치하는 자막을 써요</p>
        </div>
      </div>
      <div class="script-gen-btns">
        <button class="btn primary big" data-action="gen-script-provider" data-provider="openai">🤖 OpenAI GPT로 대본 생성${llmProv.openai && llmProv.openai.available ? '' : ' 🔒'}</button>
        <button class="btn coral big" data-action="gen-script-provider" data-provider="gemini">✨ Gemini로 대본 생성${llmProv.gemini && llmProv.gemini.available ? '' : ' 🔒'}</button>
        <button class="btn big" data-action="gen-script-provider" data-provider="free">📝 무료 공식으로 생성</button>
      </div>
      <p class="hint tiny" style="margin:8px 0 0">🔒 표시는 설정에 해당 API 키가 아직 없다는 뜻 — 누르면 설정 화면을 열어 드려요. 현재 선택된 대본 엔진: <b>${esc((llmProv[selected] && llmProv[selected].label) || selected)}</b></p>
      <div class="style-row" style="margin-top:12px">
        ${languagePills()}
        <div class="style-group">
          <span class="field-label" style="margin:0 0 6px">📐 포맷 템플릿</span>
          <div class="pills">
            ${fmtTemplates.map((f) => `<button class="pill ${fmtCur === f.id ? 'active' : ''}" data-action="pick-format" data-format="${f.id}" title="${esc(f.desc)}${(f.examples && f.examples.length) ? ' · 예: ' + esc(f.examples[0]) : ''}">${f.icon || ''} ${esc(f.label)}</button>`).join('')}
          </div>
          <p class="hint tiny" style="margin:6px 0 0">${esc(fmtMeta.desc || '')}${(fmtMeta.examples && fmtMeta.examples.length) ? ` · 예: “${esc(fmtMeta.examples[0])}”` : ''}</p>
        </div>
      </div>
    </section>

    <div class="script-layout">
      <section class="card">
        <div class="card-head">
          <div class="provider-row">
            <span class="field-label" style="margin:0">대본 엔진</span>
            <div class="pills">
              ${Object.entries(providers).map(([id, info]) => {
                const reqNames = (info.requires || []).map((k) => (state.settings.keys[k] && state.settings.keys[k].label) || k).join(', ');
                return `<button class="pill ${selected === id ? 'active' : ''} ${info.available ? '' : 'locked'}"
                  data-action="pick-script-provider" data-provider="${id}"
                  title="${info.available ? info.label : 'API 키 필요: ' + reqNames}">${esc(info.label)}${info.available ? '' : ' 🔒'}</button>`;
              }).join('')}
            </div>
          </div>
          <div class="btn-row">
            <button class="btn" data-action="regenerate-script">✨ 대본 다시 생성</button>
          </div>
        </div>
        <div class="banner info" style="margin-bottom:12px">
          <span>🧭</span>
          <div><b>1컷 = 1줄 1:1 동기화</b> · 선택한 사진·클립 순서대로 ① 훅(1번 컷) → ② 각 컷의 장면 태그·컷 한 줄 메모 + 숙소 특징 메모 문구 → ③ 저장·댓글 CTA(마지막 컷). 최종 영상은 컷이 바뀌는 순간 그 컷의 자막·음성이 정확히 재생됩니다.</div>
        </div>

        <div class="hook-panel">
          <div class="hook-panel-head">
            <b>🔥 바이럴 훅 스타일</b>
            <span class="hint tiny" style="margin:0">선택한 스타일로 오프닝 타이틀·3단계 대본·댓글/저장 CTA가 새로 생성됩니다</span>
          </div>
          <div class="pills hook-pills">
            ${hookStyles.map((h) => `<button class="pill ${hookStyle === h.id ? 'active' : ''}" data-action="pick-hook-style" data-style="${h.id}" title="${esc(h.desc || '')}">${h.icon || ''} ${esc(h.label)}</button>`).join('')}
          </div>
          <p class="hint tiny" style="margin:6px 0 0">${esc(hookMeta.desc || '')}${(hookMeta.examples && hookMeta.examples.length) ? ` · 예: “${esc(hookMeta.examples[0])}”` : ''}</p>
          <div class="hook-title-row">
            <div class="hook-title-head">
              <label class="field-label" for="hook-title-input" style="margin:0">오프닝 타이틀 배너 — 메인 카피 <span class="hint tiny" style="display:inline">(0.0~2.8초 · 상단 세이프존 · 노랑/흰 굵은 2단 타이포 · ${lm.title_max}자 이내 · ${lm.short})</span></label>
              <span id="hook-title-count" class="hook-count">${hookTitle.length}/${lm.title_max}</span>
            </div>
            <input id="hook-title-input" class="input" type="text" maxlength="${lm.title_max}" value="${esc(hookTitle)}" placeholder="${lang === 'en' ? 'e.g. Hidden ocean-view stay' : lang === 'ja' ? '例) 隠れ家オーシャンビュー宿' : '예) 한국 맞나 싶은 오션뷰 · 객실마다 온천이..??'}">
            <div class="hook-title-head" style="margin-top:10px">
              <label class="field-label" for="hook-sub-input" style="margin:0">서브 훅 카피 — 흰색 알약 박스 <span class="hint tiny" style="display:inline">(메인 아래 대비 알약 · ${lm.sub_max}자 이내)</span></label>
              <span id="hook-sub-count" class="hook-count">${hookSub.length}/${lm.sub_max}</span>
            </div>
            <input id="hook-sub-input" class="input" type="text" maxlength="${lm.sub_max}" value="${esc(hookSub)}" placeholder="${lang === 'en' ? 'e.g. ₩100,000 a night?!' : lang === 'ja' ? '例) 1泊10万ウォンって本気？' : '예) 1박 이 가격 실화..?? · 대중탕 갈 필요 없음!! · 여기가면 됨!!'}">
            <label class="check-row" style="margin-top:8px">
              <input id="hook-title-enabled" type="checkbox" ${hookEnabled ? 'checked' : ''}>
              <span>오프닝 2단 훅 배너 켜기 <span class="hint tiny" style="display:block;margin:0">끄면 최종 영상에 훅 배너가 빠집니다 (기본 켜짐)</span></span>
            </label>
          </div>
          <div class="viral-tone-box">
            <div class="viral-preview" title="최종 영상 오프닝 2단 훅 배너 미리보기">
              <div class="vp-main1">${esc(tone.main1 || '오프닝 메인 카피')}</div>
              ${tone.main2 ? `<div class="vp-main2">${esc(tone.main2)}</div>` : ''}
              <div class="vp-pill">${esc(tone.sub || '서브 훅 카피 (예: 1박 이 가격 실화..??)')}</div>
            </div>
            <div class="viral-check">
              <b>🔥 바이럴 톤 체크 <span class="hint tiny" style="display:inline;font-weight:600">@travel___note 궁금증 후킹형 기준</span></b>
              <ul>
                ${toneRow(tone.titleOk, `2단 훅 배너 메인 카피 ${tone.titleOk ? '설정됨' : '비어 있음'}`)}
                ${toneRow(tone.subOk, `서브 알약 카피 ${tone.subOk ? '설정됨' : '비어 있음'}`)}
                ${toneRow(tone.bannedHits.length === 0, `브로셔 문체(있습니다·제공합니다·위치한) ${tone.bannedHits.length ? tone.bannedHits.length + '건 발견 — 구어체로 바꿔주세요' : '0건'}`)}
                ${toneRow(tone.leaked.length === 0, `숙소명·지역 노출 ${tone.leaked.length ? tone.leaked.length + '줄 — 끝까지 숨겨주세요' : '없음'}`)}
                ${toneRow(tone.plain.length > 0 && tone.ideal >= Math.ceil(tone.plain.length * 0.6), `10~18자 임팩트 구어체 ${tone.ideal}/${tone.plain.length}줄 (24자 이하 ${tone.okLen}줄)`)}
                ${toneRow(tone.hl > 0, `노란 강조 키워드·숫자 ${tone.hl}줄`)}
                ${toneRow(tone.cta, '엔딩 댓글·저장 유도 CTA')}
              </ul>
            </div>
          </div>
        </div>

        <div class="lines-editor" id="lines-editor">
          ${lines.length ? lines.map((ln, i) => {
            const cutPh = (p.photos || []).find((x) => x.id === ln.photo_id);
            return `
            <div class="line-row type-${esc(ln.type || 'body')}" data-idx="${i}">
              <select class="input line-type" data-action="line-type" title="문장 역할">
                ${Object.entries(TYPE_LABELS).map(([k, v]) => `<option value="${k}" ${(ln.type || 'body') === k ? 'selected' : ''}>${v}</option>`).join('')}
              </select>
              <div class="line-main">
                ${cutPh ? `<span class="line-cut" title="이 줄은 ${cutPh.order}번 컷 화면과 1:1 동기화됩니다 (${esc(cutPh.caption_hint || cutPh.scene_type || '')})">컷 ${cutPh.order}${cutPh.caption_hint ? ` · ${esc(cutPh.caption_hint)}` : ''}</span>` : ''}
                <textarea class="line-text" rows="1" data-action="line-text" placeholder="대본 문장을 입력하세요">${esc(ln.text || '')}</textarea>
              </div>
              <div class="line-actions">
                <button class="icon-btn" data-action="line-up" title="위로">↑</button>
                <button class="icon-btn" data-action="line-down" title="아래로">↓</button>
                <button class="icon-btn del" data-action="line-del" title="삭제">✕</button>
              </div>
            </div>`;
          }).join('') : `<div class="empty-state" style="padding:24px"><div class="es-ico">✍️</div><div class="es-title">대본이 아직 없습니다</div>[대본 다시 생성]을 눌러 보세요.</div>`}
        </div>
        <div class="btn-row" style="margin-top:10px">
          <button class="btn sm" data-action="add-line">＋ 문장 추가</button>
          <button class="btn sm" data-action="copy-script">📋 대본 복사</button>
          <span class="hint" style="margin:0">수정 내용은 자동 저장됩니다</span>
        </div>
        <div class="hashtag-row">
          <label class="field-label" style="margin:0;white-space:nowrap" for="hashtags-input">#️⃣ 해시태그</label>
          <input id="hashtags-input" class="input" type="text" value="${esc((s.hashtags || []).join(' '))}" placeholder="#여수여행 #숙소추천 ...">
        </div>

        <div class="captions-box">
          <div class="field-label" style="margin-top:16px">📱 플랫폼별 업로드 캡션 <span class="hint tiny" style="display:inline;font-weight:600">— 핵심 해시태그 6~8개 포함 · 원클릭 복사</span></div>
          ${platforms.some(([k]) => captions[k]) ? `<div class="caption-grid">${platforms.map(([k, label, ico]) => {
            const c = captions[k];
            if (!c) return '';
            const full = captionTexts[k] || ((c.caption || '') + '\n\n' + (c.hashtags || []).join(' ')).trim();
            return `<div class="caption-card">
              <div class="caption-head"><b>${ico} ${esc(label)}</b><button class="btn sm" data-action="copy-caption" data-platform="${k}">📋 캡션 복사</button></div>
              <div class="caption-text">${esc(c.caption || '')}</div>
              <div class="caption-tags">${(c.hashtags || []).map((tg) => `<span class="htag">${esc(tg)}</span>`).join('')}</div>
            </div>`;
          }).join('')}</div>` : `<p class="hint">대본을 생성하면 인스타그램 릴스·틱톡·유튜브 쇼츠용 캡션과 해시태그가 함께 만들어져요.</p>`}
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <div>
            <h2 class="card-title">🎙️ TTS · 자막 스타일 · 카라오케</h2>
            <p class="card-sub">Edge-TTS 무료 기본 탑재 · 언어 ${lm.flag} ${esc(lm.label)} (${lm.short}) — ${lang === 'en' ? 'en-US-AriaNeural 등 영어 음성' : lang === 'ja' ? 'ja-JP-NanamiNeural 등 일본어 음성' : 'ko-KR-SunHiNeural 등 한국어 음성'}</p>
          </div>
        </div>
        <div class="tts-controls">
          <div class="substyle-box">
            <span class="field-label" style="margin:0 0 6px">🎨 자막 스타일 프리셋 4종</span>
            <div class="pills">
              ${subStyles.map((x) => `<button class="pill ${subStyle === x.id ? 'active' : ''}" data-action="pick-subtitle-style" data-style="${x.id}" title="${esc(x.desc)}${x.id === subStyle ? ' · ' + esc(s.subtitle_style || '') : ''}">${x.icon || ''} ${esc(x.label)}</button>`).join('')}
            </div>
            <label class="check-row" style="margin-top:8px">
              <input id="tts-karaoke" type="checkbox" ${karaokeOn ? 'checked' : ''}>
              <span>단어별 카라오케 자막 <span class="hint tiny" style="display:block;margin:0">ASS \k 태그 — 현재 읽히는 단어가 흰색→노랑/코랄로 색반전됩니다 (음성 재생성 없이 즉시 반영)</span></span>
            </label>
          </div>
          <div>
            <label class="field-label" for="tts-voice">목소리 (${lm.short})</label>
            <select id="tts-voice" class="input">
              ${voices.map((v) => `<option value="${v.id}" ${t.voice === v.id ? 'selected' : ''}>${esc(v.label)}</option>`).join('')}
            </select>
          </div>
          <div>
            <label class="field-label" for="tts-rate">재생 속도 <span style="color:var(--muted);font-weight:600">(기본 1.2x)</span></label>
            <div class="range-row">
              <input id="tts-rate" type="range" min="0.8" max="1.6" step="0.05" value="${rate}">
              <span id="tts-rate-val" class="range-val">${rate.toFixed(2)}x</span>
            </div>
          </div>
          <label class="check-row">
            <input id="tts-silence" type="checkbox" ${t.remove_silence !== false ? 'checked' : ''}>
            <span>문장 사이 묵음·쉼 구간 자동 제거 <span class="hint tiny" style="display:block;margin:0">ffmpeg silenceremove — 긴 정적을 걷어내고 짧은 간격(0.12초)으로 붙여요</span></span>
          </label>
          <div>
            <label class="field-label" for="tts-maxchars">한 줄 자막 글자 수 <span style="color:var(--muted);font-weight:600">(14~16자 내외 권장)</span></label>
            <div class="range-row">
              <input id="tts-maxchars" type="range" min="10" max="20" step="1" value="${maxChars}">
              <span id="tts-maxchars-val" class="range-val">${maxChars}자</span>
            </div>
          </div>
          <button class="btn primary big" data-action="generate-audio" style="width:100%">🎙️ 음성·자막 생성</button>
          ${t.stale ? `<div class="banner warn" style="margin:0"><span>⚠️</span><div>대본이 수정되었습니다. <b>[음성·자막 생성]</b>을 다시 실행하면 음성과 자막에 반영돼요.</div></div>` : ''}
        </div>

        ${t.audio_url ? `
        <div class="audio-box" style="margin-top:14px">
          <div class="card-head" style="margin-bottom:8px">
            <div><b style="font-size:13.5px">🔊 생성된 음성</b> <span class="hint" style="margin:0">${Number(t.duration || 0).toFixed(1)}초 · ${esc(t.voice || '')} · ${Number(t.rate || 1.2).toFixed(2)}x</span></div>
            <div class="btn-row">
              <a class="btn sm" href="${p.urls.srt}" download>SRT</a>
              <a class="btn sm" href="${p.urls.ass}" download>ASS</a>
            </div>
          </div>
          <audio controls src="${t.audio_preview_url || t.audio_url}"></audio>
          <div class="field-label" style="margin-top:10px">한 줄 자막 미리보기 <span style="color:var(--muted);font-weight:600">(${cues.length}개 cue · 한 줄 ${Number(t.max_chars) || maxChars}자 기준${karaokeOn ? ' · 카라오케 ON' : ''} · ${esc((subStyles.find((x) => x.id === subStyle) || {}).label || subStyle)})</span></div>
          <div class="cue-list">
            ${cues.map((c) => `<div class="cue-item"><span class="cue-time">${fmtClock(c.start)} → ${fmtClock(c.end)}</span><span class="cue-text">${esc(c.text)}</span></div>`).join('')}
          </div>
        </div>` : ''}
      </section>
    </div>

    ${graphicsPanel()}

    <div class="btn-row" style="margin-top:16px">
      <button class="btn" data-action="go-step" data-stage="video">← 영상실</button>
      <button class="btn primary big" data-action="go-step" data-stage="final" ${t.audio_file ? '' : 'disabled title="먼저 음성·자막을 생성하세요"'}>완성본실로 →</button>
    </div>
    `;
  }

  function autoGrow(el) {
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight + 2, 220) + 'px';
  }

  // ================================================================ STEP 5: 완성본실
  function safeZoneOverlay() {
    // 릴스/틱톡 앱 UI가 영상을 가리는 위치를 반투명 가이드로 보여 준다 (1080×1920 기준 비율)
    return `<div class="sz-overlay" aria-hidden="true">
      <div class="sz-top"><span>상단 UI 영역</span></div>
      <div class="sz-guide sz-guide-top"><span>안전 여백</span></div>
      <div class="sz-right">
        <div class="sz-icon">❤️<small>좋아요</small></div>
        <div class="sz-icon">💬<small>댓글</small></div>
        <div class="sz-icon">📤<small>공유</small></div>
        <div class="sz-icon">⋯</div>
      </div>
      <div class="sz-guide sz-guide-sub"><span>자막 세이프라인 (하단 380px)</span></div>
      <div class="sz-bottom"><span>하단 캡션·계정 UI 세이프존 (약 320px)</span></div>
    </div>`;
  }

  function viewFinal() {
    const p = state.project;
    const f = p.final || null;
    const t = p.tts || {};
    const s = p.script || {};
    const clips = (p.video && p.video.clips) || [];
    const sel = selectedPhotos().length;
    const lines = s.lines || [];
    const cues = t.cues || [];
    const ready = Boolean(t.audio_file);
    const ttsOk = ready && !t.stale;
    const bgm = (t.bgm && typeof t.bgm === 'object') ? t.bgm : { kind: 'none' };
    const bgmPresets = (state.settings && state.settings.bgm_presets) || DEFAULT_BGM_PRESETS;
    const bgmKind = bgm.kind || 'none';
    const bgmPresetMeta = bgmPresets.find((x) => x.id === bgmKind) || {};
    const bgmPreview = bgm.preview_url || (bgmPresetMeta.builtin ? `/api/bgm/preview/${bgmKind}` : null);
    const bgmBpm = Number(bgm.effective_bpm || (bgmKind === 'custom' ? bgm.bpm : bgmPresetMeta.bpm) || 0);
    const bgmBpmSource = bgm.bpm_source === 'manual' ? '수동 보정' : (bgm.bpm_source === 'auto' ? '자동 추정' : '프리셋');
    const bgmBpmAuto = Number(bgm.bpm_auto || 0);
    const sfxSaved = (f && f.sfx_kind) || (p.video && p.video.sfx_kind) || 'whoosh';
    const sfxCur = (state.finalOpts.sfx && sfxPresets().some((x) => x.id === state.finalOpts.sfx)) ? state.finalOpts.sfx : (sfxPresets().some((x) => x.id === sfxSaved) ? sfxSaved : 'whoosh');
    const chk = (ok, label) => `<li class="${ok ? 'ok' : ''}"><span class="mk">${ok ? '✓' : ''}</span>${label}</li>`;
    return `
    <div class="stage-head">
      <div>
        <div class="stage-kicker">STEP 5 · 완성본실</div>
        <h1>🎬 최종 영상 합성</h1>
        <p>클립 연결 + TTS 음성 + BGM + <b>2단 대비 오프닝 훅 배너</b> + <b>노란 키워드 강조</b> 한 줄 자막 번인 + 우측 상단 <b>광고</b> 표시 + 상단 <b>코랄 진행 바</b> + 컷 전환 <b>우쉬 효과음</b> → 1080×1920 H.264 MP4</p>
      </div>
    </div>

    <div class="final-layout">
      <div class="phone-col">
        <div class="sz-toolbar">
          <button class="btn sm sz-toggle ${state.safeZonePreview ? 'active' : ''}" data-action="toggle-safezone" ${f && f.url ? '' : 'disabled'}
            title="릴스/틱톡 앱의 좋아요·댓글·하단 캡션 UI가 영상을 가리는 위치를 미리보기">📱 릴스/틱톡 UI 세이프존 미리보기 ${state.safeZonePreview ? 'ON' : 'OFF'}</button>
        </div>
        <div class="phone-frame">
          <div class="phone-notch"></div>
          <div class="phone-screen">
            ${f && f.url
              ? `<video src="${f.url}" controls playsinline preload="metadata"></video>${state.safeZonePreview ? safeZoneOverlay() : ''}`
              : `<div class="phone-empty"><div><div class="big-ico">📱</div><div style="font-weight:800;color:#dbe7f0">완성본 미리보기</div><div style="font-size:12.5px;margin-top:4px">[최종 영상 합성]을 누르면 여기에 9:16 세로 영상이 나타나요.</div></div></div>`}
          </div>
        </div>
      </div>

      <div class="stack">
        <section class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">합성 옵션</h2>
              <p class="card-sub">${sel}컷 · 대본 ${lines.length}줄 · 음성 ${t.duration ? Number(t.duration).toFixed(1) + '초' : '없음'} · 자막 ${cues.length}개 cue</p>
            </div>
          </div>
          <div class="compose-options">
            <label class="opt-card"><input type="checkbox" id="opt-subs" ${state.finalOpts.burn ? 'checked' : ''}>
              <div><b>한 줄 자막 번인</b><span>선택한 자막 스타일 <b>${esc(subtitleStyles().find((x) => x.id === (t.subtitle_style || 'travelnote'))?.label || '트래블노트 노랑강조')}</b> · 카라오케 <b>${t.karaoke !== false ? 'ON' : 'OFF'}</b> — 핵심 숫자·키워드와 **강조**는 강조색으로 번인 · 하단 UI 세이프존 위(MarginV 380)</span></div></label>
            <label class="opt-card"><input type="checkbox" id="opt-ad" ${state.finalOpts.ad ? 'checked' : ''}>
              <div><b>우측 상단 <code>광고</code> 표시</b><span>대가성 표시 자동 삽입 — 상단 UI를 피한 안전 여백(x=W-w-44, y=96)</span></div></label>
            <label class="opt-card"><input type="checkbox" id="opt-hint" ${state.finalOpts.hint ? 'checked' : ''}>
              <div><b>📍 컷 포인트 태그</b><span>사진방에서 적은 컷 한 줄 메모를 각 컷이 보이는 동안 좌상단 미니 배지(예: ● 실내 온수풀)로 표시</span></div></label>
            <label class="opt-card"><input type="checkbox" id="opt-progress" ${state.finalOpts.progress ? 'checked' : ''}>
              <div><b>상단 진행 바 (Progress Bar)</b><span>화면 맨 위(y=0, 높이 6px)에 영상 진행률만큼 차오르는 코랄색 프로그레스 바 — 100만 뷰 릴스 스타일</span></div></label>
            <label class="opt-card"><input type="checkbox" id="opt-whoosh" ${state.finalOpts.whoosh ? 'checked' : ''}>
              <div><b>컷 전환 효과음 (SFX)</b><span>컷이 바뀔 때마다 전환 효과음을 낮은 볼륨(-22dB)으로 믹싱 — 종류 선택(우쉬·팝·딩·클릭·없음)</span></div></label>
            <div class="opt-card sfx-row">
              <div><b>🔊 전환 효과음 종류</b><span>우쉬(기본) · 팝 · 딩 · 클릭 · 없음</span></div>
              <select id="opt-sfx" class="input" style="max-width:220px">
                ${sfxPresets().map((x) => `<option value="${x.id}" ${sfxCur === x.id ? 'selected' : ''} title="${esc(x.desc || '')}">${esc(x.label)}</option>`).join('')}
              </select>
            </div>
          </div>

          <div class="bgm-box">
            <div class="field-label" style="margin:0">🎵 배경음악 (BGM) <span class="hint tiny" style="display:inline;font-weight:600">— 음성 위에 자동 -18dB 믹싱 + 끝부분 페이드아웃 · BGM 팩 6종(BPM·무드 태그)</span></div>
            <div class="pills" style="margin-top:8px">
              ${bgmPresets.map((x) => `<button class="pill ${bgmKind === x.id ? 'active' : ''}" data-action="pick-bgm" data-bgm="${x.id}" title="${esc(x.desc)}${x.bpm ? ` · ${x.bpm} BPM · ${x.mood}` : (x.mood ? ` · ${x.mood}` : '')}">${esc(x.label)}${x.bpm ? ` <span class="hint tiny" style="margin:0">${x.bpm}BPM</span>` : ''}</button>`).join('')}
              ${bgmKind === 'custom' ? '<span class="pill active">🎵 내 BGM</span>' : ''}
            </div>
            ${bgmKind !== 'none' ? `<p class="hint tiny bgm-bpm-line" style="margin:8px 0 0">${bgmKind === 'custom'
              ? `🥁 BPM <b>${bgmBpm > 0 ? bgmBpm : '?'}</b> <span class="muted">(${bgmBpmSource}${bgm.confidence || bgm.bpm_confidence ? ' · 신뢰도 ' + Number(bgm.confidence || bgm.bpm_confidence).toFixed(2) : ''}${bgmBpmAuto > 0 && bgm.bpm_source === 'manual' ? ` · 자동 추정 ${bgmBpmAuto}` : ''})</span>
                ${bgmBpm > 0 ? '' : ' — BPM을 직접 입력하거나 다시 업로드해 주세요.'}`
              : `🥁 ${bgmPresetMeta.bpm ? `<b>${bgmPresetMeta.bpm} BPM</b> · ` : '비트 없음 · '}${esc(bgmPresetMeta.mood || '')}`}</p>` : ''}
            ${bgmKind === 'custom' ? `<div class="btn-row" style="margin-top:8px">
              <label class="hint tiny" style="margin:0;display:flex;align-items:center;gap:6px">🥁 BPM 수동 보정
                <input id="bgm-bpm-input" class="input" type="number" step="0.1" min="40" max="220" value="${bgmBpm > 0 ? bgmBpm : ''}" placeholder="예: 124" style="width:110px"></label>
              <button class="btn sm" data-action="apply-bgm-bpm">적용</button>
              <button class="btn sm" data-action="reset-bgm-bpm" title="업로드 시 자동 추정한 BPM으로 되돌립니다">↺ 자동 추정값</button>
            </div>` : ''}
            <div class="btn-row" style="margin-top:8px">
              <button class="btn sm" data-action="pick-bgm-file">📁 내 BGM 업로드 (.mp3 / .wav)</button>
              <span class="hint tiny" style="margin:0">${bgmKind === 'custom' && bgm.file ? esc(bgm.file) : '무료 내장 BGM은 ffmpeg로 자동 생성·캐시 · 업로드 시 BPM 자동 추정'}</span>
              <input type="file" id="bgm-file-input" accept=".mp3,.wav,audio/mpeg,audio/wav" hidden>
            </div>
            ${bgmPreview ? `<audio class="bgm-preview" controls preload="none" src="${bgmPreview}"></audio>` : ''}
          </div>

          ${ready ? '' : '<div class="banner warn"><span>⚠️</span><div>대본실에서 <b>[음성·자막 생성]</b>을 먼저 실행해 주세요.</div></div>'}
          <button class="btn primary big" style="width:100%" data-action="compose-final" ${ready ? '' : 'disabled'}>${f && f.url ? '🔄 다시 합성하기' : '🎬 최종 영상 합성'}</button>

          <ul class="checklist" style="margin-top:14px">
            ${chk(sel > 0, `사진 확정 (${sel}컷 선택)`)}
            ${chk(clips.length > 0, `영상 클립 (${clips.length}개)`)}
            ${chk(lines.length > 0, `대본 (${lines.length}줄)`)}
            ${chk(ttsOk, `음성 · 자막 (${t.duration ? Number(t.duration).toFixed(1) + '초' : '미생성'}${t.stale ? ' · 대본 수정됨' : ''})`)}
          </ul>
        </section>

        ${f && f.url ? `
        <section class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">✅ 완성본 준비됨</h2>
              <p class="card-sub">${fmtDate(f.created_at)} · 합성 ${Number(f.render_seconds || 0)}초 소요</p>
            </div>
          </div>
          <div class="stat-grid">
            <div class="stat"><div class="k">해상도</div><div class="v">${f.width}×${f.height}</div></div>
            <div class="stat"><div class="k">길이</div><div class="v">${Number(f.duration || 0).toFixed(1)}초</div></div>
            <div class="stat"><div class="k">코덱</div><div class="v">${esc(String(f.video_codec || 'h264').toUpperCase())} · ${esc(String(f.audio_codec || 'aac').toUpperCase())}</div></div>
            <div class="stat"><div class="k">파일 크기</div><div class="v">${(Number(f.size || 0) / 1024 / 1024).toFixed(1)}MB</div></div>
          </div>
          <p class="hint tiny" style="margin:-4px 0 10px">적용된 옵션 · 화면-자막 <b>${f.sync ? '1:1 동기화' : '기본 배분'}</b>${(f.transitions && f.transitions.length) ? ` · 전환 <b>${esc(f.transitions.join(' → '))}</b>` : ''} · 컷 포인트 태그 <b>${f.show_hint_tags ? 'ON' : 'OFF'}</b> · 상단 진행 바 <b>${f.show_progress ? 'ON' : 'OFF'}</b> · 전환 효과음 <b>${f.sfx_kind && f.sfx_kind !== 'none' ? esc(((sfxPresets().find((x) => x.id === f.sfx_kind) || {}).label) || f.sfx_kind) : '없음'}</b> · 컷 리듬 <b>${esc((((state.settings && state.settings.pacings) || DEFAULT_PACINGS).find((x) => x.id === f.pacing) || {}).label || f.pacing || '-')}</b> · 색감 <b>${esc((((state.settings && state.settings.color_grades) || DEFAULT_GRADES).find((x) => x.id === f.color_grade) || {}).label || f.color_grade || '-')}</b> · 오프닝 2단 훅 배너 <b>${f.hook_banner ? 'ON' : 'OFF'}${f.hook_title ? ' (' + esc(f.hook_title) + (f.hook_sub ? ' / ' + esc(f.hook_sub) : '') + ')' : ''}</b> · BGM <b>${esc(f.bgm_kind && f.bgm_kind !== 'none' ? (bgmPresets.find((x) => x.id === f.bgm_kind) || {}).label || f.bgm_kind : '없음')}</b>${f.bgm_kind && f.bgm_kind !== 'none' ? ' · ' + Number(f.bgm_volume_db || -18) + 'dB' + (Number(f.bgm_bpm) > 0 ? ' · ' + Number(f.bgm_bpm) + 'BPM' : '') : ''}${f.beat_snap && f.beat_snap.applied ? ' · 비트 맞춤 <b>' + Number(f.beat_snap.beats) + '박 경계 ON</b>' : ''} · 자막 <b>${esc(((subtitleStyles().find((x) => x.id === f.subtitle_style) || {}).label) || f.subtitle_style || '-')}</b> · 카라오케 <b>${f.karaoke ? 'ON' : 'OFF'}</b> · 언어 <b>${esc(langMeta(f.language || 'ko').short)}</b>${(f.clip_audio && f.clip_audio.clips && f.clip_audio.clips.length) ? ` · 클립 원음 <b>ON (${f.clip_audio.clips.map((n) => '#' + n).join(', ')} · ${Number(f.clip_audio.duck_db || -10)}dB)</b>` : ''}${(f.graphics && f.graphics.length) ? ` · 정보 그래픽 <b>${f.graphics.map((g) => esc((graphicTemplates().find((t) => t.id === g.template) || {}).label || g.template)).join(', ')}</b>` : ''}</p>
          <div class="btn-row">
            <a class="btn primary big" href="${p.urls.download_final}" download>⬇ MP4 다운로드</a>
            <a class="btn coral" href="${p.urls.cover}" download title="완성 MP4에서 추출한 1080×1920 커버 썸네일 PNG">🖼️ 썸네일 PNG 저장</a>
            <a class="btn coral" href="${p.urls.package}" download title="완성 MP4 + 커버 PNG + metadata.txt(캡션·해시태그·훅) 묶음 ZIP">📦 업로드 패키지 ZIP</a>
            <button class="btn" data-action="copy-script">📋 대본 복사</button>
            <button class="btn" data-action="copy-hashtags">#️⃣ 해시태그 복사</button>
            <a class="btn" href="${p.urls.srt}" download>SRT 자막</a>
            <a class="btn" href="${p.urls.ass}" download>ASS 자막</a>
          </div>
          <p class="hint tiny" style="margin:8px 0 0">📦 업로드 패키지에는 <b>완성 MP4 · cover.png(1080×1920) · metadata.txt</b>(오프닝 훅·대본·해시태그·플랫폼별 캡션·적용 옵션)가 들어 있습니다.</p>
        </section>` : ''}

        <div class="btn-row">
          <button class="btn" data-action="go-step" data-stage="script">← 대본실</button>
        </div>
      </div>
    </div>
    `;
  }

  // ================================================================ modals
  function renderModal() {
    const root = $('#modal-root');
    if (!state.modal) {
      root.innerHTML = '';
      document.body.style.overflow = '';
      return;
    }
    document.body.style.overflow = 'hidden';
    if (state.modal === 'archive') root.innerHTML = archiveModal();
    else if (state.modal === 'settings') root.innerHTML = settingsModal();
  }

  function archiveModal() {
    const items = state.projects || [];
    return `<div class="modal-backdrop" data-action="modal-backdrop">
      <div class="modal">
        <div class="modal-head">
          <h2>🗂️ 완성 보관함 <span class="count-pill">${items.length}</span></h2>
          <div class="btn-row">
            <button class="btn primary sm" data-action="archive-new">＋ 새 프로젝트</button>
            <button class="btn ghost sm" data-action="sample" title="샘플 여수 오션뷰 풀빌라로 전체 흐름 체험">✨ 샘플 데모</button>
            <button class="close-btn" data-action="close-modal" title="닫기">✕</button>
          </div>
        </div>
        <div class="modal-body">
          ${items.length ? `<div class="archive-grid">${items.map(archiveCard).join('')}</div>`
            : `<div class="empty-state"><div class="es-ico">🗂️</div><div class="es-title">아직 보관된 프로젝트가 없어요</div>‘＋ 새 프로젝트’로 빈 분석실에서 시작하거나 ‘✨ 샘플 데모’로 전체 흐름을 체험해 보세요.</div>`}
        </div>
      </div>
    </div>`;
  }

  function archiveCard(it) {
    return `<div class="archive-card">
      <div class="archive-thumb">
        ${it.thumb ? `<img src="${it.thumb}" alt="" loading="lazy">` : ''}
        <span class="stage-badge">${esc(STAGE_LABELS[it.stage] || it.stage)}</span>
        ${it.has_final ? `<span class="dur-badge">▶ ${Number(it.final_duration || 0).toFixed(1)}초</span>` : ''}
      </div>
      <div class="archive-info">
        <div class="t">${esc(it.title)}</div>
        <div class="m">${fmtDate(it.updated_at)} · 사진 ${it.photo_count}장 · 선택 ${it.selected_count}컷</div>
      </div>
      <div class="archive-actions">
        <button class="btn primary sm" data-action="archive-open" data-id="${it.id}">열기</button>
        ${it.has_final ? `<a class="btn sm" href="${it.final_file}" download>⬇ MP4</a>` : ''}
        <button class="btn danger sm" data-action="archive-delete" data-id="${it.id}">삭제</button>
      </div>
    </div>`;
  }

  function openSettings() {
    const s = state.settings;
    if (!s) { toast('설정을 불러오지 못했습니다.', 'error'); return; }
    state.settingsDraft = {
      api_keys: {},
      clear_keys: [],
      video_provider: s.video_provider,
      llm_provider: s.llm_provider,
      tts_provider: s.tts_provider,
      openai_model: s.openai_model,
      gemini_model: s.gemini_model,
      veo_model: s.veo_model,
      default_voice: s.default_voice,
      default_rate: s.default_rate,
      remove_silence: s.remove_silence,
      max_chars: s.max_chars,
    };
    state.modal = 'settings';
    renderModal();
  }

  function keyRow(name) {
    const meta = state.settings.keys[name];
    const draft = state.settingsDraft;
    const cleared = draft.clear_keys.includes(name);
    const entered = draft.api_keys[name] || '';
    const configured = meta.configured && !cleared;
    const status = entered ? '새 키 입력됨' : configured ? `설정됨 · ${meta.masked}${meta.source === '.env' ? ' (.env)' : ''}` : cleared && meta.configured ? '지우기 예정' : '미설정';
    const on = Boolean(entered) || configured;
    return `<div class="key-row">
      <div class="key-head">
        <label>${esc(meta.label)}</label>
        <span class="key-status ${on ? 'on' : ''}">${esc(status)}</span>
      </div>
      <div class="key-input-row">
        <input class="input" type="password" autocomplete="off" spellcheck="false" data-key-input="${name}"
          value="${esc(entered)}"
          placeholder="${configured ? '변경하려면 새 키 입력 (' + esc(meta.masked) + ')' : 'API 키를 입력하세요'}">
        ${(meta.configured || entered) ? `<button class="btn sm" data-action="clear-key" data-key="${name}">지우기</button>` : ''}
      </div>
      <div class="key-hint">${esc(meta.hint)}</div>
    </div>`;
  }

  function settingsModal() {
    const d = state.settingsDraft;
    const s = state.settings;
    const voices = s.voices || [];
    return `<div class="modal-backdrop" data-action="modal-backdrop">
      <div class="modal">
        <div class="modal-head">
          <h2>⚙️ 설정 · API 키</h2>
          <button class="close-btn" data-action="close-modal" title="닫기">✕</button>
        </div>
        <div class="modal-body">
          <div class="banner info"><span>🔐</span><div>키는 이 PC의 <code>data/settings.json</code> 에만 저장되고 화면에는 마스킹해서 보여 줍니다. 프로젝트 루트의 <code>.env</code> 파일에 적어도 동일하게 인식돼요. 키가 없어도 <b>무료 엔진</b>으로 전체 흐름이 동작합니다.</div></div>

          <div class="settings-section">
            <h3>🎞️ 영상 생성 (Image-to-Video)</h3>
            <p class="sec-sub">기본은 무료 FFmpeg Ken Burns 엔진입니다. 키를 넣으면 영상실에서 Google Veo · Kling · Runway 로 전환할 수 있어요.</p>
            ${keyRow('google_veo')}
            <div class="grid-3" style="margin-bottom:12px">
              <div><label class="field-label">Veo 모델</label><input class="input" data-setting-field="veo_model" value="${esc(d.veo_model || '')}"></div>
            </div>
            ${keyRow('kling_access_key')}
            ${keyRow('kling_secret_key')}
            ${keyRow('runway')}
          </div>

          <div class="settings-section">
            <h3>✍️ 대본 LLM</h3>
            <p class="sec-sub">기본은 무료 백코치 공식 템플릿입니다. 키를 넣으면 대본실에서 OpenAI / Gemini 로 전환할 수 있어요.</p>
            <div class="banner info" style="margin-bottom:12px"><span>💡</span><div><b>팁:</b> Google AI Studio 무료 Gemini API 키만 넣어도 AI가 사진을 직접 보고 대본을 써줍니다</div></div>
            ${keyRow('openai')}
            ${keyRow('gemini')}
            <div class="grid-3">
              <div><label class="field-label">OpenAI 모델</label><input class="input" data-setting-field="openai_model" value="${esc(d.openai_model || '')}"></div>
              <div><label class="field-label">Gemini 모델</label><input class="input" data-setting-field="gemini_model" value="${esc(d.gemini_model || '')}" placeholder="gemini-3.5-flash-lite"></div>
            </div>
            <p class="hint tiny" style="margin:6px 0 0">기본 <b>gemini-3.5-flash-lite</b> — 신규 Google AI Studio 키에서 구 모델(gemini-2.5-flash 등)이 HTTP 404를 내면 <b>gemini-3.5-flash-lite → gemini-2.5-flash → gemini-2.0-flash</b> 순서로 자동 폴백 재시도합니다.</p>
          </div>

          <div class="settings-section">
            <h3>🎙️ 한국어 TTS</h3>
            <p class="sec-sub">Edge-TTS(선혜·인준·현수)가 무료 기본으로 탑재되어 있습니다. 아래 키는 Typecast · ElevenLabs 연결 슬롯입니다.</p>
            ${keyRow('typecast')}
            ${keyRow('elevenlabs')}
          </div>

          <div class="settings-section">
            <h3>🎛️ 기본값</h3>
            <div class="grid-3">
              <div>
                <label class="field-label">기본 목소리</label>
                <select class="input" data-setting-field="default_voice">
                  ${voices.map((v) => `<option value="${v.id}" ${d.default_voice === v.id ? 'selected' : ''}>${esc(v.label)}</option>`).join('')}
                </select>
              </div>
              <div>
                <label class="field-label">기본 속도 (배)</label>
                <input class="input" type="number" step="0.05" min="0.7" max="1.8" data-setting-field="default_rate" value="${esc(d.default_rate)}">
              </div>
              <div>
                <label class="field-label">한 줄 자막 글자 수</label>
                <input class="input" type="number" step="1" min="8" max="22" data-setting-field="max_chars" value="${esc(d.max_chars)}">
              </div>
            </div>
            <label class="check-row" style="margin-top:12px">
              <input type="checkbox" data-setting-field="remove_silence" ${d.remove_silence ? 'checked' : ''}>
              <span>문장 사이 묵음·쉼 구간 자동 제거를 기본으로 켜기</span>
            </label>
          </div>

          <div class="hint" style="margin-bottom:12px">.env 예시 · <code>GOOGLE_API_KEY=...</code> <code>OPENAI_API_KEY=...</code> <code>GEMINI_API_KEY=...</code> <code>RUNWAY_API_KEY=...</code> <code>KLING_ACCESS_KEY=...</code> <code>KLING_SECRET_KEY=...</code></p></div>
          <div class="btn-row" style="justify-content:flex-end">
            <button class="btn" data-action="close-modal">취소</button>
            <button class="btn primary big" data-action="save-settings">💾 설정 저장</button>
          </div>
        </div>
      </div>
    </div>`;
  }

  // ================================================================ actions
  async function ensureProject() {
    if (state.project) return state.project;
    const r = await api('/api/projects', { method: 'POST', json: { title: '새 여행 쇼츠' } });
    setProject(r, 'analysis');
    await refreshProjects();
    return state.project;
  }

  async function createSample() {
    await withBusy('샘플 여수 오션뷰 풀빌라를 준비하고 있어요…', async () => {
      try {
        const r = await api('/api/projects/sample', { method: 'POST' });
        setProject(r.project, 'photos');
        state.modal = null;
        await refreshProjects();
        toast('샘플 준비 완료! 사진 7장이 추천 공식대로 선택되어 있어요.', 'success');
      } catch (e) { toast(e.message, 'error'); }
    });
    render({ keepScroll: false });
    window.scrollTo(0, 0);
  }

  async function analyzeUrl() {
    const url = ($('#url-input') && $('#url-input').value || '').trim();
    if (!url) { toast('숙소 URL을 입력해 주세요.', 'warn'); return; }
    try {
      await ensureProject();
    } catch (e) { toast(e.message, 'error'); return; }
    const memo = ($('#memo-input') && $('#memo-input').value || '').trim();
    await withBusy('숙소 페이지를 분석하고 있어요…', async () => {
      try {
        const r = await api(`/api/projects/${state.project.id}/analyze`, { method: 'POST', json: { url, memo } });
        updateProject(r.project);
        const res = r.result || {};
        if (res.blocked) toast('🚫 봇 차단 사이트예요. 사진 업로드 + 특징 메모로 이어가세요.', 'warn', 6000);
        else if (res.status === 'ok') toast(`✅ 분석 완료! 사진 ${(r.project.photos || []).length}장을 모았습니다.`, 'success');
        else if (res.status === 'empty') toast(res.message || '사진을 찾지 못했어요. 직접 업로드해 주세요.', 'warn', 6000);
        else toast(res.message || '분석에 실패했어요.', 'error', 6000);
        await refreshProjects();
      } catch (e) { toast(e.message, 'error', 6000); }
    });
    render();
  }

  async function handleFiles(fileList) {
    const files = Array.from(fileList || []).filter((f) => /^image\//.test(f.type) || /\.(jpe?g|png|webp)$/i.test(f.name) || isVideoFile(f));
    if (!files.length) { toast('사진 또는 동영상(.mp4/.mov/.webm) 파일만 업로드할 수 있어요.', 'warn'); return; }
    const vidCount = files.filter(isVideoFile).length;
    const imgCount = files.length - vidCount;
    const label = `${imgCount ? `사진 ${imgCount}장` : ''}${imgCount && vidCount ? '·' : ''}${vidCount ? `동영상 클립 ${vidCount}개` : ''}`;
    showBusy(`${label}를 업로드하고 있어요…`);
    try {
      await ensureProject();
      const fd = new FormData();
      files.forEach((f) => fd.append('files', f));
      const memoEl = $('#memo-input');
      if (memoEl) fd.append('memo', memoEl.value || '');
      const r = await api(`/api/projects/${state.project.id}/upload`, { method: 'POST', form: fd });
      updateProject(r.project);
      await refreshProjects();
      toast(`📸 ${label}가 추가되었습니다.`, 'success');
    } catch (e) {
      toast(e.message, 'error', 6000);
    } finally { hideBusy(); }
    render();
  }

  async function deletePhoto(id) {
    const p = state.project;
    if (!p || !id) return;
    try {
      const r = await api(`/api/projects/${p.id}/photos/${id}`, { method: 'DELETE' });
      updateProject(r.project);
      await refreshProjects();
      toast('🗑️ 사진을 삭제했습니다.', 'success', 2400);
    } catch (e) { toast(e.message, 'error'); }
    render();
  }

  // ---- v1.4.0: 드래그 순서 변경 즉시 저장 (POST /photos/reorder)
  async function reorderPhotos(photoIds) {
    const p = state.project;
    if (!p || !photoIds || !photoIds.length) return;
    try {
      const r = await api(`/api/projects/${p.id}/photos/reorder`, { method: 'POST', json: { photo_ids: photoIds } });
      updateProject(r.project);
      render();
    } catch (e) { toast('순서 저장 실패: ' + e.message, 'error', 5000); }
  }

  function photoById(id) {
    return (state.project && (state.project.photos || []).find((x) => x.id === id)) || null;
  }

  // ---- v1.4.0: Google Flow 프롬프트 생성 · 복사 · 결과 동영상 연결
  async function generateFlowPrompt(photoId) {
    const p = state.project;
    if (!p || !photoId) return;
    await withBusy('이 컷 이미지를 보고 Google Flow 프롬프트를 만들고 있어요…', async () => {
      try {
        const r = await api(`/api/projects/${p.id}/photos/${photoId}/flow-prompt`, { method: 'POST' });
        updateProject(r.project);
        if (r.notice) toast(`✨ Flow 프롬프트 생성 · ${r.notice}`, 'info', 6500);
        else toast('✨ Google Flow 프롬프트를 만들었어요. 📋 프롬프트 복사로 바로 붙여넣으세요.', 'success', 4000);
      } catch (e) { toast(e.message, 'error', 6500); }
    });
    render();
  }

  async function generateFlowPromptsAll() {
    const p = state.project;
    if (!p) return;
    const sel = selectedPhotos().map((x) => x.id);
    const all = (p.photos || []).map((x) => x.id);
    const ids = sel.length ? sel : all;
    if (!ids.length) { toast('먼저 사진을 추가해 주세요.', 'warn'); return; }
    await withBusy(`선택한 ${ids.length}개 컷의 Google Flow 프롬프트를 만들고 있어요…`, async () => {
      try {
        const r = await api(`/api/projects/${p.id}/flow-prompts`, { method: 'POST', json: { photo_ids: ids } });
        updateProject(r.project);
        if (r.notice) toast(`✨ ${r.count}개 컷 Flow 프롬프트 생성 완료 · ${r.notice}`, 'info', 7000);
        else toast(`✨ ${r.count}개 컷의 Google Flow 프롬프트를 만들었어요.`, 'success', 4200);
      } catch (e) { toast(e.message, 'error', 6500); }
    });
    render();
  }

  function copyFlowPrompt(photoId) {
    const ph = photoById(photoId);
    if (!ph || !ph.flow_prompt) { toast('먼저 ✨ Flow 프롬프트 생성을 해 주세요.', 'warn'); return; }
    copyText(ph.flow_prompt, '📋 Google Flow 프롬프트가 복사되었습니다. Google Flow에 붙여넣으세요.');
  }

  async function attachFlowVideo(photoId, file) {
    const p = state.project;
    if (!p || !photoId || !file) return;
    if (!/\.(mp4|mov|webm)$/i.test(file.name || '') && !/^video\/(mp4|quicktime|webm)$/i.test(file.type || '')) {
      toast('Flow 영상은 .mp4 / .mov / .webm 파일만 연결할 수 있어요.', 'warn'); return;
    }
    showBusy('Flow 영상을 이 컷에 연결하고 있어요…');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const r = await api(`/api/projects/${p.id}/photos/${photoId}/attach-video`, { method: 'POST', form: fd });
      updateProject(r.project);
      toast(`🎬 Flow 영상 연결 완료 (${Number(r.duration || 0).toFixed(1)}초) — 영상 생성·최종 합성 때 이 영상으로 9:16 세로 크롭·트리밍돼요.`, 'success', 4600);
    } catch (e) { toast(e.message, 'error', 6500); }
    finally { hideBusy(); }
    render();
  }

  async function detachFlowVideo(photoId) {
    const p = state.project;
    if (!p || !photoId) return;
    try {
      const r = await api(`/api/projects/${p.id}/photos/${photoId}/attach-video`, { method: 'DELETE' });
      updateProject(r.project);
      toast('Flow 영상 연결을 해제했어요. 원본 사진은 그대로 유지됩니다.', 'success', 3000);
    } catch (e) { toast(e.message, 'error'); }
    render();
  }

  async function saveMemo() {
    const memoEl = $('#memo-input');
    const memo = memoEl ? memoEl.value : '';
    try {
      if (!state.project) { await ensureProject(); }
      const r = await api(`/api/projects/${state.project.id}`, { method: 'PATCH', json: { title: state.project.title, memo } });
      updateProject(r.project);
      if (r.project.analysis && r.project.analysis.region) {
        toast(`💾 메모 저장됨 · 지역 추정: ${r.project.analysis.region}`, 'success');
      } else toast('💾 메모가 저장되었습니다.', 'success');
    } catch (e) { toast(e.message, 'error'); }
    render();
  }

  // ---- photos save
  function schedulePhotoSave(immediate = false) {
    clearTimeout(state.photoSaveTimer);
    const doSave = async () => {
      const p = state.project;
      if (!p) return;
      try {
        const payload = p.photos.map((x) => ({
          id: x.id, tag: x.tag, selected: x.selected, camera: x.camera, effect: x.effect,
          people: x.people, excluded: x.excluded, duration: x.duration,
          scene_type: x.scene_type || '기타', caption_hint: x.caption_hint || '', clip_engine: x.clip_engine || '',
          speed: Number(x.speed) || 1, clip_audio: x.clip_audio || '', enhance: Boolean(x.enhance),
        }));
        const r = await api(`/api/projects/${p.id}/photos`, { method: 'PATCH', json: { photos: payload } });
        if (state.project && state.project.id === r.project.id) {
          state.project.photos = r.project.photos;
          state.project.updated_at = r.project.updated_at;
        }
      } catch (e) { toast('사진 설정 저장 실패: ' + e.message, 'error'); }
    };
    if (immediate) return doSave();
    state.photoSaveTimer = setTimeout(doSave, 380);
  }

  function reindexPhotos() {
    (state.project.photos || []).forEach((p, i) => { p.order = i + 1; });
  }

  function movePhoto(fromId, toId) {
    const photos = state.project.photos || [];
    const from = photos.findIndex((p) => p.id === fromId);
    const to = photos.findIndex((p) => p.id === toId);
    if (from < 0 || to < 0 || from === to) return;
    const [item] = photos.splice(from, 1);
    photos.splice(to, 0, item);
    reindexPhotos();
  }

  async function confirmAndGenerate() {
    const p = state.project;
    if (!p) return;
    await schedulePhotoSave(true);
    let res;
    try {
      res = await api(`/api/projects/${p.id}/photos/confirm`, { method: 'POST' });
    } catch (e) { toast(e.message, 'error', 5500); return; }
    updateProject(res.project);
    if (res.warning) toast(res.warning, 'warn');
    const pid = p.id;
    const videoProvider = state.videoProvider || 'free';
    const scriptProvider = state.scriptProvider || 'free';
    await withBusy('확정 완료! 영상 클립과 대본을 만들고 있어요…\n(무료 엔진 기준 약 15~30초)', async () => {
      try {
        const v = await api(`/api/projects/${pid}/video/generate`, { method: 'POST', json: { provider: videoProvider } });
        updateProject(v.project);
        const s = await api(`/api/projects/${pid}/script/generate`, { method: 'POST', json: { provider: scriptProvider } });
        updateProject(s.project);
        toast('🎞️ 클립과 대본이 준비되었습니다!', 'success');
      } catch (e) {
        toast(e.message, 'error', 6500);
      }
    });
    state.stage = 'video';
    render({ keepScroll: false });
    window.scrollTo(0, 0);
  }

  async function generateVideo() {
    const p = state.project;
    if (!p) return;
    const provider = state.videoProvider || 'free';
    const info = state.settings.providers.video[provider];
    if (info && !info.available) {
      toast('이 엔진은 API 키가 필요해요. 설정 화면에서 키를 입력해 주세요.', 'warn');
      return;
    }
    const cuts = selectedPhotos();
    for (let i = 0; i < cuts.length; i += 1) {
      const eng = cuts[i].clip_engine || provider;
      const einfo = state.settings.providers.video[eng];
      if (einfo && !einfo.available) {
        toast(`#${i + 1} 컷에 고른 ${einfo.label} 엔진은 API 키가 필요해요. 설정에서 키를 입력하거나 컷별 엔진을 무료로 바꿔 주세요.`, 'warn', 6000);
        return;
      }
    }
    const anyPaid = cuts.some((ph) => (ph.clip_engine || provider) !== 'free');
    const text = !anyPaid
      ? '사진마다 Ken Burns 무빙 클립을 만들고 있어요…\n(사진 컷은 컷당 2~3초, 동영상 컷은 9:16 세로 크롭·배속, 총 15~25초)'
      : '컷별로 무료/유료 AI 엔진을 섞어 클립을 생성하고 있어요…\n(유료 컷은 수십 초~수 분 걸릴 수 있어요)';
    await withBusy(text, async () => {
      try {
        const r = await api(`/api/projects/${p.id}/video/generate`, { method: 'POST', json: { provider } });
        updateProject(r.project);
        toast(`🎞️ 클립 ${(r.project.video.clips || []).length}개를 만들었어요.`, 'success');
      } catch (e) { toast(e.message, 'error', 7000); }
    });
    render();
  }

  // ---- script
  async function saveScriptNow(silent = true) {
    const p = state.project;
    if (!p) return;
    try {
      const t = p.tts || {};
      const sc = p.script || {};
      const r = await api(`/api/projects/${p.id}/script/update`, {
        method: 'POST',
        json: {
          lines: sc.lines || [],
          hashtags: parseHashtags(($('#hashtags-input') && $('#hashtags-input').value) ?? (sc.hashtags || []).join(' ')),
          tts: { voice: t.voice, rate: t.rate, remove_silence: t.remove_silence, max_chars: t.max_chars, provider: t.provider },
          hook_title: sc.hook_title || '',
          hook_sub: sc.hook_sub || '',
          hook_title_enabled: sc.hook_title_enabled !== false,
          hook_style: sc.hook_style || 'curiosity',
          language: sc.language || 'ko',
          format_template: sc.format_template || 'curiosity_gap',
        },
      });
      updateProject(r.project);
    } catch (e) { if (!silent) toast(e.message, 'error'); }
  }
  function scheduleScriptSave() {
    clearTimeout(state.scriptSaveTimer);
    state.scriptSaveTimer = setTimeout(() => saveScriptNow(true), 650);
  }
  function parseHashtags(str) {
    return String(str || '').split(/[\s,]+/).map((s) => s.trim()).filter(Boolean).map((s) => (s.startsWith('#') ? s : '#' + s));
  }

  async function regenerateScript() {
    return generateScriptWith(state.scriptProvider || 'free');
  }

  async function generateScriptWith(provider) {
    const p = state.project;
    if (!p) return;
    const llm = (state.settings && state.settings.providers && state.settings.providers.llm) || {};
    const info = llm[provider];
    if (info && !info.available) {
      const req = (info.requires || []).map((k) => (state.settings.keys[k] && state.settings.keys[k].label) || k).join(', ');
      toast(`🔒 ${info.label} 대본 생성에는 API 키가 필요해요: ${req} — 설정 화면에서 입력해 주세요.`, 'warn', 5500);
      openSettings();
      return;
    }
    state.scriptProvider = provider;
    const hookStyle = (p.script && p.script.hook_style) || 'curiosity';
    const lang = projLang();
    const fmt = (p.script && p.script.format_template) || 'curiosity_gap';
    const busyMsg = provider === 'openai'
      ? '🤖 OpenAI GPT가 사진·동영상 프레임을 보고 대본을 쓰고 있어요…'
      : provider === 'gemini'
        ? '✨ Gemini가 사진·동영상 프레임을 보고 대본을 쓰고 있어요…'
        : '📝 무료 공식으로 대본을 쓰고 있어요…';
    await withBusy(busyMsg, async () => {
      try {
        const r = await api(`/api/projects/${p.id}/script/generate`, { method: 'POST', json: { provider, hook_style: hookStyle, language: lang, format_template: fmt } });
        updateProject(r.project);
        const nm = provider === 'openai' ? 'OpenAI GPT' : provider === 'gemini' ? 'Gemini' : '무료 공식';
        toast(`✍️ ${nm}으로 대본 ${(r.project.script.lines || []).length}줄을 생성했어요.`, 'success');
      } catch (e) { toast(e.message, 'error', 6500); }
    });
    render();
  }

  async function pickLanguage(lang) {
    const p = state.project;
    if (!p || !lang || projLang() === lang) return;
    let provider = state.scriptProvider || (p.script && p.script.provider) || 'free';
    const info = state.settings && state.settings.providers && state.settings.providers.llm && state.settings.providers.llm[provider];
    if (info && !info.available) provider = 'free';
    const hookStyle = (p.script && p.script.hook_style) || 'curiosity';
    const fmt = (p.script && p.script.format_template) || 'curiosity_gap';
    const lm = langMeta(lang);
    await saveScriptNow(true);
    await withBusy(`${lm.flag} ${lm.label}로 언어를 바꾸고 대본을 다시 쓰고 있어요…`, async () => {
      try {
        const u = await api(`/api/projects/${p.id}/script/update`, { method: 'POST', json: { language: lang } });
        updateProject(u.project);
        const r = await api(`/api/projects/${p.id}/script/generate`, { method: 'POST', json: { provider, hook_style: hookStyle, language: lang, format_template: fmt } });
        updateProject(r.project);
        toast(`${lm.flag} ${lm.label}(${lm.short})로 대본을 다시 썼어요. TTS 목소리도 ${lm.default_voice}로 바뀌었어요 — 대본실에서 [음성·자막 생성]을 실행하세요.`, 'success', 5600);
      } catch (e) { toast(e.message, 'error', 6500); }
    });
    render();
  }

  async function pickFormatTemplate(fmt) {
    const p = state.project;
    if (!p || !fmt) return;
    let provider = state.scriptProvider || (p.script && p.script.provider) || 'free';
    const info = state.settings && state.settings.providers && state.settings.providers.llm && state.settings.providers.llm[provider];
    if (info && !info.available) provider = 'free';
    const hookStyle = (p.script && p.script.hook_style) || 'curiosity';
    const lang = projLang();
    if (fmt === ((p.script && p.script.format_template) || 'curiosity_gap')) return;
    await saveScriptNow(true);
    await withBusy('선택한 포맷 템플릿으로 대본을 다시 쓰고 있어요…', async () => {
      try {
        const r = await api(`/api/projects/${p.id}/script/generate`, { method: 'POST', json: { provider, hook_style: hookStyle, language: lang, format_template: fmt } });
        updateProject(r.project);
        const meta = formatTemplates().find((f) => f.id === fmt) || {};
        toast(`📐 ${meta.icon || ''} ${meta.label || fmt} 포맷으로 새로 만들었어요.`, 'success', 4200);
      } catch (e) { toast(e.message, 'error', 6000); }
    });
    render();
  }

  async function patchSubtitleSettings(patch, msg) {
    const p = state.project;
    if (!p) return;
    try {
      const r = await api(`/api/projects/${p.id}/script/update`, { method: 'POST', json: { tts: patch } });
      updateProject(r.project);
      if (msg) toast(msg, 'success', 4200);
    } catch (e) { toast(e.message, 'error'); }
    render();
  }

  async function saveGraphics(items, msg) {
    const p = state.project;
    if (!p) return;
    try {
      const r = await api(`/api/projects/${p.id}/graphics`, { method: 'PUT', json: { items } });
      updateProject(r.project);
      if (msg) toast(msg, 'success');
    } catch (e) { toast(e.message, 'error', 6000); }
    render();
  }

  function addGraphic() {
    const p = state.project;
    if (!p) return;
    const d = graphicDraftState();
    const tsel = $('#graphic-target');
    if (tsel) d.target = tsel.value;
    const items = ((p.graphics && p.graphics.items) || []).slice();
    items.push({ template: d.template, target: d.target || 'all', fields: { ...(d.fields || {}) }, enabled: true });
    saveGraphics(items, '🏷️ 정보 그래픽을 추가했어요. 최종 합성 때 오버레이됩니다.');
  }

  async function setBgmBpm(value, reset = false) {
    const p = state.project;
    if (!p) return;
    try {
      const r = await api(`/api/projects/${p.id}/bgm`, { method: 'PATCH', json: reset ? { bpm: 0 } : { bpm: Number(value) } });
      updateProject(r.project);
      const bgm = (r.project.tts && r.project.tts.bgm) || {};
      toast(reset ? `↺ 자동 추정 BPM ${bgm.bpm_auto || '?'}로 되돌렸어요.` : `🥁 BGM BPM을 ${bgm.bpm}로 보정했어요. 비트 맞춤에 이 값이 쓰입니다.`, 'success');
    } catch (e) { toast(e.message, 'error'); }
    render();
  }

  async function pickHookStyle(style) {
    const p = state.project;
    if (!p) return;
    const provider = state.scriptProvider || (p.script && p.script.provider) || 'free';
    const info = state.settings && state.settings.providers && state.settings.providers.llm && state.settings.providers.llm[provider];
    if (info && !info.available) { toast('이 대본 엔진은 API 키가 필요해요. 설정에서 키를 입력해 주세요.', 'warn'); return; }
    const lang = projLang();
    const fmt = (p.script && p.script.format_template) || 'curiosity_gap';
    await saveScriptNow(true);
    await withBusy('선택한 훅 스타일로 오프닝 타이틀·3단계 대본·캡션을 다시 쓰고 있어요…', async () => {
      try {
        const r = await api(`/api/projects/${p.id}/script/generate`, { method: 'POST', json: { provider, hook_style: style, language: lang, format_template: fmt } });
        updateProject(r.project);
        const meta = (((state.settings && state.settings.hook_styles) || DEFAULT_HOOK_STYLES).find((h) => h.id === style) || {});
        toast(`🔥 ${meta.label || style} 훅으로 새로 만들었어요 · “${r.project.script.hook_title}” / “${r.project.script.hook_sub || ''}”`, 'success', 5200);
      } catch (e) { toast(e.message, 'error', 6000); }
    });
    render();
  }

  async function patchVideoOptions(patch, msg) {
    const p = state.project;
    if (!p) return;
    try {
      const r = await api(`/api/projects/${p.id}/video/options`, { method: 'PATCH', json: patch });
      updateProject(r.project);
      if (msg) toast(msg, 'success');
    } catch (e) { toast(e.message, 'error'); }
    render();
  }

  async function pickBgm(kind) {
    const p = state.project;
    if (!p) return;
    try {
      const r = await api(`/api/projects/${p.id}/bgm`, { method: 'PATCH', json: { kind } });
      updateProject(r.project);
      const preset = (((state.settings && state.settings.bgm_presets) || DEFAULT_BGM_PRESETS).find((x) => x.id === kind) || {});
      const bpmTxt = preset.bpm ? ` · ${preset.bpm} BPM` : '';
      toast(kind === 'none' ? '🔇 BGM 없음 (음성만)' : `🎵 BGM: ${preset.label || kind}${bpmTxt} — 합성할 때 자동 -18dB로 믹싱돼요`, 'success');
    } catch (e) { toast(e.message, 'error'); }
    render();
  }

  async function uploadBgmFile(file) {
    const p = state.project;
    if (!p || !file) return;
    if (!/\.(mp3|wav)$/i.test(file.name)) { toast('BGM 은 .mp3 또는 .wav 파일만 업로드할 수 있어요.', 'warn'); return; }
    showBusy('BGM 파일을 업로드하고 있어요…');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const r = await api(`/api/projects/${p.id}/bgm/upload`, { method: 'POST', form: fd });
      updateProject(r.project);
      const bpm = Number(r.bpm || 0);
      toast(bpm > 0
        ? `🎵 내 BGM 업로드 완료 · BPM 자동 추정 ${bpm} (신뢰도 ${Number(r.bpm_confidence || 0).toFixed(2)}) — 틀리면 BPM을 직접 보정하세요.`
        : '🎵 내 BGM이 업로드되었어요. BPM을 자동 추정하지 못했으니 직접 입력해 주세요.', bpm > 0 ? 'success' : 'warn', 5200);
    } catch (e) { toast(e.message, 'error', 6000); }
    finally { hideBusy(); }
    render();
  }

  async function generateAudio() {
    const p = state.project;
    if (!p) return;
    const t = p.tts || {};
    if (!(p.script.lines || []).some((l) => (l.text || '').trim())) { toast('먼저 대본을 생성하거나 문장을 입력해 주세요.', 'warn'); return; }
    await saveScriptNow(true);
    await withBusy('한국어 음성을 합성하고 한 줄 자막을 만들고 있어요…\n(문장마다 합성하느라 10~25초 걸려요)', async () => {
      try {
        const r = await api(`/api/projects/${p.id}/audio/generate`, {
          method: 'POST',
          json: { voice: t.voice, rate: t.rate, remove_silence: t.remove_silence, max_chars: t.max_chars },
        });
        updateProject(r.project);
        toast(`🎙️ 음성 ${Number(r.project.tts.duration || 0).toFixed(1)}초 · 자막 ${(r.project.tts.cues || []).length}개 cue 생성 완료`, 'success');
      } catch (e) { toast(e.message, 'error', 7000); }
    });
    render();
  }

  async function composeFinal() {
    const p = state.project;
    if (!p) return;
    const burn = $('#opt-subs') ? $('#opt-subs').checked : true;
    const ad = $('#opt-ad') ? $('#opt-ad').checked : true;
    const hint = $('#opt-hint') ? $('#opt-hint').checked : true;
    const progress = $('#opt-progress') ? $('#opt-progress').checked : true;
    const whoosh = $('#opt-whoosh') ? $('#opt-whoosh').checked : true;
    const sfx = $('#opt-sfx') ? $('#opt-sfx').value : (state.finalOpts.sfx || 'whoosh');
    state.finalOpts = { burn, ad, hint, progress, whoosh, sfx };
    await withBusy('컷 길이를 음성에 맞춰 재정렬하고 자막·전환·광고 표시·진행 바·효과음·그래픽을 입혀 최종 영상을 합성하고 있어요…\n(약 30~60초 걸려요)', async () => {
      try {
        const sfxPersist = whoosh ? sfx : 'none';
        if (((p.video && p.video.sfx_kind) || 'whoosh') !== sfxPersist) {
          try {
            const o = await api(`/api/projects/${p.id}/video/options`, { method: 'PATCH', json: { sfx_kind: sfxPersist } });
            updateProject(o.project);
          } catch (_) { /* 설정 저장 실패는 합성에 치명적이지 않음 */ }
        }
        const r = await api(`/api/projects/${p.id}/final/compose`, { method: 'POST', json: { burn_subtitles: burn, show_ad: ad, show_hint_tags: hint, show_progress: progress, show_whoosh: whoosh, sfx_kind: sfxPersist } });
        updateProject(r.project);
        await refreshProjects();
        toast('🎉 최종 영상이 완성되었습니다! 커버 PNG·업로드 패키지 ZIP도 준비됐어요.', 'success');
      } catch (e) { toast(e.message, 'error', 7000); }
    });
    render();
  }

  async function copyText(text, okMsg) {
    try {
      if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
      else {
        const ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
      }
      toast(okMsg || '복사되었습니다.', 'success');
    } catch (e) { toast('복사에 실패했어요. 직접 선택해서 복사해 주세요.', 'warn'); }
  }

  // ---- archive
  async function archiveOpen(id) {
    if (state.project && state.project.id === id) { state.modal = null; render(); return; }
    await withBusy('프로젝트를 불러오고 있어요…', async () => {
      try {
        const r = await api(`/api/projects/${id}`);
        setProject(r.project, r.project.stage);
        state.modal = null;
        render({ keepScroll: false });
        window.scrollTo(0, 0);
      } catch (e) { toast(e.message, 'error'); }
    });
  }
  async function archiveDelete(id) {
    const it = state.projects.find((x) => x.id === id);
    if (!confirm(`'${it ? it.title : id}' 프로젝트를 삭제할까요?\n되돌릴 수 없습니다.`)) return;
    try {
      await api(`/api/projects/${id}`, { method: 'DELETE' });
      if (state.project && state.project.id === id) setProject(null);
      await refreshProjects();
      toast('프로젝트를 삭제했습니다.', 'success');
    } catch (e) { toast(e.message, 'error'); }
    render();
  }
  async function archiveNew() {
    try {
      const r = await api('/api/projects', { method: 'POST', json: { title: '새 여행 쇼츠' } });
      setProject(r, 'analysis');
      state.modal = null;
      await refreshProjects();
      render({ keepScroll: false });
      window.scrollTo(0, 0);
    } catch (e) { toast(e.message, 'error'); }
  }

  // ---- settings
  async function saveSettings() {
    const d = state.settingsDraft;
    if (!d) return;
    const keys = {};
    Object.entries(d.api_keys || {}).forEach(([k, v]) => { if (v && v.trim()) keys[k] = v.trim(); });
    await withBusy('설정을 저장하고 있어요…', async () => {
      try {
        const payload = {
          api_keys: keys,
          clear_keys: d.clear_keys || [],
          video_provider: d.video_provider,
          llm_provider: d.llm_provider,
          tts_provider: d.tts_provider,
          openai_model: d.openai_model,
          gemini_model: d.gemini_model,
          veo_model: d.veo_model,
          default_voice: d.default_voice,
          default_rate: Number(d.default_rate) || 1.2,
          remove_silence: Boolean(d.remove_silence),
          max_chars: Number(d.max_chars) || 15,
        };
        state.settings = await api('/api/settings', { method: 'PUT', json: payload });
        state.modal = null;
        toast('💾 설정이 저장되었습니다.', 'success');
      } catch (e) { toast(e.message, 'error', 6000); }
    });
    render();
  }

  // ================================================================ events
  function goStage(stage) {
    if (!STAGES.some((s) => s.id === stage)) return;
    if (!stageAvailable(stage)) return;
    state.stage = stage;
    render({ keepScroll: false });
    window.scrollTo(0, 0);
  }

  async function onClick(e) {
    const el = e.target.closest('[data-action]');
    if (!el) return;
    const action = el.dataset.action;
    const card = el.closest('.photo-card');
    const pid = card && card.dataset.id;

    switch (action) {
      case 'go-home': {
        if (state.project) goStage(state.project.stage || 'analysis');
        else { state.stage = 'analysis'; render({ keepScroll: false }); window.scrollTo(0, 0); }
        return;
      }
      case 'open-archive': {
        await refreshProjects();
        state.modal = 'archive';
        renderModal();
        return;
      }
      case 'open-settings': openSettings(); return;
      case 'close-modal': state.modal = null; renderModal(); return;
      case 'modal-backdrop': if (e.target === el) { state.modal = null; renderModal(); } return;
      case 'archive-new': archiveNew(); return;
      case 'archive-open': archiveOpen(el.dataset.id); return;
      case 'archive-delete': archiveDelete(el.dataset.id); return;
      case 'go-step': goStage(el.dataset.stage); return;
      case 'sample': createSample(); return;
      case 'analyze-url': analyzeUrl(); return;
      case 'pick-files': {
        const fi = $('#file-input');
        if (fi) fi.click();
        return;
      }
      case 'save-memo': saveMemo(); return;
      case 'delete-photo': deletePhoto(el.dataset.id); return;
      case 'flow-prompt': generateFlowPrompt(el.dataset.id); return;
      case 'flow-prompts-all': generateFlowPromptsAll(); return;
      case 'copy-flow-prompt': copyFlowPrompt(el.dataset.id); return;
      case 'pick-flow-video': {
        const inp = document.querySelector(`.flow-video-input[data-flow-video="${el.dataset.id}"]`);
        if (inp) inp.click();
        return;
      }
      case 'detach-flow-video': detachFlowVideo(el.dataset.id); return;
      case 'gen-script-provider': generateScriptWith(el.dataset.provider); return;
      case 'confirm-photos': confirmAndGenerate(); return;
      case 'toggle-people': {
        const ph = state.project.photos.find((x) => x.id === pid);
        if (ph) { ph.people = !ph.people; render(); schedulePhotoSave(); }
        return;
      }
      case 'toggle-enhance': {
        const ph = state.project.photos.find((x) => x.id === pid);
        if (ph) { ph.enhance = !ph.enhance; render(); schedulePhotoSave(); }
        return;
      }
      case 'toggle-enhance-all': {
        const imgs = (state.project.photos || []).filter((x) => x.kind !== 'video');
        if (!imgs.length) { toast('화질 보강할 사진이 없습니다.', 'warn'); return; }
        const allOn = imgs.every((x) => x.enhance);
        imgs.forEach((x) => { x.enhance = !allOn; });
        render();
        schedulePhotoSave(true);
        toast(allOn ? '✨ 전체 사진 화질 보강을 껐어요.' : '✨ 전체 사진 화질 보강을 켰어요 (hqdn3d + 강한 unsharp).', 'success');
        return;
      }
      case 'pick-language': pickLanguage(el.dataset.lang); return;
      case 'pick-format': pickFormatTemplate(el.dataset.format); return;
      case 'toggle-snap': {
        const v = state.project.video || {};
        patchVideoOptions({ snap_to_beat: !v.snap_to_beat }, !v.snap_to_beat ? '🥁 비트 맞춤(Snap to Beat)을 켰어요 — 대본실에서 [음성·자막 생성]을 다시 실행하면 타임라인에 적용됩니다.' : '비트 맞춤을 껐어요.');
        return;
      }
      case 'pick-snap-beats': {
        const b = Number(el.dataset.beats) || 4;
        patchVideoOptions({ snap_beats: b, snap_to_beat: true }, `🥁 비트 맞춤 간격을 ${b === 2 ? '2박' : '4박(1마디)'} 경계로 맞췄어요. 대본실에서 [음성·자막 생성]을 다시 실행하세요.`);
        return;
      }
      case 'toggle-keep-audio': {
        const v = state.project.video || {};
        patchVideoOptions({ keep_clip_audio: !v.keep_clip_audio }, !v.keep_clip_audio ? '🎙 클립 원음 유지를 켰어요 — 동영상 클립 현장음을 -10dB 덕킹해 믹싱합니다.' : '🎙 클립 원음 유지를 껐어요.');
        return;
      }
      case 'pick-subtitle-style': {
        const st = el.dataset.style;
        patchSubtitleSettings({ subtitle_style: st }, `🎨 자막 스타일을 “${(subtitleStyles().find((x) => x.id === st) || {}).label || st}”로 바꿨어요. (음성 재생성 없이 즉시 반영)`);
        return;
      }
      case 'pick-graphic-template': {
        const d = graphicDraftState();
        const tmpl = graphicTemplates().find((t) => t.id === el.dataset.template) || graphicTemplates()[0];
        d.template = tmpl.id;
        d.fields = {};
        (tmpl.fields || []).forEach((f) => { d.fields[f.key] = f.default || ''; });
        render();
        return;
      }
      case 'add-graphic': addGraphic(); return;
      case 'remove-graphic': {
        const items = (((state.project.graphics && state.project.graphics.items) || [])).filter((g) => g.id !== el.dataset.id);
        saveGraphics(items, '🏷️ 정보 그래픽을 삭제했어요.');
        return;
      }
      case 'toggle-graphic': {
        const items = (((state.project.graphics && state.project.graphics.items) || [])).map((g) => g.id === el.dataset.id ? { ...g, enabled: g.enabled === false } : g);
        saveGraphics(items);
        return;
      }
      case 'apply-bgm-bpm': {
        const inp = $('#bgm-bpm-input');
        const val = inp ? Number(inp.value) : 0;
        if (!val || val < 40 || val > 220) { toast('BPM은 40~220 사이 숫자로 입력해 주세요.', 'warn'); return; }
        setBgmBpm(val, false);
        return;
      }
      case 'reset-bgm-bpm': setBgmBpm(0, true); return;
      case 'toggle-exclude': {
        const ph = state.project.photos.find((x) => x.id === pid);
        if (ph) { ph.excluded = !ph.excluded; if (ph.excluded) ph.selected = false; render(); schedulePhotoSave(); }
        return;
      }
      case 'pick-video-provider': {
        const info = state.settings.providers.video[el.dataset.provider];
        if (info && !info.available) {
          const req = (info.requires || []).map((k) => state.settings.keys[k]?.label || k).join(', ');
          toast(`🔒 ${info.label}은(는) API 키가 필요해요: ${req} — 설정 화면에서 입력하세요.`, 'warn', 5000);
          return;
        }
        state.videoProvider = el.dataset.provider;
        render();
        return;
      }
      case 'generate-video': generateVideo(); return;
      case 'pick-script-provider': {
        const info = state.settings.providers.llm[el.dataset.provider];
        if (info && !info.available) {
          const req = (info.requires || []).map((k) => state.settings.keys[k]?.label || k).join(', ');
          toast(`🔒 ${info.label}은(는) API 키가 필요해요: ${req} — 설정 화면에서 입력하세요.`, 'warn', 5000);
          return;
        }
        state.scriptProvider = el.dataset.provider;
        render();
        return;
      }
      case 'regenerate-script': regenerateScript(); return;
      case 'add-line': {
        state.project.script.lines = state.project.script.lines || [];
        state.project.script.lines.push({ type: 'body', text: '' });
        await saveScriptNow(true);
        render();
        const texts = $$('.line-text');
        if (texts.length) texts[texts.length - 1].focus();
        return;
      }
      case 'line-up':
      case 'line-down': {
        const row = el.closest('.line-row');
        const i = Number(row.dataset.idx);
        const lines = state.project.script.lines;
        const j = action === 'line-up' ? i - 1 : i + 1;
        if (j < 0 || j >= lines.length) return;
        [lines[i], lines[j]] = [lines[j], lines[i]];
        await saveScriptNow(true);
        render();
        return;
      }
      case 'line-del': {
        const row = el.closest('.line-row');
        const i = Number(row.dataset.idx);
        state.project.script.lines.splice(i, 1);
        await saveScriptNow(true);
        render();
        return;
      }
      case 'copy-script': copyText((state.project.texts && state.project.texts.script) || buildScriptText(), '📋 대본이 복사되었습니다.'); return;
      case 'copy-hashtags': {
        const tags = (state.project.script.hashtags || []).join(' ');
        copyText(tags || (state.project.texts && state.project.texts.hashtags) || '', '해시태그가 복사되었습니다.');
        return;
      }
      case 'generate-audio': generateAudio(); return;
      case 'compose-final': composeFinal(); return;
      case 'pick-pacing': patchVideoOptions({ pacing: el.dataset.pacing }, '⏱️ 컷 리듬 프리셋을 바꿨어요. 다시 생성·합성하면 적용돼요.'); return;
      case 'pick-grade': patchVideoOptions({ color_grade: el.dataset.grade }, '🎨 색감 프리셋을 바꿨어요. 다시 생성·합성하면 적용돼요.'); return;
      case 'pick-hook-style': pickHookStyle(el.dataset.style); return;
      case 'copy-caption': {
        const k = el.dataset.platform;
        const txt = (state.project.texts && state.project.texts.captions && state.project.texts.captions[k]) || '';
        const label = { instagram: '인스타그램 릴스', tiktok: '틱톡', shorts: '유튜브 쇼츠' }[k] || k;
        copyText(txt, `📋 ${label} 캡션이 복사되었습니다.`);
        return;
      }
      case 'toggle-safezone': {
        state.safeZonePreview = !state.safeZonePreview;
        localStorage.setItem('tss_safezone', state.safeZonePreview ? '1' : '0');
        render();
        return;
      }
      case 'pick-bgm': pickBgm(el.dataset.bgm); return;
      case 'pick-bgm-file': {
        const fi = $('#bgm-file-input');
        if (fi) fi.click();
        return;
      }
      case 'clear-key': {
        const key = el.dataset.key;
        const d = state.settingsDraft;
        d.api_keys[key] = '';
        if (!d.clear_keys.includes(key)) d.clear_keys.push(key);
        renderModal();
        return;
      }
      case 'save-settings': saveSettings(); return;
      default: return;
    }
  }

  function buildScriptText() {
    const s = (state.project && state.project.script) || {};
    const body = (s.lines || []).map((l) => (l.text || '').trim()).filter(Boolean).join('\n');
    return body + ((s.hashtags || []).length ? '\n\n' + s.hashtags.join(' ') : '');
  }

  async function onChange(e) {
    const el = e.target;
    if (el.id === 'file-input') {
      await handleFiles(el.files);
      el.value = '';
      return;
    }
    if (el.id === 'bgm-file-input') {
      await uploadBgmFile(el.files && el.files[0]);
      el.value = '';
      return;
    }
    if (el.dataset && el.dataset.flowVideo) {
      const f = el.files && el.files[0];
      const pidFlow = el.dataset.flowVideo;
      el.value = '';
      if (f) await attachFlowVideo(pidFlow, f);
      return;
    }
    if (el.id === 'hook-title-enabled') {
      state.project.script.hook_title_enabled = el.checked;
      await saveScriptNow(true);
      toast(el.checked ? '🔥 오프닝 훅 배너를 켰어요.' : '오프닝 훅 배너를 껐어요.', 'info', 2600);
      return;
    }
    if (el.id === 'hook-title-input') {
      const tmax = langMeta(projLang()).title_max || 15;
      state.project.script.hook_title = el.value.slice(0, tmax);
      await saveScriptNow(true);
      return;
    }
    if (el.id === 'hook-sub-input') {
      const smax = langMeta(projLang()).sub_max || 18;
      state.project.script.hook_sub = el.value.slice(0, smax);
      await saveScriptNow(true);
      return;
    }
    if (el.id === 'tts-karaoke') {
      state.project.tts.karaoke = el.checked;
      await patchSubtitleSettings({ karaoke: el.checked }, el.checked ? '💬 단어별 카라오케 자막을 켰어요.' : '카라오케 자막을 껐어요.');
      return;
    }
    if (el.id === 'opt-sfx') {
      state.finalOpts.sfx = el.value;
      return;
    }
    if (el.id === 'graphic-target') {
      graphicDraftState().target = el.value;
      return;
    }
    if (el.id === 'project-title') {
      const title = el.value.trim() || '새 여행 쇼츠';
      try {
        const r = await api(`/api/projects/${state.project.id}`, { method: 'PATCH', json: { title } });
        updateProject(r.project);
        toast('프로젝트 이름이 저장되었습니다.', 'success');
      } catch (err) { toast(err.message, 'error'); }
      return;
    }
    if (el.id === 'memo-input-photos') {
      try {
        const r = await api(`/api/projects/${state.project.id}/photos`, { method: 'PATCH', json: { photos: state.project.photos.map((x) => ({ id: x.id })), memo: el.value } });
        updateProject(r.project);
        toast('💾 메모가 저장되었습니다.', 'success');
      } catch (err) { toast(err.message, 'error'); }
      return;
    }
    if (el.id === 'tts-voice') {
      state.project.tts.voice = el.value;
      await saveScriptNow(true);
      return;
    }
    if (el.id === 'tts-silence') {
      state.project.tts.remove_silence = el.checked;
      await saveScriptNow(true);
      return;
    }
    if (el.id === 'tts-rate' || el.id === 'tts-maxchars') {
      state.project.tts.rate = Number($('#tts-rate').value);
      state.project.tts.max_chars = Number($('#tts-maxchars').value);
      await saveScriptNow(true);
      return;
    }
    if (el.id === 'hashtags-input') {
      state.project.script.hashtags = parseHashtags(el.value);
      await saveScriptNow(true);
      return;
    }
    if (el.id === 'opt-subs' || el.id === 'opt-ad' || el.id === 'opt-hint' || el.id === 'opt-progress' || el.id === 'opt-whoosh') {
      state.finalOpts = {
        burn: $('#opt-subs').checked, ad: $('#opt-ad').checked,
        hint: $('#opt-hint') ? $('#opt-hint').checked : true,
        progress: $('#opt-progress') ? $('#opt-progress').checked : true,
        whoosh: $('#opt-whoosh') ? $('#opt-whoosh').checked : true,
        sfx: $('#opt-sfx') ? $('#opt-sfx').value : (state.finalOpts.sfx || 'whoosh'),
      };
      return;
    }
    if (el.dataset && el.dataset.cutEngine) {
      const ph = (state.project.photos || []).find((x) => x.id === el.dataset.cutEngine);
      if (ph) {
        ph.clip_engine = el.value;
        await schedulePhotoSave(true);
        const label = (CLIP_ENGINE_OPTIONS.find(([id]) => id === (el.value || '')) || ['', '자동'])[1];
        toast(`🎛️ 컷 엔진을 “${label}”로 바꿨어요. [영상 클립 생성]을 다시 실행하면 적용돼요.`, 'info', 3600);
      }
      render();
      return;
    }
    if (el.dataset && el.dataset.settingField) {
      const f = el.dataset.settingField;
      const d = state.settingsDraft;
      if (el.type === 'checkbox') d[f] = el.checked;
      else if (f === 'default_rate' || f === 'max_chars') d[f] = Number(el.value) || (f === 'default_rate' ? 1.2 : 15);
      else d[f] = el.value;
      return;
    }
    if (el.dataset && el.dataset.action === 'line-type') {
      const row = el.closest('.line-row');
      const i = Number(row.dataset.idx);
      state.project.script.lines[i].type = el.value;
      await saveScriptNow(true);
      render();
      return;
    }
    // --- photo card controls
    const card = el.closest('.photo-card');
    if (!card) return;
    const ph = state.project.photos.find((x) => x.id === card.dataset.id);
    if (!ph) return;
    if (el.dataset.action === 'toggle-select') {
      if (el.checked) {
        const selCount = selectedPhotos().length;
        if (selCount >= 9) {
          toast('한 번에 최대 9컷까지 선택할 수 있어요. 먼저 다른 컷의 체크를 풀어 주세요.', 'warn');
          el.checked = false;
          return;
        }
        ph.selected = true;
      } else {
        ph.selected = false;
      }
      render();
      schedulePhotoSave();
      return;
    }
    if (el.dataset.action === 'order-input') {
      const photos = state.project.photos;
      const idx = photos.findIndex((x) => x.id === ph.id);
      let n = parseInt(el.value, 10);
      if (isNaN(n)) n = idx + 1;
      n = Math.min(Math.max(n, 1), photos.length);
      const [item] = photos.splice(idx, 1);
      photos.splice(n - 1, 0, item);
      reindexPhotos();
      render();
      schedulePhotoSave();
      return;
    }
    if (el.dataset.field) {
      const f = el.dataset.field;
      if (f === 'duration' || f === 'speed') ph[f] = parseFloat(el.value) || (f === 'speed' ? 1 : 3);
      else ph[f] = el.value;
      render();
      schedulePhotoSave();
      return;
    }
  }

  function onInput(e) {
    const el = e.target;
    if (el.dataset && el.dataset.graphicField) {
      const d = graphicDraftState();
      d.fields = d.fields || {};
      d.fields[el.dataset.graphicField] = el.value;
      return;
    }
    if (el.id === 'memo-input') {
      if (state.project) state.project.analysis.memo = el.value;
      return;
    }
    if (el.dataset && el.dataset.field === 'caption_hint') {
      const card = el.closest('.photo-card');
      const ph = card && state.project && (state.project.photos || []).find((x) => x.id === card.dataset.id);
      if (ph) { ph.caption_hint = el.value.slice(0, 40); schedulePhotoSave(); }
      return;
    }
    if (el.id === 'project-title') return;
    if (el.id === 'tts-rate') {
      const v = Number(el.value);
      state.project.tts.rate = v;
      const lbl = $('#tts-rate-val'); if (lbl) lbl.textContent = v.toFixed(2) + 'x';
      return;
    }
    if (el.id === 'tts-maxchars') {
      const v = Number(el.value);
      state.project.tts.max_chars = v;
      const lbl = $('#tts-maxchars-val'); if (lbl) lbl.textContent = v + '자';
      return;
    }
    if (el.id === 'hashtags-input') {
      state.project.script.hashtags = parseHashtags(el.value);
      return;
    }
    if (el.id === 'hook-title-input') {
      if (state.project) {
        const tmax = langMeta(projLang()).title_max || 15;
        state.project.script.hook_title = el.value.slice(0, tmax);
        const cnt = $('#hook-title-count');
        if (cnt) cnt.textContent = `${el.value.slice(0, tmax).length}/${tmax}`;
        scheduleScriptSave();
      }
      return;
    }
    if (el.id === 'hook-sub-input') {
      if (state.project) {
        const smax = langMeta(projLang()).sub_max || 18;
        state.project.script.hook_sub = el.value.slice(0, smax);
        const cnt = $('#hook-sub-count');
        if (cnt) cnt.textContent = `${el.value.slice(0, smax).length}/${smax}`;
        scheduleScriptSave();
      }
      return;
    }
    if (el.classList.contains('line-text')) {
      const row = el.closest('.line-row');
      const i = Number(row.dataset.idx);
      if (state.project.script.lines[i]) {
        state.project.script.lines[i].text = el.value;
        autoGrow(el);
        scheduleScriptSave();
      }
      return;
    }
    if (el.dataset && el.dataset.keyInput) {
      if (state.settingsDraft) state.settingsDraft.api_keys[el.dataset.keyInput] = el.value;
      return;
    }
    if (el.dataset && el.dataset.settingField) {
      const d = state.settingsDraft; if (!d) return;
      const f = el.dataset.settingField;
      if (el.type === 'checkbox') d[f] = el.checked;
      else if (f === 'default_rate' || f === 'max_chars') d[f] = Number(el.value);
      else d[f] = el.value;
    }
  }

  function onKeydown(e) {
    if (e.key === 'Escape' && state.modal) { state.modal = null; renderModal(); }
    if (e.key === 'Enter' && e.target && e.target.id === 'url-input') { e.preventDefault(); analyzeUrl(); }
  }

  // ---- drag & drop (사진방 카드·분석실 썸네일 순서 변경 + 파일 업로드)
  function setupDragDrop() {
    const main = $('#main');
    const dragCard = (t) => (t && t.closest ? (t.closest('.photo-card') || t.closest('.thumb[data-photo-id]')) : null);
    const cardId = (el) => el.dataset.id || el.dataset.photoId || '';
    const clearDrag = () => {
      $$('.photo-card.dragging,.photo-card.drag-over,.thumb.dragging,.thumb.drag-over')
        .forEach((c) => c.classList.remove('dragging', 'drag-over'));
      $$('#dropzone.drag').forEach((c) => c.classList.remove('drag'));
    };
    main.addEventListener('dragstart', (e) => {
      const card = dragCard(e.target);
      if (!card) return;
      if (e.target.closest && e.target.closest('select,input,button,textarea,a')) { e.preventDefault(); return; }
      // 파일 드래그(OS→브라우저)와 구분하기 위해 내부 카드 드래그만 처리
      const id = cardId(card);
      if (!id) return;
      state.dragId = id;
      card.classList.add('dragging');
      if (e.dataTransfer) { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', id); }
    });
    main.addEventListener('dragover', (e) => {
      const dz = e.target.closest && e.target.closest('#dropzone');
      if (dz) { e.preventDefault(); dz.classList.add('drag'); return; }
      const card = dragCard(e.target);
      if (card && state.dragId && cardId(card) !== state.dragId) {
        e.preventDefault();
        if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
        $$('.photo-card.drag-over,.thumb.drag-over').forEach((c) => c.classList.remove('drag-over'));
        card.classList.add('drag-over');
      }
    });
    main.addEventListener('drop', (e) => {
      const dz = e.target.closest && e.target.closest('#dropzone');
      if (dz) {
        e.preventDefault();
        dz.classList.remove('drag');
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) handleFiles(e.dataTransfer.files);
        return;
      }
      const card = dragCard(e.target);
      if (card && state.dragId) {
        e.preventDefault();
        const moving = state.dragId;
        state.dragId = null;
        clearDrag();
        const targetId = cardId(card);
        if (targetId && targetId !== moving) {
          movePhoto(moving, targetId);
          const ids = (state.project.photos || []).map((x) => x.id);
          render();
          reorderPhotos(ids); // POST /api/projects/{pid}/photos/reorder → 즉시 서버 저장
        }
        return;
      }
      // 카드 밖에 드롭한 파일도 업로드로 처리 (사진 + 동영상 클립)
      const dropped = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (dropped && (/^image\//.test(dropped.type || '') || isVideoFile(dropped))) {
        e.preventDefault();
        handleFiles(e.dataTransfer.files);
      }
    });
    main.addEventListener('dragend', () => {
      state.dragId = null;
      clearDrag();
    });
    // 파일 드래그 시 브라우저가 사진을 열어버리지 않도록
    window.addEventListener('dragover', (e) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
        if (!e.target.closest || !e.target.closest('#dropzone')) e.preventDefault();
      }
    });
    window.addEventListener('drop', (e) => {
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        if (!(e.target.closest && e.target.closest('#dropzone')) && state.stage === 'analysis') {
          e.preventDefault();
          handleFiles(e.dataTransfer.files);
        }
      }
    });
  }

  // ================================================================ init
  async function init() {
    document.addEventListener('click', (e) => { onClick(e).catch((err) => toast(err.message || String(err), 'error')); });
    document.addEventListener('change', (e) => { onChange(e).catch((err) => toast(err.message || String(err), 'error')); });
    document.addEventListener('input', onInput);
    document.addEventListener('keydown', onKeydown);
    setupDragDrop();

    try {
      const [health, settings] = await Promise.all([api('/api/health'), api('/api/settings')]);
      state.health = health;
      state.settings = settings;
    } catch (e) {
      toast('서버 상태를 확인하지 못했어요: ' + e.message, 'error', 6000);
    }
    await refreshProjects();
    // v1.3.0: 앱을 열면 항상 깨끗한 빈 분석실에서 시작한다. 기존 프로젝트는 우측 상단 🗂️ 완성 보관함에서 연다.
    state.project = null;
    state.stage = 'analysis';
    localStorage.removeItem('tss_project');
    state.initialized = true;
    render({ keepScroll: false });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
