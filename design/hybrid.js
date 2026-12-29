const $ = (s) => document.querySelector(s)
const sheet = $('#sheet')
const toastEl = $('#toast')

const e = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  )
const fmtTime = (s) =>
  !Number.isFinite(s) ? '0:00' : Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0')
const pad2 = (n) => String(n).padStart(2, '0')
const icon = (name, cls = '') =>
  `<svg class="i ${name} ${cls}" aria-hidden="true" viewBox="0 0 24 24">${icons[name] || ''}</svg>`
const coverStyle = (idx) => `--cx:${(idx % 3) * 50}%;--cy:${Math.floor(idx / 3) * 50}%`

function brandMark() {
  return `<span class="brand-mark" aria-label="F"><svg class="mark-svg" viewBox="0 0 64 56" fill="none" aria-hidden="true">
    <path d="M23.5 23.8C17.2 26.8 11.4 23.8 12.2 17.4C13.1 10.2 21.8 6.4 33.4 8.2C42.2 9.6 49.8 13.4 55.6 10.6C57.6 9.6 58.6 7.8 57.8 6.2" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/>
    <path d="M39.8 11.8C34.2 14.5 31.1 20.6 28.4 28.4C25.9 35.8 23.6 43.2 17.8 46.8C12.2 50.2 5.4 47.9 5.6 42.1C5.8 37.3 10.8 34.4 15.6 35.8C18.6 36.7 19.6 39.6 17.6 41.8" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/>
    <path d="M37.4 13.4C33.8 17.6 31.3 23.4 29.1 29.8C27.2 35.4 25.1 40.9 21.6 44.5" stroke="currentColor" stroke-width="4.2" stroke-linecap="round"/>
    <path d="M18.8 30.8C22.4 26.2 28.4 25.4 34.4 27.1C38.8 28.3 43.2 27.6 45.4 23.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
  </svg></span>`
}

// 3-state availability circle:
// - device: circle with checkmark (downloaded on device)
// - server: filled circle (available on server)
// - remote: hollow circle outline (not downloaded yet)
// - loading: spinning amber arc (downloading right now)
function availIcon(t) {
  if (state.preparingId === t.id) {
    return `<span class="avail loading" title="Загружается…"><svg viewBox="0 0 16 16" fill="none" class="spin"><circle cx="8" cy="8" r="5.5" stroke="currentColor" stroke-width="1.5" stroke-dasharray="22 14" stroke-linecap="round"/></svg></span>`
  }
  if (t.availability === 'device') {
    return `<span class="avail device" title="Скачан на устройстве"><svg viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="6" stroke="currentColor" stroke-width="1.35"/><path d="M5.4 8.2L7.1 9.9L10.8 6.2" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`
  }
  if (t.availability === 'server') {
    return `<span class="avail server" title="Есть на сервере"><svg viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="5.5" fill="currentColor"/></svg></span>`
  }
  return `<span class="avail remote" title="Не скачан"><svg viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="5.5" stroke="currentColor" stroke-width="1.35"/></svg></span>`
}

// availability: 'device' | 'server' | 'remote'
const tracks = [
  {
    id: 0,
    title: 'Kerala',
    artist: 'Bonobo',
    album: 'Migration',
    duration: 237,
    cover: 0,
    playable: true,
    availability: 'device',
    origin: 'Устройство',
    year: 2017,
    genre: 'Electronic',
    language: 'Инструментал',
    energy: 0.72,
    valence: 0.44,
    ai: 0.03,
    why: {
      score: 0.91,
      affinity: 0.88,
      fresh: false,
      features: { taste: 0.94, sound: 0.89, lists: 0.81, session: 0.76 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14, session: 0.12 },
    },
  },
  {
    id: 1,
    title: 'Angel Echoes',
    artist: 'Four Tet',
    album: 'There Is Love in You',
    duration: 240,
    cover: 1,
    playable: true,
    availability: 'server',
    origin: 'Сервер',
    year: 2010,
    genre: 'IDM',
    language: 'Инструментал',
    energy: 0.61,
    valence: 0.56,
    ai: 0.02,
    why: {
      score: 0.87,
      affinity: 0.85,
      fresh: false,
      features: { taste: 0.88, sound: 0.91, session: 0.82 },
      weights: { taste: 0.36, sound: 0.28, session: 0.12 },
    },
  },
  {
    id: 2,
    title: 'A Walk',
    artist: 'Tycho',
    album: 'Dive',
    duration: 316,
    cover: 2,
    playable: true,
    availability: 'device',
    origin: 'Устройство',
    year: 2011,
    genre: 'Ambient',
    language: 'Инструментал',
    energy: 0.58,
    valence: 0.63,
    ai: 0.01,
    why: {
      score: 0.86,
      affinity: 0.84,
      fresh: false,
      features: { taste: 0.92, sound: 0.84, lists: 0.79 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14 },
    },
  },
  {
    id: 3,
    title: 'Open Eye Signal',
    artist: 'Jon Hopkins',
    album: 'Immunity',
    duration: 482,
    cover: 3,
    playable: true,
    availability: 'remote',
    origin: 'OpenSubsonic',
    year: 2013,
    genre: 'Techno',
    language: 'Инструментал',
    energy: 0.85,
    valence: 0.37,
    ai: 0.04,
    why: {
      score: 0.84,
      affinity: 0.8,
      fresh: true,
      features: { taste: 0.82, sound: 0.87, related: 0.79 },
      weights: { taste: 0.36, sound: 0.28, related: 0.16 },
    },
  },
  {
    id: 4,
    title: 'Looped',
    artist: 'Kiasmos',
    album: 'Kiasmos',
    duration: 360,
    cover: 4,
    playable: true,
    availability: 'server',
    origin: 'Сервер',
    year: 2014,
    genre: 'Minimal',
    language: 'Инструментал',
    energy: 0.64,
    valence: 0.42,
    ai: 0.02,
    why: {
      score: 0.83,
      affinity: 0.81,
      fresh: false,
      features: { taste: 0.85, sound: 0.88, session: 0.74 },
      weights: { taste: 0.36, sound: 0.28, session: 0.12 },
    },
  },
  {
    id: 5,
    title: 'Two Thousand and Seventeen',
    artist: 'Four Tet',
    album: 'New Energy',
    duration: 252,
    cover: 5,
    playable: true,
    availability: 'remote',
    origin: 'OpenSubsonic',
    year: 2017,
    genre: 'Folktronica',
    language: 'Инструментал',
    energy: 0.54,
    valence: 0.68,
    ai: 0.01,
    why: {
      score: 0.8,
      affinity: 0.76,
      fresh: true,
      features: { taste: 0.79, sound: 0.81, related: 0.74 },
      weights: { taste: 0.36, sound: 0.28, related: 0.16 },
    },
  },
  {
    id: 6,
    title: 'Rosewood',
    artist: 'Bonobo',
    album: 'Fragments',
    duration: 242,
    cover: 6,
    playable: true,
    availability: 'device',
    origin: 'Устройство',
    year: 2022,
    genre: 'Electronic',
    language: 'Инструментал',
    energy: 0.76,
    valence: 0.55,
    ai: 0.02,
    why: {
      score: 0.79,
      affinity: 0.77,
      fresh: false,
      features: { taste: 0.86, sound: 0.75, lists: 0.68 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14 },
    },
  },
  {
    id: 7,
    title: 'Loud Places',
    artist: 'Jamie xx',
    album: 'In Colour',
    duration: 283,
    cover: 7,
    playable: true,
    availability: 'server',
    origin: 'Сервер',
    year: 2015,
    genre: 'UK Garage',
    language: 'Английский',
    energy: 0.71,
    valence: 0.52,
    ai: 0.01,
    why: {
      score: 0.77,
      affinity: 0.74,
      fresh: false,
      features: { taste: 0.81, sound: 0.72, social: 0.84 },
      weights: { taste: 0.36, sound: 0.28, social: 0.11 },
    },
  },
  {
    id: 8,
    title: 'Archangel',
    artist: 'Burial',
    album: 'Untrue',
    duration: 240,
    cover: 8,
    playable: true,
    availability: 'device',
    origin: 'Устройство',
    year: 2007,
    genre: 'Future Garage',
    language: 'Английский',
    energy: 0.66,
    valence: 0.28,
    ai: 0.02,
    why: {
      score: 0.76,
      affinity: 0.73,
      fresh: false,
      features: { taste: 0.8, sound: 0.77, mood: 0.79 },
      weights: { taste: 0.36, sound: 0.28, mood: 0.13 },
    },
  },
  {
    id: 9,
    title: 'Nightcall (Tape Demo)',
    artist: 'Kavinsky',
    album: 'Unreleased Sessions',
    duration: 258,
    cover: null,
    playable: true,
    availability: 'server',
    origin: 'Сервер',
    year: 2010,
    genre: 'Synthwave',
    language: 'Английский',
    energy: 0.62,
    valence: 0.31,
    ai: 0.05,
    why: {
      score: 0.74,
      affinity: 0.7,
      fresh: true,
      features: { taste: 0.71, sound: 0.78, mood: 0.66 },
      weights: { taste: 0.36, sound: 0.28, mood: 0.13 },
    },
  },
  {
    id: 10,
    title: 'Emerald Rush',
    artist: 'Jon Hopkins',
    album: 'Singularity',
    duration: 336,
    cover: null,
    playable: false,
    availability: 'remote',
    youtube: 'dQw4w9WgXcQ',
    origin: 'ListenBrainz',
    year: 2018,
    genre: 'Electronic',
    language: 'Инструментал',
    energy: 0.88,
    valence: 0.49,
    ai: 0.02,
    why: {
      score: 0.82,
      affinity: 0.79,
      fresh: true,
      features: { related: 0.91, taste: 0.78 },
      weights: { related: 0.16, taste: 0.36 },
    },
  },
]

const modes = {
  mix: ['Flow', 'Любимое и новое в твоём вкусе', 'audio-lines'],
  new: ['Открытия', 'Только незнакомая музыка', 'compass'],
  forgotten: ['Забытое', 'Из старых лайков, давно не звучало', 'history'],
  venture: ['Эксперимент', 'Смелее привычных артистов и жанров', 'orbit'],
}

// Main navigation: Listen, Collection, History (+ Search button above, Settings at bottom)
const navItems = [
  ['home', 'audio-lines', 'Слушать'],
  ['library', 'library', 'Коллекция'],
  ['history', 'history', 'История'],
]

const sourcesMap = {
  all: 'Вся коллекция',
  recent: 'Недавнее',
  track: 'Трек',
  artist: 'Исполнитель',
  list: 'Плейлист',
}

const modelsMeta = {
  taste: ['Личный вкус', 0.36, 42, 26, 0.118],
  sound: ['Звучание', 0.28, 38, 22, 0.132],
  related: ['ListenBrainz', 0.16, 19, 10, 0.184],
  lists: ['Плейлисты', 0.14, 15, 9, 0.141],
  session: ['Текущая сессия', 0.12, 29, 17, 0.159],
  mood: ['Фильтры', 0.1, 14, 8, 0.172],
  social: ['Похожие слушатели', 0.08, 11, 6, 0.205],
}

const scaleLabels = {
  novelty: 'Незнакомая музыка',
  similarity: 'Похожесть звучания',
  explore: 'Экспериментальность',
  recent: 'Влияние недавнего',
  popularity: 'Популярность',
  energy: 'Энергичность',
  valence: 'Настроение',
  familiar: 'Знакомость после прослушивания',
  ai: 'Порог подозрения на ИИ',
}

const libTabs = {
  '': 'Все',
  device: 'На устройстве',
  server: 'На сервере',
  liked: 'Любимое',
  missing: 'Не скачаны',
  reports: 'ИИ',
}

const initialPage = new URLSearchParams(location.search).get('page')
const validPages = new Set(['home', 'search', 'library', 'history', 'settings'])

const state = {
  page: validPages.has(initialPage) ? initialPage : 'home',
  mode: 'mix',
  source: 'all',
  seed: '',
  timeline: [7, 6, 8, 0, 1, 2, 3, 4, 5, 9],
  currentIndex: 3,
  seconds: 86,
  playing: true,
  preparingId: null,
  liked: new Set([2, 6, 0]),
  reported: new Set(),
  playlists: [
    { id: 1, name: 'В дороге', ids: [2, 5, 4, 0] },
    { id: 2, name: 'После полуночи', ids: [8, 7, 3, 9] },
    { id: 3, name: 'Для работы', ids: [1, 4, 6, 2] },
  ],
  activeListId: null,
  libFilter: '',
  libQuery: '',
  // Dedicated Search page state
  searchQuery: '',
  searchScope: 'local', // 'local' | 'external'
  searchHistory: ['Bonobo', 'Jon Hopkins', 'Burial Untrue', 'Four Tet', 'ambient'],
  // Listening history log
  historyFilter: 'all', // 'all' | 'finish' | 'like' | 'skip'
  historyLog: [
    { id: 0, day: 'Сегодня', time: '19:18', status: 'finish' },
    { id: 8, day: 'Сегодня', time: '19:13', status: 'finish' },
    { id: 6, day: 'Сегодня', time: '19:08', status: 'like' },
    { id: 7, day: 'Сегодня', time: '18:54', status: 'finish' },
    { id: 2, day: 'Вчера', time: '23:41', status: 'like' },
    { id: 4, day: 'Вчера', time: '23:32', status: 'finish' },
    { id: 5, day: 'Вчера', time: '23:27', status: 'skip' },
    { id: 1, day: 'Вчера', time: '22:15', status: 'finish' },
    { id: 9, day: 'На этой неделе', time: '27 дек', status: 'finish' },
  ],
  // Settings sub-tab (includes Analytics!)
  settingsTab: 'general', // 'general' | 'sources' | 'analytics'
  sourceJobsLeft: 0,
  permissions: {
    listenbrainz: true,
    subsonic: true,
    openverse: true,
    jamendo: false,
    youtube: true,
    automatic: true,
  },
  onDemand: true,
  prefetch: 3,
  rules: {
    'Random AI Beats': 'block',
    Bonobo: 'allow',
  },
  cfg: {
    novelty: 0.42,
    similarity: 0.71,
    explore: 0.28,
    recent: 0.35,
    popularity: null,
    energy: null,
    valence: null,
    strict: false,
    start: 2005,
    end: 2026,
    familiar: 0.65,
    knownLists: true,
    dedup: true,
    ai: 0.7,
    auto: true,
    feedback: true,
    spacing: 3,
  },
}

const byId = (id) => tracks.find((t) => t.id === Number(id)) || tracks[0]
const currentTrack = () => byId(state.timeline[state.currentIndex] ?? 0)

let toastTimer, prepareTimer, jobTimer
function toast(msg) {
  clearTimeout(toastTimer)
  ;(sheet.open ? sheet : document.body).append(toastEl)
  toastEl.hidden = false
  toastEl.textContent = msg
  toastTimer = setTimeout(() => {
    toastEl.hidden = true
  }, 2600)
}

function modal(title, body, footer = '') {
  document.body.append(toastEl)
  toastEl.hidden = true
  sheet.innerHTML = `<div class="dhead"><h2>${e(title)}</h2><button class="icon-btn" data-act="close" aria-label="Закрыть">${icon('x')}</button></div><div class="dbody">${body}</div>${footer ? `<div class="dfoot">${footer}</div>` : ''}`
  if (!sheet.open) sheet.showModal()
  sheet.scrollTop = 0
}

function coverEl(t, opts = {}) {
  const { interactive = false, loading = false, current = false } = opts
  const cls = ['cover', t.cover === null ? 'no-cover' : ''].filter(Boolean).join(' ')
  const style = t.cover === null ? '' : coverStyle(t.cover)
  const overlay = interactive
    ? `<span class="cover-overlay ${loading ? 'is-loading' : ''}">${icon(
        loading ? 'loader' : !t.playable ? 'music-2' : current && state.playing ? 'audio-lines' : 'play',
        loading ? 'spin' : '',
      )}</span>`
    : ''
  return `<span class="${cls}" style="${style}">${t.cover === null ? icon('music-2') : ''}${overlay}</span>`
}

function sourceLabel() {
  if (state.source === 'list') return state.playlists.find((p) => p.id === Number(state.seed))?.name || 'Плейлист'
  if (state.source === 'track') return byId(state.seed).title
  if (state.source === 'artist') return state.seed || 'Исполнитель'
  return sourcesMap[state.source] || 'Вся коллекция'
}

function renderSidebar() {
  const navHtml = navItems
    .map(
      ([key, ic, label]) =>
        `<button class="rail-btn ${state.page === key && !state.activeListId ? 'selected' : ''}" data-act="go:${key}" aria-label="${label}" title="${label}">${icon(ic)}<span>${label}</span></button>`,
    )
    .join('')

  const mobileSearchNav = `<button class="rail-btn mobile-only-nav ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск" title="Поиск">${icon('search')}<span>Поиск</span></button>`

  const playlistsHtml =
    `<button class="rail-btn ${state.page === 'library' && state.libFilter === 'liked' && !state.activeListId ? 'selected' : ''}" data-act="likes">${icon('heart')}<span>Любимое</span><span class="rail-count">${state.liked.size}</span></button>` +
    state.playlists
      .map(
        (p) =>
          `<button class="rail-btn ${state.page === 'library' && state.activeListId === p.id ? 'selected' : ''}" data-act="playlist:${p.id}">${icon('list-music')}<span class="ellipsis">${e(p.name)}</span><span class="rail-count">${p.ids.length}</span></button>`,
      )
      .join('')

  return `<aside class="rail">
    <div class="rail-head">${brandMark()}</div>
    <button class="rail-search ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск">${icon('search')}<span>Поиск</span></button>
    <nav class="rail-nav" aria-label="Основная навигация">${navHtml}${mobileSearchNav}</nav>
    <div class="rail-playlists">
      <div class="rail-section-head"><span>Плейлисты</span><button class="icon-btn" data-act="newPlaylist" aria-label="Новый плейлист">${icon('plus')}</button></div>
      ${playlistsHtml}
    </div>
    <div class="rail-bottom">
      <button class="rail-btn" data-act="import">${icon('plus')}<span>Добавить музыку</span></button>
      <button class="rail-btn ${state.page === 'settings' ? 'selected' : ''}" data-act="go:settings">${icon('settings')}<span>Настройки</span></button>
    </div>
  </aside>`
}

function renderMobileHeader(overHero = false) {
  return `<div class="mobile-head ${overHero ? 'over-hero' : ''}">
    ${brandMark()}
    <div class="flex">
      <button class="icon-btn" data-act="go:search" aria-label="Поиск">${icon('search')}</button>
      <button class="icon-btn" data-act="go:settings" aria-label="Настройки">${icon('settings')}</button>
    </div>
  </div>`
}

function renderSourceBanner() {
  if (!state.sourceJobsLeft) return ''
  return `<button class="source-banner" data-act="sourceStatus">${icon('loader', 'spin')}<span>поиск в источниках · осталось ${state.sourceJobsLeft}</span></button>`
}

function renderRow(t, index, opts = {}) {
  const {
    showNum = true,
    showAlbum = true,
    showActions = true,
    isCurrent = false,
    isPast = false,
    timelineIdx = null,
    when = '',
  } = opts
  const isLoading = t.id === state.preparingId
  const liked = state.liked.has(t.id)
  const pickAct = timelineIdx !== null ? `pickAt:${timelineIdx}` : `pick:${t.id}`

  const rowCls = ['row', isCurrent ? 'is-current' : '', isPast ? 'is-past' : ''].filter(Boolean).join(' ')
  return `<div class="${rowCls}" ${isCurrent ? 'data-current="true"' : ''}>
    <button class="row-pick" data-act="${pickAct}">
      ${showNum ? `<span class="row-num">${pad2(index + 1)}</span>` : ''}
      ${coverEl(t, { interactive: true, loading: isLoading, current: isCurrent })}
      <span class="row-meta">
        <span class="row-title-line">
          <b>${e(t.title)}</b>
          ${isCurrent && state.playing && !isLoading ? '<span class="eq"><i></i><i></i><i></i></span>' : ''}
        </span>
        <small>${e(t.artist)}${t.cover === null ? ' · без обложки' : ''}</small>
      </span>
    </button>
    ${showAlbum ? `<span class="row-album">${e(t.album)}</span>` : ''}
    ${when ? `<span class="row-when">${e(when)}</span>` : ''}
    ${availIcon(t)}
    <time class="row-time">${fmtTime(t.duration)}</time>
    ${showActions ? `<div class="row-acts"><button class="icon-btn ${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button><button class="icon-btn" data-act="menu:${t.id}" aria-label="Ещё">${icon('ellipsis')}</button></div>` : ''}
  </div>`
}

function renderHero() {
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.preparingId === t.id
  const [modeName] = modes[state.mode]

  const artHtml =
    t.cover !== null
      ? `<div class="hero-img" style="${coverStyle(t.cover)}"></div>`
      : `<div class="hero-fallback">${brandMark()}</div>`

  return `<section class="hero-stage">
    ${renderMobileHeader(true)}
    <div class="hero-art">${artHtml}</div>
    <div class="hero-col">
      <div class="station-line">
        <button class="flow-btn ${state.playing && !isPrep ? 'is-playing' : ''}" data-act="modeModal" aria-label="Режим Flow">
          <span class="live-dot"></span><span>${e(modeName)}</span>${icon('chevron-down')}
        </button>
        <span class="station-sep"></span>
        <button class="source-chip" data-act="sourceModal">${e(sourceLabel())}</button>
        <button class="tune-btn" data-act="tuneModal" aria-label="Параметры Flow" title="Параметры Flow">${icon('sliders-horizontal')}</button>
      </div>
      <div class="hero-now" style="--length:${t.title.length}">
        <h1>${e(t.title)}</h1>
        <div class="hero-artist-row">
          <p>${e(t.artist)}</p>
          ${availIcon(t)}
        </div>
      </div>
      <div class="seek" style="--p:${(state.seconds / t.duration) * 100}%">
        <div class="bar ${isPrep ? 'is-preparing' : ''}">
          <div class="ruler"></div>
          <div class="cursor"></div>
          <input type="range" min="0" max="${t.duration}" value="${state.seconds}" aria-label="Перемотка" ${isPrep ? 'disabled' : ''}>
        </div>
        <div class="times">
          <time class="pos">${isPrep ? 'Загрузка…' : fmtTime(state.seconds)}</time>
          <time>${fmtTime(t.duration)}</time>
        </div>
      </div>
      <div class="hero-controls">
        <button class="subtle" data-act="less:${t.id}" aria-label="Меньше такого" title="Меньше такого">${icon('circle-minus')}</button>
        <button class="solid" data-act="prev" aria-label="Предыдущий">${icon('skip-back')}</button>
        <button class="solid main-play" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">${icon(isPrep ? 'loader' : state.playing ? 'pause' : 'play', isPrep ? 'spin' : '')}</button>
        <button class="solid" data-act="next" aria-label="Следующий">${icon('skip-forward')}</button>
        <button class="${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button>
        <button class="subtle" data-act="menu:${t.id}" aria-label="Ещё" title="Ещё">${icon('ellipsis')}</button>
      </div>
    </div>
  </section>`
}

function renderHome() {
  return `${renderSourceBanner()}
    ${renderHero()}
    <section class="queue-wrap">
      <div class="qhead">
        <h2>Очередь</h2>
        <div class="qactions">
          <button class="btn ghost" data-act="scrollCurrent">${icon('audio-lines')}<span>К текущему</span></button>
          <button class="btn ghost" data-act="clearQueue">${icon('list-x')}<span>Очистить</span></button>
        </div>
      </div>
      <div class="track-list">
        ${
          state.timeline.length
            ? state.timeline
                .map((id, idx) =>
                  renderRow(byId(id), idx, {
                    timelineIdx: idx,
                    isCurrent: idx === state.currentIndex,
                    isPast: idx < state.currentIndex,
                  }),
                )
                .join('')
            : `<div class="empty-clean"><span class="kicker">Очередь</span><h3>Здесь пока тихо</h3><p>Запусти Flow или выбери трек в коллекции.</p><button class="btn primary" data-act="launchFlow">Запустить Flow</button></div>`
        }
      </div>
    </section>`
}

function renderTopbar(root, current = '', rightHtml = '') {
  return `${renderMobileHeader(false)}
    <div class="topbar">
      <div class="crumb"><span class="root">${e(root)}</span>${current ? `<span class="sep">/</span><strong class="ellipsis">${e(current)}</strong>` : ''}</div>
      <div class="flex">${rightHtml}</div>
    </div>`
}

// --- Dedicated Search Page with History ---
function renderSearch() {
  const q = state.searchQuery.trim().toLowerCase()
  const matchedTracks = q
    ? tracks.filter((t) => `${t.title} ${t.artist} ${t.album} ${t.genre}`.toLowerCase().includes(q))
    : []
  const matchedArtists = q ? [...new Set(matchedTracks.map((t) => t.artist))] : []

  const localResultsHtml = q
    ? `${
        matchedArtists.length
          ? `<div class="slab"><div class="slab-head"><strong>Исполнители</strong><span class="kicker">${matchedArtists.length}</span></div>
            <div class="flat-list">${matchedArtists
              .map(
                (a) =>
                  `<div class="flat-row"><span>${e(a)}</span><button class="link-act" data-act="fromArtist:${e(a)}">Flow по артисту ${icon('arrow-right')}</button></div>`,
              )
              .join('')}</div></div>`
          : ''
      }
      <div class="slab">
        <div class="slab-head"><strong>Треки</strong><span class="kicker">${matchedTracks.length}</span></div>
        ${
          matchedTracks.length
            ? `<div class="track-list">${matchedTracks.map((t, i) => renderRow(t, i)).join('')}</div>`
            : `<div class="empty-clean" style="padding:28px 18px"><h3>В коллекции ничего нет</h3><p>Попробуй поискать во внешних источниках.</p><button class="btn" data-act="searchScope:external">Искать во внешних источниках</button></div>`
        }
      </div>`
    : `<div class="slab">
        <div class="slab-head">
          <strong>История поиска</strong>
          ${state.searchHistory.length ? `<button class="btn ghost" data-act="clearSearchHist">Очистить</button>` : '<span class="kicker">0</span>'}
        </div>
        ${
          state.searchHistory.length
            ? `<div class="hist-list">${state.searchHistory
                .map(
                  (term, idx) =>
                    `<div class="hist-item"><button class="hist-pick" data-act="applySearch:${e(term)}">${icon('history')}<span>${e(term)}</span></button><button class="icon-btn" data-act="delSearchHist:${idx}" aria-label="Удалить">${icon('x')}</button></div>`,
                )
                .join('')}</div>`
            : `<div class="empty-clean" style="padding:24px 18px"><p>Недавних запросов пока нет.</p></div>`
        }
      </div>
      <div class="slab">
        <div class="slab-head"><strong>Недавно открывали</strong><span class="kicker">4</span></div>
        <div class="track-list">${[tracks[0], tracks[3], tracks[2], tracks[9]].map((t, i) => renderRow(t, i, { showNum: false })).join('')}</div>
      </div>`

  const externalResultsHtml = `<div class="slab">
      <div class="slab-head"><strong>Внешние источники</strong><button class="btn ghost" data-act="sourceStatus">Очередь поиска</button></div>
      <div class="flat-list">
        <div class="flat-row">
          <div><b>${e(state.searchQuery || 'Jon Hopkins — Open Eye Signal')}</b><small>OpenSubsonic · FLAC · 8:02</small></div>
          <button class="btn" data-act="simJobs">Добавить</button>
        </div>
        <div class="flat-row">
          <div><b>${e(state.searchQuery || 'Four Tet — Two Thousand and Seventeen')}</b><small>Openverse · CC0 · 4:12</small></div>
          <button class="btn" data-act="simJobs">Добавить</button>
        </div>
        <div class="flat-row">
          <div><b>${e(state.searchQuery || 'Jon Hopkins — Emerald Rush')}</b><small>YouTube Music · видео · 5:36</small></div>
          <button class="btn ghost" data-act="video:10">Открыть</button>
        </div>
      </div>
    </div>`

  return `${renderTopbar('Поиск', state.searchScope === 'local' ? 'Коллекция' : 'Внешние источники')}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="stack">
      <div class="big-search">
        ${icon('search')}
        <input id="pageSearch" type="search" value="${e(state.searchQuery)}" placeholder="Трек, исполнитель или альбом…" aria-label="Поиск">
        ${state.searchQuery ? `<button class="icon-btn" data-act="clearSearchInput" aria-label="Очистить">${icon('x')}</button>` : ''}
      </div>
      <div class="utabs" role="tablist">
        <button class="${state.searchScope === 'local' ? 'on' : ''}" data-act="searchScope:local">В коллекции <sup>${q ? matchedTracks.length : tracks.length}</sup></button>
        <button class="${state.searchScope === 'external' ? 'on' : ''}" data-act="searchScope:external">Внешние источники</button>
      </div>
    </div>
    <div id="searchBody" class="stack">${state.searchScope === 'local' ? localResultsHtml : externalResultsHtml}</div>
  </div>`
}

// --- Collection Page ---
function filteredLibrary() {
  let list = tracks.slice()
  if (state.activeListId) {
    const pl = state.playlists.find((p) => p.id === state.activeListId)
    list = (pl?.ids || []).map(byId)
  } else if (state.libFilter === 'device') list = list.filter((t) => t.availability === 'device')
  else if (state.libFilter === 'server') list = list.filter((t) => t.availability === 'server')
  else if (state.libFilter === 'liked') list = list.filter((t) => state.liked.has(t.id))
  else if (state.libFilter === 'missing') list = list.filter((t) => t.availability === 'remote')
  else if (state.libFilter === 'reports') list = list.filter((t) => state.reported.has(t.id))

  const q = state.libQuery.trim().toLowerCase()
  if (q) list = list.filter((t) => `${t.title} ${t.artist} ${t.album}`.toLowerCase().includes(q))
  return list
}

function libCount(key) {
  if (key === '') return tracks.length
  if (key === 'device') return tracks.filter((t) => t.availability === 'device').length
  if (key === 'server') return tracks.filter((t) => t.availability === 'server').length
  if (key === 'liked') return state.liked.size
  if (key === 'missing') return tracks.filter((t) => t.availability === 'remote').length
  if (key === 'reports') return state.reported.size
  return 0
}

function renderLibrary() {
  const activePl = state.playlists.find((p) => p.id === state.activeListId)
  const items = filteredLibrary()
  return `${renderTopbar(
    'Коллекция',
    activePl ? activePl.name : libTabs[state.libFilter],
    `${activePl ? `<button class="btn ghost" data-act="deletePlaylist:${activePl.id}">${icon('trash-2')}<span>Удалить</span></button>` : ''}<button class="btn primary" data-act="import">${icon('plus')}<span>Добавить</span></button>`,
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">${activePl ? 'Плейлист' : 'Библиотека'}</span>
        <h1>${activePl ? e(activePl.name) : 'Коллекция'}</h1>
      </div>
      <label class="prompt-search">
        <span class="p">›</span>
        <input id="libQuery" type="search" value="${e(state.libQuery)}" placeholder="фильтр коллекции">
      </label>
    </div>

    <div class="stack" style="gap:16px">
      <div class="spread" style="flex-wrap:wrap">
        <div class="utabs" role="tablist" style="border-bottom:0">
          ${Object.entries(libTabs)
            .map(
              ([k, label]) =>
                `<button class="${!state.activeListId && state.libFilter === k ? 'on' : ''}" data-act="libFilter:${k}">${label} <sup>${libCount(k)}</sup></button>`,
            )
            .join('')}
        </div>
        <div class="legend">
          <span>${availIcon({ id: -1, availability: 'device' })} устройство</span>
          <span>${availIcon({ id: -2, availability: 'server' })} сервер</span>
          <span>${availIcon({ id: -3, availability: 'remote' })} не скачан</span>
        </div>
      </div>

      <div class="slab">
        <div class="track-list" id="libResults">
          ${
            items.length
              ? items.map((t, i) => renderRow(t, i)).join('')
              : `<div class="empty-clean" style="padding:28px 18px"><h3>Здесь пусто</h3><p>Измени фильтр или добавь музыку в коллекцию.</p><button class="btn" data-act="import">Добавить музыку</button></div>`
          }
        </div>
      </div>
    </div>
  </div>`
}

// --- Listening History Page (replaces top-level Analytics) ---
function renderHistory() {
  const filters = { all: 'Все', finish: 'Дослушано', like: 'Лайки', skip: 'Пропуски' }
  const rows =
    state.historyFilter === 'all'
      ? state.historyLog
      : state.historyLog.filter((item) => item.status === state.historyFilter)
  const days = [...new Set(rows.map((r) => r.day))]

  return `${renderTopbar(
    'История',
    filters[state.historyFilter],
    `<button class="btn ghost" data-act="go:home">${icon('audio-lines')}<span>К плееру</span></button>`,
  )}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Журнал</span>
        <h1>История прослушиваний</h1>
      </div>
    </div>

    <div class="utabs" role="tablist">
      ${Object.entries(filters)
        .map(
          ([k, label]) =>
            `<button class="${state.historyFilter === k ? 'on' : ''}" data-act="histFilter:${k}">${label} <sup>${k === 'all' ? state.historyLog.length : state.historyLog.filter((r) => r.status === k).length}</sup></button>`,
        )
        .join('')}
    </div>

    ${
      days.length
        ? days
            .map((day) => {
              const items = rows.filter((r) => r.day === day)
              return `<div class="slab">
                <div class="slab-head"><strong>${day}</strong><span class="kicker">${items.length}</span></div>
                <div class="track-list">${items
                  .map((r, i) => renderRow(byId(r.id), i, { showNum: false, when: r.time }))
                  .join('')}</div>
              </div>`
            })
            .join('')
        : `<div class="slab"><div class="empty-clean" style="padding:28px 18px"><h3>Записей нет</h3><p>Здесь появится история прослушиваний.</p></div></div>`
    }
  </div>`
}

// --- Settings Page (with Analytics moved inside as a clean tab) ---
function renderSettingsAnalytics() {
  const genres = [
    ['Electronic', 18, 12],
    ['Ambient', 11, 9],
    ['IDM / Minimal', 9, 11],
    ['UK Garage', 7, 4],
    ['Synthwave', 5, 2],
  ]
  return `<div class="stack" style="gap:24px">
    <div class="metrics-row">
      <div><span class="kicker">На устройстве</span><strong>${tracks.filter((t) => t.availability === 'device').length}</strong></div>
      <div><span class="kicker">На сервере</span><strong>${tracks.filter((t) => t.availability === 'server').length}</strong></div>
      <div><span class="kicker">За 7 дней</span><strong>18</strong></div>
      <div><span class="kicker">Ошибка</span><strong>.142</strong></div>
    </div>

    <div class="grid-2">
      <div class="slab">
        <div class="slab-head"><strong>Веса сигналов</strong><span class="kicker">${state.cfg.auto ? 'авто' : 'ручные'}</span></div>
        ${Object.entries(modelsMeta)
          .map(
            ([, [name, w, count, likes, err]]) => `<div class="signal-row">
              <span>${name}</span>
              <div class="signal-meter"><i style="width:${Math.min(100, w * 230)}%"></i></div>
              <span class="mono muted" style="text-align:right">${count} · ${err.toFixed(2)} <b style="color:var(--ink)">${w.toFixed(2)}</b></span>
            </div>`,
          )
          .join('')}
      </div>

      <div class="slab">
        <div class="slab-head"><strong>Жанры · 7 дней</strong><span class="kicker">сейчас / прошлая</span></div>
        <div class="flat-list">
          ${genres
            .map(([g, cur, prev]) => {
              const d = cur - prev
              return `<div class="flat-row"><span>${g}</span><span class="mono">${cur} <span class="faint">/ ${prev}</span> &nbsp;<span class="${d >= 0 ? 'delta-pos' : 'delta-neg'}">${d >= 0 ? '+' + d : d}</span></span></div>`
            })
            .join('')}
        </div>
      </div>
    </div>

    <details>
      <summary>История обучения весов</summary>
      <div class="flat-list">
        <div class="flat-row"><span>№14 · Лайк · автообновление</span><button class="btn ghost" data-act="toast:Веса возвращены к №14">Вернуть</button></div>
        <div class="flat-row"><span>№13 · Пропуск · автообновление</span><button class="btn ghost" data-act="toast:Веса возвращены к №13">Вернуть</button></div>
        <div class="flat-row"><span>Сброс модели</span><button class="btn" data-act="toast:Исходные веса восстановлены">Исходные веса</button></div>
      </div>
    </details>
  </div>`
}

function renderSettings() {
  const permRow = (k, title, sub) =>
    `<label class="flat-row" style="cursor:pointer"><div><div>${title}</div><small>${sub}</small></div><input type="checkbox" class="switch" data-perm="${k}" ${state.permissions[k] ? 'checked' : ''}></label>`

  const tabBody =
    state.settingsTab === 'analytics'
      ? renderSettingsAnalytics()
      : state.settingsTab === 'sources'
        ? `<div class="slab">
            <div class="slab-head"><strong>Разрешённые источники</strong><button class="btn ghost" data-act="sourceStatus">Очередь поиска</button></div>
            <div class="flat-list">
              ${permRow('listenbrainz', 'ListenBrainz', 'Похожие треки по метаданным')}
              ${permRow('subsonic', 'OpenSubsonic', 'Файлы и обложки с подключённого сервера')}
              ${permRow('openverse', 'Openverse', 'Открытые аудиофайлы CC0')}
              ${permRow('jamendo', 'Jamendo', 'Потоки независимых артистов')}
              ${permRow('youtube', 'YouTube Music', 'Видео открывается отдельно от очереди')}
              ${permRow('automatic', 'Автопоиск при импорте', 'Искать недостающие файлы автоматически')}
            </div>
          </div>`
        : `<div class="stack" style="gap:24px">
            <div class="slab">
              <div class="slab-head"><strong>Flow</strong><span class="kicker dot">активен</span></div>
              <div class="flat-list">
                <div class="flat-row"><div><div>Параметры подбора</div><small>Новизна, похожесть, фильтр ИИ и веса</small></div><button class="btn" data-act="tuneModal">Настроить</button></div>
                <label class="flat-row" style="cursor:pointer"><div><div>Автозагрузка нескачанных треков</div><small>Скачивать на сервер при выборе в очереди</small></div><input type="checkbox" class="switch" data-setting="onDemand" ${state.onDemand ? 'checked' : ''}></label>
                <label class="flat-row"><div><div>Предзагрузка следующих треков</div><small>Кешировать заранее по позициям впереди</small></div><select class="compact-select" id="prefetchSel">${[0, 1, 2, 3, 5].map((n) => `<option value="${n}" ${state.prefetch === n ? 'selected' : ''}>${n || 'Выкл.'}</option>`).join('')}</select></label>
              </div>
            </div>

            <div class="slab">
              <div class="slab-head"><strong>Правила артистов</strong><button class="btn ghost" data-act="ruleModal">Добавить</button></div>
              <div class="flat-list">
                ${
                  Object.entries(state.rules)
                    .map(
                      ([name, kind]) =>
                        `<div class="flat-row"><span>${e(name)} <span class="faint">· ${kind === 'block' ? 'блокировка' : 'белый список'}</span></span><button class="icon-btn" data-act="unrule:${e(name)}" aria-label="Удалить">${icon('x')}</button></div>`,
                    )
                    .join('') || '<div class="flat-row faint">Правил пока нет</div>'
                }
              </div>
            </div>

            <div class="slab">
              <div class="slab-head"><strong>Библиотека и доступ</strong></div>
              <div class="flat-list">
                <div class="flat-row"><div><div>Хранилище</div><small>На устройстве ${tracks.filter((t) => t.availability === 'device').length} · на сервере ${tracks.filter((t) => t.availability === 'server').length}</small></div><button class="btn" data-act="import">Импорт</button></div>
                <div class="flat-row"><div><div>Сессия</div><small>Экран входа</small></div><button class="btn danger" data-act="loginModal">Выйти</button></div>
              </div>
            </div>
          </div>`

  const tabLabels = { general: 'Основные', sources: 'Источники', analytics: 'Аналитика' }
  return `${renderTopbar('Настройки', tabLabels[state.settingsTab])}
  <div class="page-body">
    <div class="utabs" role="tablist">
      ${Object.entries(tabLabels)
        .map(
          ([k, label]) =>
            `<button class="${state.settingsTab === k ? 'on' : ''}" data-act="settingsTab:${k}">${label}</button>`,
        )
        .join('')}
    </div>
    ${tabBody}
  </div>`
}

function renderMiniPlayer() {
  if (state.page === 'home') return ''
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.preparingId === t.id
  return `<div class="mini-player" style="--p:${(state.seconds / t.duration) * 100}%">
    <div class="mini-progress"><i></i></div>
    ${coverEl(t, { loading: isPrep })}
    <button class="mini-track-btn" data-act="go:home" aria-label="Открыть плеер">
      <b class="ellipsis">${e(t.title)}</b>
      <small class="ellipsis">${isPrep ? 'Загружаю трек…' : e(t.artist)}</small>
    </button>
    <button class="icon-btn hide-mobile ${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="Нравится">${icon('heart')}</button>
    <button class="mini-play solid" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">${icon(isPrep ? 'loader' : state.playing ? 'pause' : 'play', isPrep ? 'spin' : '')}</button>
    <button class="icon-btn" data-act="next" aria-label="Следующий">${icon('skip-forward')}</button>
  </div>`
}

function drawWaveform() {
  const ruler = $('.ruler')
  const bar = $('.bar')
  if (!ruler || !bar) return
  const width = bar.clientWidth || 320
  const count = Math.max(36, Math.floor(width / 4))
  let seed = currentTrack().id * 97 + 71
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  let html = ''
  for (let i = 0; i < count; i++) {
    const x = i / count
    const env = (0.28 + 0.72 * Math.sin(x * 18 + 1) ** 2) * (0.5 + 0.5 * Math.cos(42 * x + 2) ** 2)
    const h = 10 + env * (24 + 62 * rand())
    html += `<i style="height:${h}%;top:${50 - h / 2}%"></i>`
  }
  ruler.innerHTML = html
}

function updateProgress() {
  const t = currentTrack()
  const p = (state.seconds / t.duration) * 100 + '%'
  const seek = $('.seek')
  if (seek) seek.style.setProperty('--p', p)
  const pos = $('.seek .pos')
  if (pos && state.preparingId !== t.id) pos.textContent = fmtTime(state.seconds)
  const input = $('.bar input')
  if (input) input.value = state.seconds
  const mini = $('.mini-player')
  if (mini) mini.style.setProperty('--p', p)
}

function draw() {
  const content =
    state.page === 'home'
      ? renderHome()
      : state.page === 'search'
        ? renderSearch()
        : state.page === 'library'
          ? renderLibrary()
          : state.page === 'history'
            ? renderHistory()
            : renderSettings()

  $('#app').innerHTML = `${renderSidebar()}<main class="canvas">${content}</main>${renderMiniPlayer()}`
  const t = currentTrack()
  document.title = `F · ${t.title} — ${t.artist}`
  drawWaveform()
  updateProgress()

  const searchInp = $('#pageSearch')
  if (searchInp) {
    searchInp.focus()
    searchInp.setSelectionRange(searchInp.value.length, searchInp.value.length)
    searchInp.oninput = (ev) => {
      state.searchQuery = ev.target.value
      draw()
    }
    searchInp.onkeydown = (ev) => {
      if (ev.key === 'Enter' && state.searchQuery.trim()) {
        const term = state.searchQuery.trim()
        state.searchHistory = [term, ...state.searchHistory.filter((x) => x.toLowerCase() !== term.toLowerCase())].slice(0, 8)
      }
    }
  }

  const libInput = $('#libQuery')
  if (libInput) {
    libInput.oninput = (ev) => {
      state.libQuery = ev.target.value
      const box = $('#libResults')
      if (box) {
        const items = filteredLibrary()
        box.innerHTML = items.length
          ? items.map((tr, i) => renderRow(tr, i)).join('')
          : `<div class="empty-clean"><h3>Ничего не найдено</h3><p>Попробуй другой запрос.</p></div>`
      }
    }
  }

  const prefetchSel = $('#prefetchSel')
  if (prefetchSel) {
    prefetchSel.onchange = () => {
      state.prefetch = Number(prefetchSel.value)
      toast(`Предзагрузка: ${state.prefetch || 'выкл.'}`)
    }
  }
}

function activateTrack(t, timelineIdx = null) {
  if (!t.playable) {
    if (t.youtube && state.permissions.youtube) return openVideoModal(t)
    return openTrackMenu(t)
  }

  if (timelineIdx !== null && timelineIdx >= 0 && timelineIdx < state.timeline.length) {
    state.currentIndex = timelineIdx
  } else {
    const existing = state.timeline.indexOf(t.id)
    if (existing >= 0) state.currentIndex = existing
    else {
      state.timeline.splice(state.currentIndex + 1, 0, t.id)
      state.currentIndex++
    }
  }
  state.seconds = 0

  clearTimeout(prepareTimer)
  if (state.onDemand && t.availability === 'remote') {
    state.preparingId = t.id
    state.playing = false
    draw()
    toast(`Скачиваю «${t.title}»…`)
    prepareTimer = setTimeout(() => {
      t.availability = 'server'
      state.preparingId = null
      state.playing = true
      draw()
      toast(`Готово: ${t.title}`)
    }, 1350)
    return
  }

  state.preparingId = null
  state.playing = true
  draw()
}

// --- Modals ---
function openModeModal() {
  modal(
    'Режим Flow',
    `<div class="choice-list">
      ${Object.entries(modes)
        .map(
          ([k, [name, desc, ic]]) =>
            `<button class="choice ${state.mode === k ? 'on' : ''}" data-act="setMode:${k}">
              <span class="choice-left">${icon(ic)}<span><b>${name}</b><br><small>${desc}</small></span></span>
              ${state.mode === k ? icon('check') : ''}
            </button>`,
        )
        .join('')}
    </div>`,
  )
}

function openSourceModal() {
  modal(
    'Источник Flow',
    `<div class="choice-list">
      ${Object.entries(sourcesMap)
        .map(
          ([k, name]) =>
            `<button class="choice ${state.source === k ? 'on' : ''}" data-act="setSource:${k}">
              <span class="choice-left">${icon(k === 'list' ? 'list-music' : k === 'artist' ? 'mic' : k === 'track' ? 'music-2' : 'layers')}<span>${name}</span></span>
              ${state.source === k ? icon('check') : ''}
            </button>`,
        )
        .join('')}
    </div>`,
  )
}

function openTuneModal() {
  const sliderRow = (k, label) => {
    const val = state.cfg[k]
    return `<label class="field">
      <div class="spread"><span>${label}</span><span class="mono" id="lbl-${k}">${val === null ? '—' : Number(val).toFixed(2)}</span></div>
      <input type="range" min="0" max="1" step="0.01" value="${val ?? 0.5}" data-cfg="${k}">
    </label>`
  }
  const chkRow = (k, label) =>
    `<label class="field-row"><span>${label}</span><input type="checkbox" class="switch" data-cfg-bool="${k}" ${state.cfg[k] ? 'checked' : ''}></label>`

  modal(
    'Параметры Flow',
    `<div class="spread"><span class="kicker dot">${modes[state.mode][0]}</span><button class="btn ghost" data-act="toast:Параметры сброшены">Сбросить</button></div>
    ${['novelty', 'similarity', 'explore', 'recent'].map((k) => sliderRow(k, scaleLabels[k])).join('')}
    <label class="field-row"><span>Интервал артиста, треков</span><input type="number" min="0" max="50" value="${state.cfg.spacing}"></label>
    <details><summary>Звучание и настроение</summary><div class="stack">
      ${sliderRow('energy', scaleLabels.energy)}
      ${sliderRow('valence', scaleLabels.valence)}
      ${sliderRow('popularity', scaleLabels.popularity)}
      ${chkRow('strict', 'Только с известными значениями')}
    </div></details>
    <details><summary>Годы, жанры и языки</summary><div class="stack">
      <div class="grid-2"><label class="field">Год от<input type="number" value="${state.cfg.start}"></label><label class="field">Год до<input type="number" value="${state.cfg.end}"></label></div>
      <label class="field">Жанры<input type="text" placeholder="Через запятую"></label>
    </div></details>
    <details><summary>Знакомость и фильтр ИИ</summary><div class="stack">
      ${sliderRow('familiar', scaleLabels.familiar)}
      ${sliderRow('ai', scaleLabels.ai)}
      ${chkRow('auto', 'Автоматические веса')}
    </div></details>`,
    `<button class="btn ghost" data-act="close">Отмена</button><button class="btn primary" data-act="applyTune">Применить</button>`,
  )
}

function openTrackMenu(t) {
  const liked = state.liked.has(t.id)
  const availLabel =
    t.availability === 'device' ? 'На устройстве' : t.availability === 'server' ? 'На сервере' : 'Не скачан'
  modal(
    t.title,
    `<div class="flex">${coverEl(t)}<div class="grow"><b>${e(t.artist)}</b><br><small>${e(t.album)} · ${availLabel}</small></div>${availIcon(t)}</div>
    <div class="menu-list">
      ${t.playable ? `<button class="menu-item" data-act="pick:${t.id}">${icon('play')}<span>Воспроизвести</span></button>` : `<button class="menu-item" data-act="import">${icon('upload')}<span>Привязать аудиофайл</span></button>`}
      ${t.availability !== 'device' && t.playable ? `<button class="menu-item" data-act="downloadDevice:${t.id}">${icon('download')}<span>Скачать на устройство</span></button>` : ''}
      ${t.youtube && state.permissions.youtube ? `<button class="menu-item" data-act="video:${t.id}">${icon('play')}<span>Смотреть на YouTube</span></button>` : ''}
      <div class="menu-sep"></div>
      <button class="menu-item" data-act="why:${t.id}">${icon('info')}<span>Почему этот трек?</span></button>
      <button class="menu-item" data-act="addTo:${t.id}">${icon('list-plus')}<span>В плейлист</span></button>
      <button class="menu-item" data-act="fromTrack:${t.id}">${icon('radio')}<span>Flow по треку</span></button>
      <button class="menu-item" data-act="fromArtist:${e(t.artist)}">${icon('mic')}<span>Flow по артисту</span></button>
      <div class="menu-sep"></div>
      <button class="menu-item" data-act="like:${t.id}">${icon('heart')}<span>${liked ? 'Убрать лайк' : 'Нравится'}</span></button>
      <button class="menu-item" data-act="edit:${t.id}">${icon('pencil')}<span>Изменить признаки</span></button>
      <button class="menu-item" data-act="ruleModal:${e(t.artist)}">${icon('shield')}<span>Правило для артиста</span></button>
      <button class="menu-item danger" data-act="report:${t.id}">${icon('bot')}<span>${state.reported.has(t.id) ? 'Снять подозрение на ИИ' : 'Подозрение на ИИ'}</span></button>
    </div>`,
  )
}

function openWhyModal(t) {
  const w = t.why
  modal(
    'Почему этот трек?',
    `<h3>${e(t.artist)} — ${e(t.title)}</h3>
    ${
      w
        ? `<p>${w.fresh ? 'Незнакомый' : 'Знакомый'} · итог <b class="mono" style="color:var(--ink)">${w.score.toFixed(3)}</b> (до исследования — ${w.affinity.toFixed(3)}).</p>
           <div class="flat-list">${Object.entries(w.features)
             .map(
               ([k, v]) =>
                 `<div class="flat-row"><span>${modelsMeta[k]?.[0] || k}</span><span class="mono">${v.toFixed(2)} × ${(w.weights[k] || 0).toFixed(2)}</span></div>`,
             )
             .join('')}</div>`
        : '<p>Выбран из коллекции вручную.</p>'
    }
    <p>Обложка · ${t.cover !== null ? '/api/cover/' + t.id : 'нет (фолбэк)'}<br>ИИ · ${t.ai.toFixed(2)}</p>`,
  )
}

function openEditModal(t) {
  modal(
    'Признаки трека',
    `<p>${e(t.artist)} — ${e(t.title)}</p>
    <div class="grid-2">
      <label class="field">Жанр<input type="text" value="${e(t.genre)}"></label>
      <label class="field">Язык<input type="text" value="${e(t.language)}"></label>
      <label class="field">Год<input type="number" value="${t.year}"></label>
      <label class="field">Энергичность<input type="number" step="0.01" min="0" max="1" value="${t.energy}"></label>
      <label class="field">Настроение<input type="number" step="0.01" min="0" max="1" value="${t.valence}"></label>
      <label class="field">Подозрение на ИИ<input type="number" step="0.01" min="0" max="1" value="${t.ai}"></label>
    </div>`,
    `<button class="btn ghost" data-act="close">Отмена</button><button class="btn primary" data-act="saveEdit">Сохранить</button>`,
  )
}

function openImportModal() {
  modal(
    'Добавить музыку',
    `<div class="stack">
      <p>MP3, FLAC, M4A, WAV, OGG, Opus · до 150 МБ на файл.</p>
      <input type="file" multiple accept="audio/*,.flac,.opus,.m4a">
      <div><button class="btn primary" data-act="toast:Загрузка доступна в приложении">Загрузить аудио</button></div>
    </div>
    <details open><summary>Список треков</summary><div class="stack">
      <textarea placeholder="Bonobo — Kerala&#10;Four Tet — Angel Echoes"></textarea>
      <input type="text" placeholder="Название плейлиста (необязательно)">
      <div><button class="btn" data-act="toast:Список обработан">Импортировать</button></div>
    </div></details>
    <details><summary>Признаки с ноутбука (JSONL)</summary><div class="stack">
      <input type="file" accept=".jsonl">
      <div><button class="btn" data-act="toast:Признаки импортированы">Импортировать признаки</button></div>
    </div></details>`,
  )
}

function openSourceStatusModal() {
  modal(
    'Очередь поиска',
    `<p class="mono">в очереди ${state.sourceJobsLeft} · файлов 6 · потоков 1 · видео 1</p>
    <div class="flat-list">
      <div class="flat-row"><span><b>Open Eye Signal</b> <span class="faint">· Jon Hopkins</span></span>${availIcon(tracks[3])}</div>
      <div class="flat-row"><span><b>Two Thousand and Seventeen</b> <span class="faint">· Four Tet</span></span>${availIcon(tracks[5])}</div>
      <div class="flat-row"><span><b>Emerald Rush</b> <span class="faint">· Jon Hopkins</span></span>${availIcon(tracks[10])}</div>
    </div>`,
    state.sourceJobsLeft ? `<button class="btn danger" data-act="cancelJobs">Остановить</button>` : '',
  )
}

function openVideoModal(t) {
  state.playing = false
  draw()
  modal(
    t.title,
    `<div style="aspect-ratio:16/9;border-radius:8px;background:#090909;border:1px solid var(--line);display:grid;place-items:center;color:var(--muted)"><span>Внешнее видео YouTube</span></div>
    <p>Видео открывается отдельно от основной очереди Flow.</p>`,
  )
}

function openLoginModal() {
  modal(
    'Вход',
    `<div class="stack" style="align-items:center;padding:6px 0">
      <div style="margin-bottom:4px">${brandMark()}</div>
      <label class="field" style="width:100%">Пароль<input type="password" placeholder="••••••"></label>
      <button class="btn primary" style="width:100%" data-act="close">Войти</button>
    </div>`,
  )
}

function simulateJobs() {
  state.sourceJobsLeft = 3
  sheet.close()
  draw()
  clearInterval(jobTimer)
  jobTimer = setInterval(() => {
    state.sourceJobsLeft = Math.max(0, state.sourceJobsLeft - 1)
    if (!state.sourceJobsLeft) {
      clearInterval(jobTimer)
      toast('Поиск в источниках завершён')
    }
    draw()
  }, 1200)
}

function handleAction(raw) {
  const sep = raw.indexOf(':')
  const act = sep >= 0 ? raw.slice(0, sep) : raw
  const arg = sep >= 0 ? raw.slice(sep + 1) : ''

  switch (act) {
    case 'close':
      return sheet.close()
    case 'toast':
      return toast(arg)
    case 'go':
      state.page = arg
      state.activeListId = null
      window.scrollTo(0, 0)
      return draw()
    case 'likes':
      state.page = 'library'
      state.libFilter = 'liked'
      state.activeListId = null
      return draw()
    case 'playlist':
      state.page = 'library'
      state.activeListId = Number(arg)
      return draw()
    case 'deletePlaylist':
      state.playlists = state.playlists.filter((p) => p.id !== Number(arg))
      state.activeListId = null
      toast('Плейлист удалён')
      return draw()
    case 'newPlaylist':
      return modal(
        'Новый плейлист',
        `<input id="plName" type="text" placeholder="Название плейлиста">`,
        `<button class="btn ghost" data-act="close">Отмена</button><button class="btn primary" data-act="createPlaylist">Создать</button>`,
      )
    case 'createPlaylist': {
      const name = $('#plName')?.value.trim()
      if (!name) return toast('Введи название')
      state.playlists.push({ id: Date.now(), name, ids: [currentTrack().id] })
      sheet.close()
      toast(`Создан «${name}»`)
      return draw()
    }
    case 'libFilter':
      state.libFilter = arg
      state.activeListId = null
      return draw()
    case 'searchScope':
      state.searchScope = arg
      return draw()
    case 'applySearch':
      state.searchQuery = arg
      return draw()
    case 'clearSearchInput':
      state.searchQuery = ''
      return draw()
    case 'delSearchHist':
      state.searchHistory.splice(Number(arg), 1)
      return draw()
    case 'clearSearchHist':
      state.searchHistory = []
      return draw()
    case 'histFilter':
      state.historyFilter = arg
      return draw()
    case 'settingsTab':
      state.settingsTab = arg
      return draw()
    case 'downloadDevice': {
      const t = byId(arg)
      t.availability = 'device'
      sheet.close()
      toast(`«${t.title}» сохранён на устройстве`)
      return draw()
    }
    case 'pickAt':
      return activateTrack(byId(state.timeline[Number(arg)]), Number(arg))
    case 'pick':
      sheet.close()
      return activateTrack(byId(Number(arg)))
    case 'toggle':
      if (state.preparingId !== null) return
      state.playing = !state.playing
      return draw()
    case 'next': {
      if (!state.timeline.length) return
      const nextIdx = (state.currentIndex + 1) % state.timeline.length
      return activateTrack(byId(state.timeline[nextIdx]), nextIdx)
    }
    case 'prev': {
      if (state.seconds > 4) {
        state.seconds = 0
        return updateProgress()
      }
      if (!state.timeline.length) return
      const prevIdx = state.currentIndex > 0 ? state.currentIndex - 1 : state.timeline.length - 1
      return activateTrack(byId(state.timeline[prevIdx]), prevIdx)
    }
    case 'less': {
      toast('Будет меньше похожего')
      const nextIdx = (state.currentIndex + 1) % state.timeline.length
      return activateTrack(byId(state.timeline[nextIdx]), nextIdx)
    }
    case 'like': {
      const id = Number(arg)
      if (state.liked.has(id)) state.liked.delete(id)
      else state.liked.add(id)
      if (sheet.open) sheet.close()
      return draw()
    }
    case 'report': {
      const id = Number(arg)
      if (state.reported.has(id)) state.reported.delete(id)
      else state.reported.add(id)
      sheet.close()
      toast('Отметка обновлена')
      return draw()
    }
    case 'scrollCurrent': {
      const el = $('[data-current="true"]')
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' })
        el.classList.remove('flash')
        void el.offsetWidth
        el.classList.add('flash')
      }
      return
    }
    case 'clearQueue':
      state.timeline = [currentTrack().id]
      state.currentIndex = 0
      toast('Очередь очищена')
      return draw()
    case 'launchFlow':
      state.timeline = [7, 6, 8, 0, 1, 2, 3, 4, 5, 9]
      state.currentIndex = 3
      toast('Flow запущен')
      return draw()
    case 'modeModal':
      return openModeModal()
    case 'setMode':
      state.mode = arg
      sheet.close()
      toast(`Режим: ${modes[arg][0]}`)
      return draw()
    case 'sourceModal':
      return openSourceModal()
    case 'setSource':
      state.source = arg
      if (arg === 'list' && state.playlists[0]) state.seed = String(state.playlists[0].id)
      if (arg === 'artist') state.seed = currentTrack().artist
      if (arg === 'track') state.seed = String(currentTrack().id)
      sheet.close()
      toast(`Источник: ${sourceLabel()}`)
      return draw()
    case 'fromTrack':
      state.source = 'track'
      state.seed = arg
      sheet.close()
      state.page = 'home'
      toast(`Flow по треку «${byId(arg).title}»`)
      return draw()
    case 'fromArtist':
      state.source = 'artist'
      state.seed = arg
      sheet.close()
      state.page = 'home'
      toast(`Flow по артисту ${arg}`)
      return draw()
    case 'tuneModal':
      return openTuneModal()
    case 'applyTune':
      sheet.close()
      toast('Параметры Flow сохранены')
      return draw()
    case 'menu':
      return openTrackMenu(byId(arg))
    case 'why':
      return openWhyModal(byId(arg))
    case 'edit':
      return openEditModal(byId(arg))
    case 'saveEdit':
      sheet.close()
      return toast('Признаки сохранены')
    case 'addTo':
      return modal(
        'В плейлист',
        `<div class="choice-list">${state.playlists
          .map(
            (p) =>
              `<button class="choice" data-act="putIn:${p.id}:${arg}"><span class="choice-left">${icon('list-music')}<span>${e(p.name)}</span></span></button>`,
          )
          .join('')}</div>`,
      )
    case 'putIn': {
      const [pid, tid] = arg.split(':').map(Number)
      const pl = state.playlists.find((p) => p.id === pid)
      if (pl && !pl.ids.includes(tid)) pl.ids.push(tid)
      sheet.close()
      toast('Добавлено в плейлист')
      return draw()
    }
    case 'ruleModal':
      return modal(
        'Правило для артиста',
        `<input id="ruleArtist" type="text" value="${e(arg)}" placeholder="Имя исполнителя">`,
        `<button class="btn danger" data-act="addRule:block">Заблокировать</button><button class="btn primary" data-act="addRule:allow">В белый список</button>`,
      )
    case 'addRule': {
      const name = $('#ruleArtist')?.value.trim()
      if (!name) return toast('Введи имя')
      state.rules[name] = arg
      sheet.close()
      toast('Правило обновлено')
      return draw()
    }
    case 'unrule':
      delete state.rules[arg]
      toast('Правило удалено')
      return draw()
    case 'import':
      return openImportModal()
    case 'sourceStatus':
      return openSourceStatusModal()
    case 'video':
      return openVideoModal(byId(arg))
    case 'loginModal':
      return openLoginModal()
    case 'simJobs':
      return simulateJobs()
    case 'cancelJobs':
      clearInterval(jobTimer)
      state.sourceJobsLeft = 0
      sheet.close()
      toast('Поиск остановлен')
      return draw()
    default:
      return
  }
}

document.addEventListener('click', (ev) => {
  if (ev.target === sheet) {
    sheet.close()
    return
  }
  const el = ev.target.closest('[data-act]')
  if (el) handleAction(el.dataset.act)
})

document.addEventListener('input', (ev) => {
  if (ev.target.type === 'range' && ev.target.closest('.seek')) {
    state.seconds = Number(ev.target.value)
    updateProgress()
  }
  if (ev.target.dataset?.cfg) {
    const k = ev.target.dataset.cfg
    state.cfg[k] = Number(ev.target.value)
    const lbl = $('#lbl-' + k)
    if (lbl) lbl.textContent = state.cfg[k].toFixed(2)
  }
})

document.addEventListener('change', (ev) => {
  const perm = ev.target.dataset?.perm
  if (perm) {
    state.permissions[perm] = ev.target.checked
    toast('Разрешения сохранены')
  }
  if (ev.target.dataset?.setting === 'onDemand') {
    state.onDemand = ev.target.checked
    toast(state.onDemand ? 'Автозагрузка включена' : 'Автозагрузка выключена')
  }
  const cfgBool = ev.target.dataset?.cfgBool
  if (cfgBool) state.cfg[cfgBool] = ev.target.checked
})

window.addEventListener('keydown', (ev) => {
  if (ev.target.tagName === 'INPUT' || ev.target.tagName === 'TEXTAREA') return
  if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') {
    ev.preventDefault()
    state.page = 'search'
    draw()
    return
  }
  if (ev.code === 'Space' && !sheet.open && ev.target.tagName !== 'BUTTON') {
    ev.preventDefault()
    handleAction('toggle')
  }
  if (ev.key === 'ArrowRight' && !sheet.open) handleAction('next')
  if (ev.key === 'ArrowLeft' && !sheet.open) handleAction('prev')
})

window.addEventListener('resize', drawWaveform)

draw()
setInterval(() => {
  if (state.playing && state.preparingId === null && !sheet.open && !document.hidden) {
    const t = currentTrack()
    if (++state.seconds >= t.duration) handleAction('next')
    else updateProgress()
  }
}, 1000)
