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
const fmtTotal = (sec) => {
  const m = Math.floor(sec / 60)
  if (m < 60) return `${m} мин`
  const h = Math.floor(m / 60)
  const rem = m % 60
  return rem ? `${h} ч ${rem} мин` : `${h} ч`
}
const pad2 = (n) => String(n).padStart(2, '0')
const icon = (name, cls = '') =>
  `<svg class="i ${name} ${cls}" aria-hidden="true" viewBox="0 0 24 24">${icons[name] || ''}</svg>`
const coverPos = (idx) => `--cx:${(idx % 3) * 50}%;--cy:${Math.floor(idx / 3) * 50}%`

// Calligraphic script F brand mark
function brandMark() {
  return `<span class="brand-mark" aria-label="F"><svg class="mark-svg" viewBox="0 0 64 56" fill="none" aria-hidden="true">
    <path d="M23.5 23.8C17.2 26.8 11.4 23.8 12.2 17.4C13.1 10.2 21.8 6.4 33.4 8.2C42.2 9.6 49.8 13.4 55.6 10.6C57.6 9.6 58.6 7.8 57.8 6.2" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/>
    <path d="M39.8 11.8C34.2 14.5 31.1 20.6 28.4 28.4C25.9 35.8 23.6 43.2 17.8 46.8C12.2 50.2 5.4 47.9 5.6 42.1C5.8 37.3 10.8 34.4 15.6 35.8C18.6 36.7 19.6 39.6 17.6 41.8" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/>
    <path d="M37.4 13.4C33.8 17.6 31.3 23.4 29.1 29.8C27.2 35.4 25.1 40.9 21.6 44.5" stroke="currentColor" stroke-width="4.2" stroke-linecap="round"/>
    <path d="M18.8 30.8C22.4 26.2 28.4 25.4 34.4 27.1C38.8 28.3 43.2 27.6 45.4 23.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
  </svg></span>`
}

// Exact 4 Track Availability States (15px crisp SVGs):
// 1. device  -> white outline circle WITH checkmark (#f4f3ef)
// 2. server  -> white outline circle WITHOUT checkmark (EXACT same size, stroke width & #f4f3ef color!)
// 3. missing -> download arrow-down icon (clickable -> 1.2s spinner -> server)
// 4. failed  -> muted faded red X cross (#b55b5b, clickable -> retries 1.2s -> server)
const AVAIL_LABELS = {
  device: 'Скачан на устройстве',
  server: 'Есть на сервере',
  missing: 'Нет файла — скачать',
  failed: 'Ошибка загрузки — повторить',
}

function availSvg(kind) {
  if (kind === 'loading') {
    return `<svg viewBox="0 0 16 16" fill="none" class="spin" aria-hidden="true"><circle cx="8" cy="8" r="6" stroke="#ff884a" stroke-width="1.45" stroke-dasharray="23 15" stroke-linecap="round"/></svg>`
  }
  if (kind === 'device') {
    return `<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="6" stroke="#f4f3ef" stroke-width="1.4"/><path d="M5.3 8.15L7.15 10L10.8 6.15" stroke="#f4f3ef" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`
  }
  if (kind === 'server') {
    return `<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="6" stroke="#f4f3ef" stroke-width="1.4"/></svg>`
  }
  if (kind === 'failed') {
    return `<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4.6 4.6L11.4 11.4M11.4 4.6L4.6 11.4" stroke="#b55b5b" stroke-width="1.5" stroke-linecap="round"/></svg>`
  }
  // missing
  return `<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M8 2.6V10.1M5.1 7.4L8 10.3L10.9 7.4M3.1 12.8H12.9" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`
}

function availControl(t) {
  if (state.downloadingIds.has(t.id)) {
    return `<span class="avail-btn loading" title="Загрузка…">${availSvg('loading')}</span>`
  }
  const kind = t.availability
  if (kind === 'missing' || kind === 'failed') {
    return `<button class="avail-btn ${kind}" data-act="fetch:${t.id}" title="${AVAIL_LABELS[kind]}" aria-label="${AVAIL_LABELS[kind]}">${availSvg(kind)}</button>`
  }
  return `<span class="avail-btn ${kind}" title="${AVAIL_LABELS[kind]}" aria-label="${AVAIL_LABELS[kind]}">${availSvg(kind)}</span>`
}

function availBadgeStatic(kind) {
  return `<span class="avail ${kind}">${availSvg(kind)}</span>`
}

// Demo Track Catalog — includes ALL 4 states (device, server, missing, failed) + 1 cover: null fallback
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
    title: 'Outlier',
    artist: 'Bonobo',
    album: 'Migration',
    duration: 475,
    cover: 0,
    playable: true,
    availability: 'server',
    year: 2017,
    genre: 'Electronic',
    language: 'Инструментал',
    energy: 0.78,
    valence: 0.49,
    ai: 0.02,
    why: {
      score: 0.86,
      affinity: 0.83,
      fresh: false,
      features: { taste: 0.9, sound: 0.85, session: 0.79 },
      weights: { taste: 0.36, sound: 0.28, session: 0.12 },
    },
  },
  {
    id: 2,
    title: 'Angel Echoes',
    artist: 'Four Tet',
    album: 'There Is Love in You',
    duration: 240,
    cover: 1,
    playable: true,
    availability: 'server',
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
    id: 3,
    title: 'A Walk',
    artist: 'Tycho',
    album: 'Dive',
    duration: 316,
    cover: 2,
    playable: true,
    availability: 'device',
    year: 2011,
    genre: 'Ambient',
    language: 'Инструментал',
    energy: 0.58,
    valence: 0.63,
    ai: 0.01,
    why: {
      score: 0.88,
      affinity: 0.84,
      fresh: false,
      features: { taste: 0.92, sound: 0.84, lists: 0.79 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14 },
    },
  },
  {
    id: 4,
    title: 'Open Eye Signal',
    artist: 'Jon Hopkins',
    album: 'Immunity',
    duration: 482,
    cover: 3,
    playable: true,
    availability: 'missing',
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
    id: 5,
    title: 'Looped',
    artist: 'Kiasmos',
    album: 'Kiasmos',
    duration: 360,
    cover: 4,
    playable: true,
    availability: 'server',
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
    id: 6,
    title: 'Two Thousand and Seventeen',
    artist: 'Four Tet',
    album: 'New Energy',
    duration: 252,
    cover: 5,
    playable: true,
    availability: 'failed',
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
    id: 7,
    title: 'Loud Places',
    artist: 'Jamie xx',
    album: 'In Colour',
    duration: 283,
    cover: 7,
    playable: true,
    availability: 'device',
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
    availability: 'missing',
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
    album: 'Immunity',
    duration: 336,
    cover: 3,
    playable: true,
    availability: 'failed',
    youtube: 'emerald',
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
  {
    id: 11,
    title: 'Awake',
    artist: 'Tycho',
    album: 'Dive',
    duration: 283,
    cover: 2,
    playable: true,
    availability: 'server',
    year: 2014,
    genre: 'Ambient',
    language: 'Инструментал',
    energy: 0.63,
    valence: 0.69,
    ai: 0.01,
    why: {
      score: 0.81,
      affinity: 0.78,
      fresh: false,
      features: { taste: 0.84, sound: 0.8 },
      weights: { taste: 0.36, sound: 0.28 },
    },
  },
]

const modes = {
  mix: ['Flow', 'Баланс любимого и нового в твоём вкусе', 'compass'],
  new: ['Открытия', 'Только незнакомая музыка и свежие релизы', 'sparkles'],
  forgotten: ['Забытое', 'Из старых лайков, что давно не звучали', 'history'],
  venture: ['Эксперимент', 'Смелее привычных артистов и жанров', 'orbit'],
}

const navItems = [
  ['listen', 'audio-lines', 'Слушать'],
  ['flow', 'compass', 'Flow'],
  ['library', 'library', 'Коллекция'],
  ['history', 'history', 'История'],
]

const sourcesMap = {
  all: ['Вся коллекция', 'layers'],
  recent: ['Недавнее', 'clock-3'],
  list: ['Плейлист', 'list-music'],
  artist: ['Исполнитель', 'mic'],
  track: ['Трек', 'music-2'],
}

const modelsMeta = {
  taste: ['Личный вкус', 0.36, 42, 0.118],
  sound: ['Звучание', 0.28, 38, 0.132],
  related: ['ListenBrainz', 0.16, 19, 0.184],
  lists: ['Плейлисты', 0.14, 15, 0.141],
  session: ['Текущая сессия', 0.12, 29, 0.159],
  mood: ['Фильтры', 0.1, 14, 0.172],
  social: ['Похожие слушатели', 0.08, 11, 0.205],
}

const scaleLabels = {
  novelty: 'Незнакомая музыка',
  similarity: 'Похожесть звучания',
  explore: 'Экспериментальность',
  recent: 'Влияние недавнего',
  energy: 'Энергичность',
  valence: 'Настроение',
  popularity: 'Популярность',
  familiar: 'Знакомость после прослушивания',
  ai: 'Порог подозрения на ИИ',
}

const initialPage = new URLSearchParams(location.search).get('page')
const validPages = new Set(['listen', 'flow', 'library', 'playlist', 'search', 'history', 'settings'])

const state = {
  page: validPages.has(initialPage) ? initialPage : 'listen',
  prevPage: 'library',
  mode: 'mix',
  source: 'all',
  seed: '',
  contextName: 'Flow',
  timeline: [7, 8, 2, 0, 1, 3, 4, 5, 6, 9, 10],
  currentIndex: 3,
  seconds: 88,
  playing: true,
  downloadingIds: new Set(),
  liked: new Set([0, 3, 7, 11]),
  reported: new Set(),
  railMode: 'pinned', // 'pinned' | 'recent'
  playlists: [
    {
      id: 1,
      name: 'В дороге',
      desc: 'Ровный электронный темп для ночной трассы и длинных переездов.',
      ids: [0, 3, 4, 5, 11],
      pinned: true,
      lastPlayed: 1,
    },
    {
      id: 2,
      name: 'После полуночи',
      desc: 'Тихий гараж, плёночные демо и глубокий низ для поздних часов.',
      ids: [8, 7, 9, 6, 2],
      pinned: true,
      lastPlayed: 2,
    },
    {
      id: 3,
      name: 'Для работы',
      desc: 'Инструментальный фокус без резких перепадов и вокала.',
      ids: [2, 5, 1, 3, 10],
      pinned: false,
      lastPlayed: 3,
    },
    {
      id: 4,
      name: 'Новые находки',
      desc: 'Незнакомые релизы и очереди загрузки из внешних каталогов.',
      ids: [4, 6, 9, 10],
      pinned: false,
      lastPlayed: 4,
    },
  ],
  detailKind: 'playlist', // 'playlist' | 'album'
  detailId: 1,
  libTab: 'albums', // 'albums' | 'artists' | 'playlists' | 'tracks'
  trackFilter: 'all', // 'all' | 'device' | 'server' | 'missing' | 'failed' | 'liked'
  libQuery: '',
  searchQuery: '',
  searchScope: 'local', // 'local' | 'external'
  searchHistory: ['Bonobo', 'Migration', 'Jon Hopkins', 'Burial Untrue', 'ambient'],
  historyFilter: 'all', // 'all' | 'finish' | 'like' | 'skip'
  historyLog: [
    { id: 0, day: 'Сегодня', time: '19:18', status: 'finish' },
    { id: 8, day: 'Сегодня', time: '19:13', status: 'finish' },
    { id: 3, day: 'Сегодня', time: '19:07', status: 'like' },
    { id: 7, day: 'Сегодня', time: '18:54', status: 'finish' },
    { id: 1, day: 'Вчера', time: '23:41', status: 'finish' },
    { id: 5, day: 'Вчера', time: '23:32', status: 'finish' },
    { id: 6, day: 'Вчера', time: '23:27', status: 'skip' },
    { id: 2, day: 'Вчера', time: '22:15', status: 'like' },
    { id: 9, day: 'На этой неделе', time: '27 дек', status: 'finish' },
    { id: 4, day: 'На этой неделе', time: '26 дек', status: 'finish' },
  ],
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
    'Synth Loop Farm': 'block',
    Bonobo: 'allow',
  },
  cfg: {
    novelty: 0.42,
    similarity: 0.71,
    explore: 0.28,
    recent: 0.35,
    energy: 0.62,
    valence: 0.48,
    popularity: 0.5,
    ai: 0.7,
    familiar: 0.65,
    strict: false,
    auto: true,
    spacing: 3,
    start: 2005,
    end: 2026,
  },
}

const byId = (id) => tracks.find((t) => t.id === Number(id)) || tracks[0]
const currentTrack = () => byId(state.timeline[state.currentIndex] ?? 0)

function getAlbums() {
  const map = new Map()
  for (const t of tracks) {
    if (!map.has(t.album)) {
      map.set(t.album, {
        id: t.album,
        title: t.album,
        artist: t.artist,
        year: t.year,
        cover: t.cover,
        ids: [],
      })
    }
    map.get(t.album).ids.push(t.id)
  }
  return [...map.values()]
}

function getArtists() {
  const map = new Map()
  for (const t of tracks) {
    if (!map.has(t.artist)) {
      map.set(t.artist, { name: t.artist, cover: t.cover, albums: new Set(), ids: [] })
    }
    const a = map.get(t.artist)
    a.albums.add(t.album)
    a.ids.push(t.id)
  }
  return [...map.values()].map((a) => ({ ...a, albumCount: a.albums.size }))
}

let toastTimer, jobTimer
const downloadTimers = new Map()

function toast(msg) {
  clearTimeout(toastTimer)
  ;(sheet.open ? sheet : document.body).append(toastEl)
  toastEl.hidden = false
  toastEl.textContent = msg
  toastTimer = setTimeout(() => {
    toastEl.hidden = true
  }, 2500)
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
  const style = t.cover === null ? '' : coverPos(t.cover)
  const overlay = interactive
    ? `<span class="cover-overlay ${loading ? 'is-loading' : ''}">${icon(
        loading ? 'loader' : current && state.playing ? 'audio-lines' : 'play',
        loading ? 'spin' : '',
      )}</span>`
    : ''
  return `<span class="${cls}" style="${style}">${t.cover === null ? icon('music-2') : ''}${overlay}</span>`
}

function triggerDownload(trackId, onDone = null) {
  const t = byId(trackId)
  if (state.downloadingIds.has(t.id)) return
  state.downloadingIds.add(t.id)
  draw()
  toast(t.availability === 'failed' ? `Повтор загрузки: ${t.title}` : `Загружаю: ${t.title}`)
  clearTimeout(downloadTimers.get(t.id))
  const timer = setTimeout(() => {
    state.downloadingIds.delete(t.id)
    downloadTimers.delete(t.id)
    t.availability = 'server'
    if (onDone) onDone(t)
    draw()
    toast(`Доступно на сервере: ${t.title}`)
  }, 1200)
  downloadTimers.set(t.id, timer)
}

function sourceLabel() {
  if (state.source === 'list') return state.playlists.find((p) => p.id === Number(state.seed))?.name || 'Плейлист'
  if (state.source === 'track') return byId(state.seed).title
  if (state.source === 'artist') return state.seed || 'Исполнитель'
  return sourcesMap[state.source]?.[0] || 'Вся коллекция'
}

// --- Sidebar ---
function renderSidebar() {
  const navHtml = navItems
    .map(
      ([key, ic, label]) =>
        `<button class="rail-btn ${state.page === key ? 'selected' : ''}" data-act="go:${key}" aria-label="${label}" title="${label}">${icon(ic)}<span>${label}</span></button>`,
    )
    .join('')

  const mobileSearch = `<button class="rail-btn mobile-only-nav ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск">${icon('search')}<span>Поиск</span></button>`

  const shownPlaylists =
    state.railMode === 'pinned'
      ? state.playlists.filter((p) => p.pinned)
      : [...state.playlists].sort((a, b) => a.lastPlayed - b.lastPlayed)

  const plListHtml =
    shownPlaylists.length > 0
      ? shownPlaylists
          .map(
            (p) =>
              `<button class="rail-btn ${state.page === 'playlist' && state.detailKind === 'playlist' && state.detailId === p.id ? 'selected' : ''}" data-act="openPlaylist:${p.id}">${icon('list-music')}<span class="ellipsis">${e(p.name)}</span>${p.pinned && state.railMode === 'recent' ? '<span class="rail-pin-dot" title="Закреплён"></span>' : ''}<span class="rail-count">${p.ids.length}</span></button>`,
          )
          .join('')
      : `<div class="rail-empty">Нет закреплённых.<br>Открой плейлист и нажми «Закрепить».</div>`

  return `<aside class="rail">
    <div class="rail-head">
      ${brandMark()}
      <span class="rail-spec">STUDIO // 03</span>
    </div>
    <button class="rail-search ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск">
      ${icon('search')}<span>Поиск</span>
    </button>
    <nav class="rail-nav" aria-label="Основная навигация">${navHtml}${mobileSearch}</nav>
    <div class="rail-playlists">
      <div class="rail-section-head">
        <span>Плейлисты</span>
        <button class="icon-btn" data-act="newPlaylist" aria-label="Новый плейлист" title="Новый плейлист">${icon('plus')}</button>
      </div>
      <div class="rail-seg" role="tablist" aria-label="Фильтр плейлистов">
        <button class="${state.railMode === 'pinned' ? 'on' : ''}" data-act="railMode:pinned">Закреплённые</button>
        <button class="${state.railMode === 'recent' ? 'on' : ''}" data-act="railMode:recent">Недавние</button>
      </div>
      <button class="rail-btn ${state.page === 'library' && state.libTab === 'tracks' && state.trackFilter === 'liked' ? 'selected' : ''}" data-act="likes">
        ${icon('heart')}<span>Любимое</span><span class="rail-count">${state.liked.size}</span>
      </button>
      ${plListHtml}
    </div>
    <div class="rail-bottom">
      <button class="rail-btn" data-act="import">${icon('plus')}<span>Добавить музыку</span></button>
      <button class="rail-btn ${state.page === 'settings' ? 'selected' : ''}" data-act="go:settings">${icon('settings')}<span>Настройки</span></button>
    </div>
  </aside>`
}

function renderMobileHeader() {
  return `<div class="mobile-head">
    ${brandMark()}
    <div class="flex">
      <button class="icon-btn" data-act="go:search" aria-label="Поиск">${icon('search')}</button>
      <button class="icon-btn" data-act="go:settings" aria-label="Настройки">${icon('settings')}</button>
    </div>
  </div>`
}

function renderTopbar(root, current = '', rightHtml = '', backAct = '') {
  const rootEl = backAct
    ? `<button class="back-btn" data-act="${backAct}">${icon('chevron-left')}<span>${e(root)}</span></button>`
    : `<span class="root">${e(root)}</span>`
  return `${renderMobileHeader()}
    <div class="topbar">
      <div class="crumb">${rootEl}${current ? `<span class="sep">/</span><strong class="ellipsis">${e(current)}</strong>` : ''}</div>
      <div class="flex">${rightHtml}</div>
    </div>`
}

function renderSourceBanner() {
  if (!state.sourceJobsLeft) return ''
  return `<button class="source-banner" data-act="sourceStatus">${icon('loader', 'spin')}<span>поиск в источниках · осталось ${state.sourceJobsLeft}</span></button>`
}

// --- Track Row & Table Header ---
function renderTrackTableHead(opts = {}) {
  const { showAlbum = true, rightLabel = '' } = opts
  return `<div class="track-table-head ${!showAlbum ? 'no-album' : ''}">
    <span># &nbsp;&nbsp;Название</span>
    ${showAlbum ? '<span class="th-album">Альбом</span>' : `<span>${e(rightLabel)}</span>`}
    <span class="th-center" title="Доступность">${icon('circle')}</span>
    <span class="th-right" title="Длительность">${icon('clock-3')}</span>
    <span></span>
  </div>`
}

function renderRow(t, index, opts = {}) {
  const {
    showNum = true,
    showAlbum = true,
    isCurrent = false,
    isPast = false,
    timelineIdx = null,
    when = '',
    status = '',
  } = opts
  const isLoading = state.downloadingIds.has(t.id)
  const liked = state.liked.has(t.id)
  const pickAct = timelineIdx !== null ? `pickAt:${timelineIdx}` : `pick:${t.id}`
  const cls = [
    'row',
    isCurrent ? 'is-current' : '',
    isPast ? 'is-past' : '',
    when ? 'with-when' : !showAlbum ? 'no-album' : '',
  ]
    .filter(Boolean)
    .join(' ')

  const statusLabels = { finish: 'дослушано', like: 'лайк', skip: 'пропуск' }

  return `<div class="${cls}" ${isCurrent ? 'data-current="true"' : ''}>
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
    ${showAlbum && !when ? `<span class="row-album">${e(t.album)}</span>` : ''}
    ${when ? `<span class="row-when">${status ? `<span class="status-tag ${status}">${statusLabels[status] || status}</span>` : ''}<span>${e(when)}</span></span>` : ''}
    ${availControl(t)}
    <time class="row-time">${fmtTime(t.duration)}</time>
    <div class="row-acts">
      <button class="icon-btn ${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button>
      <button class="icon-btn" data-act="menu:${t.id}" aria-label="Ещё">${icon('ellipsis')}</button>
    </div>
  </div>`
}

// --- Screen 1: Listen (01 Кадр Hero + Unified Queue Timeline) ---
function renderListen() {
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.downloadingIds.has(t.id)
  const artHtml =
    t.cover !== null
      ? `<div class="hero-img" style="${coverPos(t.cover)}"></div>`
      : `<div class="hero-fallback">${brandMark()}<span>NO COVER ART</span></div>`

  return `${renderSourceBanner()}
    <section class="hero-stage">
      ${renderMobileHeader()}
      <div class="hero-art">${artHtml}</div>
      <div class="hero-col">
        <div class="station-line">
          <button class="context-badge ${state.playing && !isPrep ? 'is-playing' : ''}" data-act="modeModal" title="Сменить режим">
            <span class="live-dot"></span><span>${e(state.contextName)}</span>${icon('chevron-down')}
          </button>
          <span class="station-divider"></span>
          <span class="station-meta">${e(t.genre)} · ${t.year}</span>
          <button class="icon-btn" data-act="tuneModal" aria-label="Параметры Flow" title="Параметры Flow" style="margin-left:auto">${icon('sliders-horizontal')}</button>
        </div>

        <div class="hero-now">
          <h1>${e(t.title)}</h1>
          <div class="hero-artist-row">
            <p>${e(t.artist)}</p>
            <span class="hero-album-tag">${e(t.album)}</span>
            ${availControl(t)}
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
          <button class="ctrl-btn subtle" data-act="less:${t.id}" aria-label="Меньше такого" title="Меньше такого">${icon('circle-minus')}</button>
          <button class="ctrl-btn" data-act="prev" aria-label="Предыдущий">${icon('skip-back')}</button>
          <button class="ctrl-btn main-play" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">${icon(isPrep ? 'loader' : state.playing ? 'pause' : 'play', isPrep ? 'spin' : '')}</button>
          <button class="ctrl-btn" data-act="next" aria-label="Следующий">${icon('skip-forward')}</button>
          <button class="ctrl-btn ${liked ? 'liked' : 'subtle'}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button>
          <span class="ctrl-spacer"></span>
          <button class="ctrl-btn subtle" data-act="menu:${t.id}" aria-label="Ещё" title="Ещё">${icon('ellipsis')}</button>
        </div>
      </div>
    </section>

    <section class="queue-wrap">
      <div class="qhead">
        <div class="qhead-title">
          <h2>Очередь</h2>
          <span class="kicker">${e(state.contextName)}</span>
        </div>
        <div class="qactions">
          <button class="btn ghost" data-act="scrollCurrent">${icon('audio-lines')}<span>К текущему</span></button>
          <button class="btn ghost" data-act="clearQueue">${icon('list-x')}<span>Очистить</span></button>
        </div>
      </div>
      ${state.timeline.length ? renderTrackTableHead() : ''}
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
            : `<div class="empty-clean"><span class="kicker">Очередь</span><h3>Здесь пока тихо</h3><p>Запусти Flow или выбери альбом или плейлист в коллекции.</p><button class="btn primary" data-act="launchFlow">Запустить Flow</button></div>`
        }
      </div>
    </section>`
}

// --- Screen 2: Flow Hardware Control Deck ---
function renderFlow() {
  const fader = (k, label) => {
    const v = state.cfg[k]
    return `<label class="fader">
      <div class="fader-top"><span>${label}</span><span class="fader-val" id="flow-lbl-${k}">${v.toFixed(2)}</span></div>
      <input type="range" class="studio-range" min="0" max="1" step="0.01" value="${v}" style="--pct:${v * 100}%" data-cfg="${k}">
    </label>`
  }

  return `${renderTopbar('Flow', modes[state.mode][0])}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Консоль подбора</span>
        <h1>Flow</h1>
      </div>
      <div class="legend">
        <span>активно: <b class="mono" style="color:var(--ink)">${e(modes[state.mode][0])}</b></span>
        <span>источник: <b class="mono" style="color:var(--ink)">${e(sourceLabel())}</b></span>
      </div>
    </div>

    <div class="flow-deck">
      <div class="stack" style="gap:18px">
        <div class="deck-panel">
          <div class="deck-head">
            <span class="led-label"><span class="led"></span>01 · Режим генерации</span>
            <span class="kicker">4 режима</span>
          </div>
          <div class="deck-body">
            <div class="mode-grid">
              ${Object.entries(modes)
                .map(
                  ([k, [name, desc, ic]]) =>
                    `<button class="mode-key ${state.mode === k ? 'on' : ''}" data-act="pickFlowMode:${k}">
                      <div class="mode-key-top"><b>${name}</b>${icon(ic)}</div>
                      <small>${desc}</small>
                    </button>`,
                )
                .join('')}
            </div>
          </div>
        </div>

        <div class="deck-panel">
          <div class="deck-head">
            <span class="led-label">02 · Источник сессии</span>
            <span class="kicker">${e(sourceLabel())}</span>
          </div>
          <div class="deck-body">
            <div class="source-keys">
              ${Object.entries(sourcesMap)
                .map(
                  ([k, [name, ic]]) =>
                    `<button class="source-key ${state.source === k ? 'on' : ''}" data-act="pickFlowSource:${k}">${icon(ic)}<span>${name}</span></button>`,
                )
                .join('')}
            </div>
            ${
              state.source === 'list'
                ? `<div class="chip-strip">${state.playlists
                    .map(
                      (p) =>
                        `<button class="chip-key ${String(state.seed) === String(p.id) ? 'on' : ''}" data-act="pickFlowSeed:${p.id}">${e(p.name)}</button>`,
                    )
                    .join('')}</div>`
                : state.source === 'artist'
                  ? `<div class="chip-strip">${getArtists()
                      .map(
                        (a) =>
                          `<button class="chip-key ${state.seed === a.name ? 'on' : ''}" data-act="pickFlowSeed:${e(a.name)}">${e(a.name)}</button>`,
                      )
                      .join('')}</div>`
                  : ''
            }
          </div>
        </div>

        <div class="deck-panel">
          <div class="deck-head">
            <span class="led-label">03 · Тонкая настройка весов</span>
            <button class="btn ghost" data-act="resetFlow" style="height:26px;padding:0 8px;font-size:11px">Сбросить</button>
          </div>
          <div class="deck-body">
            <div class="grid-2" style="gap:18px">
              ${fader('novelty', scaleLabels.novelty)}
              ${fader('similarity', scaleLabels.similarity)}
              ${fader('explore', scaleLabels.explore)}
              ${fader('recent', scaleLabels.recent)}
              ${fader('energy', scaleLabels.energy)}
              ${fader('valence', scaleLabels.valence)}
            </div>
          </div>
          <div class="launch-bar">
            <span class="mono muted" style="font-size:11px">Очередь обновится и откроется в «Слушать»</span>
            <button class="btn primary lg" data-act="launchFlow">${icon('play')}<span>Запустить Flow</span></button>
          </div>
        </div>
      </div>

      <div class="stack" style="gap:18px">
        <div class="deck-panel">
          <div class="deck-head">
            <span class="led-label">Телеметрия</span>
            <span class="kicker">${state.cfg.auto ? 'автовеса' : 'ручной'}</span>
          </div>
          <div class="deck-body">
            <div class="readout-box">
              <div class="readout-item"><span>Режим</span><strong>${e(modes[state.mode][0])}</strong></div>
              <div class="readout-item"><span>Интервал</span><strong>${state.cfg.spacing} трека</strong></div>
              <div class="readout-item"><span>Эпоха</span><strong>${state.cfg.start}–${state.cfg.end}</strong></div>
              <div class="readout-item"><span>Порог ИИ</span><strong>${state.cfg.ai.toFixed(2)}</strong></div>
            </div>
            <label class="field-row" style="cursor:pointer">
              <span>Только с известными тегами</span>
              <input type="checkbox" class="switch" data-cfg-bool="strict" ${state.cfg.strict ? 'checked' : ''}>
            </label>
            <label class="field-row" style="cursor:pointer">
              <span>Автообновление весов</span>
              <input type="checkbox" class="switch" data-cfg-bool="auto" ${state.cfg.auto ? 'checked' : ''}>
            </label>
            ${fader('ai', scaleLabels.ai)}
            <label class="field-row">
              <span>Интервал повтора артиста</span>
              <input type="number" class="compact-select" style="width:68px" id="flowSpacing" min="0" max="20" value="${state.cfg.spacing}">
            </label>
          </div>
        </div>

        <div class="deck-panel">
          <div class="deck-head">
            <span class="led-label">Доступность пула</span>
            <span class="kicker">${tracks.length} треков</span>
          </div>
          <div class="flat-list">
            <div class="flat-row">
              <span class="flex">${availBadgeStatic('device')}<span>На устройстве</span></span>
              <span class="mono">${tracks.filter((t) => t.availability === 'device').length}</span>
            </div>
            <div class="flat-row">
              <span class="flex">${availBadgeStatic('server')}<span>На сервере</span></span>
              <span class="mono">${tracks.filter((t) => t.availability === 'server').length}</span>
            </div>
            <div class="flat-row">
              <span class="flex">${availBadgeStatic('missing')}<span>Не скачаны</span></span>
              <span class="mono">${tracks.filter((t) => t.availability === 'missing').length}</span>
            </div>
            <div class="flat-row">
              <span class="flex">${availBadgeStatic('failed')}<span>Ошибки загрузки</span></span>
              <span class="mono" style="color:var(--danger)">${tracks.filter((t) => t.availability === 'failed').length}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>`
}

// --- Screen 3: Collection (Albums, Artists, Playlists, Tracks) ---
function filteredTracks() {
  let list = tracks.slice()
  if (state.trackFilter === 'device') list = list.filter((t) => t.availability === 'device')
  else if (state.trackFilter === 'server') list = list.filter((t) => t.availability === 'server')
  else if (state.trackFilter === 'missing') list = list.filter((t) => t.availability === 'missing')
  else if (state.trackFilter === 'failed') list = list.filter((t) => t.availability === 'failed')
  else if (state.trackFilter === 'liked') list = list.filter((t) => state.liked.has(t.id))
  const q = state.libQuery.trim().toLowerCase()
  if (q) list = list.filter((t) => `${t.title} ${t.artist} ${t.album}`.toLowerCase().includes(q))
  return list
}

function renderMosaic(ids) {
  const covers = [...new Set(ids.map((id) => byId(id).cover).filter((c) => c !== null))].slice(0, 4)
  if (covers.length === 0) return `<div class="tile-art no-cover">${brandMark()}</div>`
  if (covers.length < 4) return `<div class="tile-art" style="${coverPos(covers[0])}"></div>`
  return `<div class="tile-mosaic">${covers.map((c) => `<span style="${coverPos(c)}"></span>`).join('')}</div>`
}

function renderLibrary() {
  const albums = getAlbums()
  const artists = getArtists()
  const tabLabels = {
    albums: ['Альбомы', albums.length],
    artists: ['Исполнители', artists.length],
    playlists: ['Плейлисты', state.playlists.length],
    tracks: ['Треки', tracks.length],
  }

  const q = state.libQuery.trim().toLowerCase()
  let bodyHtml = ''

  if (state.libTab === 'albums') {
    const shown = q ? albums.filter((a) => `${a.title} ${a.artist}`.toLowerCase().includes(q)) : albums
    bodyHtml = `<div class="tile-grid">
      ${shown
        .map(
          (al) => `<div class="tile-card" role="button" tabindex="0" data-act="openAlbum:${e(al.id)}">
            <div class="tile-art-wrap">
              ${al.cover !== null ? `<div class="tile-art" style="${coverPos(al.cover)}"></div>` : `<div class="tile-art no-cover">${brandMark()}</div>`}
              <button class="tile-play" data-act="playAlbum:${e(al.id)}" aria-label="Слушать ${e(al.title)}">${icon('play')}</button>
            </div>
            <div class="tile-meta">
              <b>${e(al.title)}</b>
              <span class="tile-sub">${e(al.artist)}</span>
              <span class="tile-cap"><span>${al.year}</span><span>${al.ids.length} тр.</span></span>
            </div>
          </div>`,
        )
        .join('')}
    </div>`
  } else if (state.libTab === 'artists') {
    const shown = q ? artists.filter((a) => a.name.toLowerCase().includes(q)) : artists
    bodyHtml = `<div class="artist-grid">
      ${shown
        .map(
          (a) => `<div class="artist-card">
            ${coverEl({ cover: a.cover })}
            <div class="artist-meta">
              <b class="ellipsis">${e(a.name)}</b>
              <small>${a.albumCount} альб. · ${a.ids.length} тр.</small>
            </div>
            <button class="link-act" data-act="fromArtist:${e(a.name)}">Flow ${icon('arrow-right')}</button>
          </div>`,
        )
        .join('')}
    </div>`
  } else if (state.libTab === 'playlists') {
    const shown = q ? state.playlists.filter((p) => p.name.toLowerCase().includes(q)) : state.playlists
    bodyHtml = `<div class="tile-grid">
      ${shown
        .map((p) => {
          const total = p.ids.reduce((acc, id) => acc + byId(id).duration, 0)
          return `<div class="tile-card" role="button" tabindex="0" data-act="openPlaylist:${p.id}">
            <div class="tile-art-wrap">
              ${renderMosaic(p.ids)}
              ${p.pinned ? `<span class="tile-pin">${icon('bookmark')}PIN</span>` : ''}
              <button class="tile-play" data-act="playPlaylist:${p.id}" aria-label="Слушать ${e(p.name)}">${icon('play')}</button>
            </div>
            <div class="tile-meta">
              <b>${e(p.name)}</b>
              <span class="tile-sub">${e(p.desc || 'Пользовательский плейлист')}</span>
              <span class="tile-cap"><span>${p.ids.length} тр.</span><span>${fmtTotal(total)}</span></span>
            </div>
          </div>`
        })
        .join('')}
      <button class="tile-card" data-act="newPlaylist" style="border-style:dashed;justify-content:center;align-items:center;min-height:220px;color:var(--muted)">
        ${icon('plus')}
        <span style="font-size:12.5px;font-weight:600">Новый плейлист</span>
      </button>
    </div>`
  } else {
    const tFilters = {
      all: 'Все',
      device: 'Устройство',
      server: 'Сервер',
      missing: 'Не скачаны',
      failed: 'Ошибки',
      liked: 'Любимое',
    }
    const items = filteredTracks()
    bodyHtml = `<div class="filter-bar">
        <div class="chip-strip">
          ${Object.entries(tFilters)
            .map(
              ([k, label]) =>
                `<button class="chip-key ${state.trackFilter === k ? 'on' : ''}" data-act="trackFilter:${k}">${label}</button>`,
            )
            .join('')}
        </div>
        <div class="legend">
          <span>${availBadgeStatic('device')} устройство</span>
          <span>${availBadgeStatic('server')} сервер</span>
          <span>${availBadgeStatic('missing')} скачать</span>
          <span>${availBadgeStatic('failed')} ошибка</span>
        </div>
      </div>
      <div class="slab">
        ${items.length ? renderTrackTableHead() : ''}
        <div class="track-list" id="libResults">
          ${
            items.length
              ? items.map((t, i) => renderRow(t, i)).join('')
              : `<div class="empty-clean"><h3>Пусто</h3><p>Измени фильтр или добавь новые треки.</p><button class="btn" data-act="import">Добавить музыку</button></div>`
          }
        </div>
      </div>`
  }

  return `${renderTopbar(
    'Коллекция',
    tabLabels[state.libTab][0],
    `<button class="btn primary" data-act="import">${icon('plus')}<span>Добавить</span></button>`,
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Библиотека</span>
        <h1>Коллекция</h1>
      </div>
      <label class="prompt-search">
        <span class="p">›</span>
        <input id="libQuery" type="search" value="${e(state.libQuery)}" placeholder="фильтр коллекции">
      </label>
    </div>

    <div class="seg-tabs" role="tablist">
      ${Object.entries(tabLabels)
        .map(
          ([k, [label, cnt]]) =>
            `<button class="${state.libTab === k ? 'on' : ''}" data-act="libTab:${k}">${label} <sup>${cnt}</sup></button>`,
        )
        .join('')}
    </div>

    ${bodyHtml}
  </div>`
}

// --- Screen 4: Dedicated Playlist / Album Page ---
function renderDetail() {
  const isPlaylist = state.detailKind === 'playlist'
  let title = ''
  let kicker = ''
  let desc = ''
  let ids = []
  let coverHtml = ''
  let pinned = false
  let yearStr = ''

  if (isPlaylist) {
    const pl = state.playlists.find((p) => p.id === Number(state.detailId)) || state.playlists[0]
    title = pl.name
    kicker = pl.pinned ? 'Плейлист · закреплён' : 'Плейлист'
    desc = pl.desc || 'Подборка треков в твоей коллекции.'
    ids = pl.ids
    pinned = pl.pinned
    coverHtml = renderMosaic(pl.ids)
  } else {
    const al = getAlbums().find((a) => a.id === state.detailId) || getAlbums()[0]
    title = al.title
    kicker = `Альбом · ${al.year}`
    desc = al.artist
    ids = al.ids
    yearStr = String(al.year)
    coverHtml =
      al.cover !== null
        ? `<div class="tile-art" style="${coverPos(al.cover)}"></div>`
        : `<div class="tile-art no-cover">${brandMark()}</div>`
  }

  const totalSec = ids.reduce((s, id) => s + byId(id).duration, 0)
  const playAct = isPlaylist ? `playPlaylist:${state.detailId}` : `playAlbum:${e(state.detailId)}`

  return `${renderTopbar(
    'Коллекция',
    title,
    isPlaylist
      ? `<button class="btn ghost" data-act="deletePlaylist:${state.detailId}">${icon('trash-2')}<span>Удалить</span></button>`
      : '',
    'go:library',
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="detail-hero">
      <div class="detail-info">
        <span class="kicker dot">${e(kicker)}</span>
        <h1>${e(title)}</h1>
        <p class="detail-desc">${e(desc)}</p>
        <div class="detail-stats">
          <span>${ids.length} треков</span>
          <span class="sep">·</span>
          <span>${fmtTotal(totalSec)}</span>
          ${yearStr ? `<span class="sep">·</span><span>${yearStr}</span>` : ''}
        </div>
        <div class="detail-actions">
          <button class="btn primary lg" data-act="${playAct}">${icon('play')}<span>Слушать</span></button>
          ${
            isPlaylist
              ? `<button class="btn lg ${pinned ? 'is-pinned' : ''}" data-act="togglePin:${state.detailId}">${icon('bookmark')}<span>${pinned ? 'Закреплён' : 'Закрепить'}</span></button>`
              : `<button class="btn lg" data-act="fromArtist:${e(desc)}">${icon('compass')}<span>Flow по артисту</span></button>`
          }
          <button class="btn lg ghost" data-act="addContextToQueue:${isPlaylist ? 'playlist' : 'album'}">${icon('list-plus')}<span>В очередь</span></button>
        </div>
      </div>
      <div class="detail-cover-wrap">${coverHtml}</div>
    </div>

    <div class="filter-bar">
      <span class="kicker">Состав релиза</span>
      <div class="legend">
        <span>${availBadgeStatic('device')} устройство</span>
        <span>${availBadgeStatic('server')} сервер</span>
        <span>${availBadgeStatic('missing')} скачать</span>
        <span>${availBadgeStatic('failed')} ошибка</span>
      </div>
    </div>

    <div class="slab">
      ${ids.length ? renderTrackTableHead() : ''}
      <div class="track-list">
        ${
          ids.length
            ? ids.map((id, idx) => {
                const t = byId(id)
                const isCur = state.timeline[state.currentIndex] === t.id && state.contextName === title
                return renderRow(t, idx, { isCurrent: isCur })
              }).join('')
            : `<div class="empty-clean"><h3>Плейлист пуст</h3><p>Добавь треки через меню «⋯».</p></div>`
        }
      </div>
    </div>
  </div>`
}

// --- Screen 5: Dedicated Search Page ---
function renderSearch() {
  const q = state.searchQuery.trim().toLowerCase()
  const matchedTracks = q
    ? tracks.filter((t) => `${t.title} ${t.artist} ${t.album} ${t.genre}`.toLowerCase().includes(q))
    : []
  const matchedArtists = q ? [...new Set(matchedTracks.map((t) => t.artist))] : []
  const matchedAlbums = q ? getAlbums().filter((a) => `${a.title} ${a.artist}`.toLowerCase().includes(q)) : []

  const localHtml = q
    ? `${
        matchedArtists.length
          ? `<div class="slab"><div class="slab-head"><strong>Исполнители</strong><span class="kicker">${matchedArtists.length}</span></div>
            <div class="flat-list">${matchedArtists
              .map(
                (a) =>
                  `<div class="flat-row"><span>${e(a)}</span><button class="link-act" data-act="fromArtist:${e(a)}">Flow ${icon('arrow-right')}</button></div>`,
              )
              .join('')}</div></div>`
          : ''
      }
      ${
        matchedAlbums.length
          ? `<div class="slab"><div class="slab-head"><strong>Альбомы</strong><span class="kicker">${matchedAlbums.length}</span></div>
            <div class="flat-list">${matchedAlbums
              .map(
                (al) =>
                  `<div class="flat-row"><span class="flex">${coverEl({ cover: al.cover })}<span><b>${e(al.title)}</b><small>${e(al.artist)} · ${al.year}</small></span></span><button class="btn" data-act="openAlbum:${e(al.id)}">Открыть</button></div>`,
              )
              .join('')}</div></div>`
          : ''
      }
      <div class="slab">
        <div class="slab-head"><strong>Треки</strong><span class="kicker">${matchedTracks.length}</span></div>
        ${
          matchedTracks.length
            ? `${renderTrackTableHead()}<div class="track-list">${matchedTracks.map((t, i) => renderRow(t, i)).join('')}</div>`
            : `<div class="empty-clean"><h3>В коллекции ничего нет</h3><p>Попробуй поискать во внешних источниках.</p><button class="btn" data-act="searchScope:external">Искать во внешних источниках</button></div>`
        }
      </div>`
    : `<div class="slab">
        <div class="slab-head">
          <strong>История поиска</strong>
          ${state.searchHistory.length ? `<button class="btn ghost" data-act="clearSearchHist" style="height:26px;font-size:11.5px">Очистить</button>` : '<span class="kicker">0</span>'}
        </div>
        ${
          state.searchHistory.length
            ? `<div class="hist-list">${state.searchHistory
                .map(
                  (term, idx) =>
                    `<div class="hist-item"><button class="hist-pick" data-act="applySearch:${e(term)}">${icon('history')}<span>${e(term)}</span></button><button class="icon-btn" data-act="delSearchHist:${idx}" aria-label="Удалить">${icon('x')}</button></div>`,
                )
                .join('')}</div>`
            : `<div class="empty-clean" style="padding:24px"><p>Недавних запросов пока нет.</p></div>`
        }
      </div>
      <div class="slab">
        <div class="slab-head"><strong>Недавно открывали</strong><span class="kicker">4</span></div>
        <div class="track-list">${[tracks[0], tracks[4], tracks[6], tracks[9]].map((t, i) => renderRow(t, i, { showNum: false })).join('')}</div>
      </div>`

  const externalHtml = `<div class="slab">
    <div class="slab-head"><strong>Внешние источники</strong><button class="btn ghost" data-act="sourceStatus" style="height:26px;font-size:11.5px">Очередь поиска</button></div>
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
        <span class="prompt-glyph">›</span>
        <input id="pageSearch" type="search" value="${e(state.searchQuery)}" placeholder="Трек, исполнитель или альбом…" aria-label="Поиск">
        ${state.searchQuery ? `<button class="icon-btn" data-act="clearSearchInput" aria-label="Очистить">${icon('x')}</button>` : ''}
      </div>
      <div class="seg-tabs" role="tablist">
        <button class="${state.searchScope === 'local' ? 'on' : ''}" data-act="searchScope:local">В коллекции <sup>${q ? matchedTracks.length : tracks.length}</sup></button>
        <button class="${state.searchScope === 'external' ? 'on' : ''}" data-act="searchScope:external">Внешние источники</button>
      </div>
    </div>
    ${state.searchScope === 'local' ? localHtml : externalHtml}
  </div>`
}

// --- Screen 6: Listening History ---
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
    `<button class="btn ghost" data-act="go:listen">${icon('audio-lines')}<span>К плееру</span></button>`,
  )}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Журнал</span>
        <h1>История</h1>
      </div>
    </div>

    <div class="seg-tabs" role="tablist">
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
                  .map((r, i) => renderRow(byId(r.id), i, { showNum: false, showAlbum: false, when: r.time, status: r.status }))
                  .join('')}</div>
              </div>`
            })
            .join('')
        : `<div class="slab"><div class="empty-clean"><h3>Записей нет</h3><p>Здесь появится история прослушиваний.</p></div></div>`
    }
  </div>`
}

// --- Screen 7: Settings (with Analytics tab inside) ---
function renderSettingsAnalytics() {
  const genres = [
    ['Electronic', 18, 12],
    ['Ambient', 11, 9],
    ['IDM / Minimal', 9, 11],
    ['UK Garage', 7, 4],
    ['Synthwave', 5, 2],
  ]

  return `<div class="stack" style="gap:20px">
    <div class="metrics-row">
      <div><span class="kicker">На устройстве</span><strong>${tracks.filter((t) => t.availability === 'device').length}</strong></div>
      <div><span class="kicker">На сервере</span><strong>${tracks.filter((t) => t.availability === 'server').length}</strong></div>
      <div><span class="kicker">Не скачаны</span><strong>${tracks.filter((t) => t.availability === 'missing').length}</strong></div>
      <div><span class="kicker">Ошибка</span><strong style="color:var(--danger)">${tracks.filter((t) => t.availability === 'failed').length}</strong></div>
    </div>

    <div class="grid-2" style="gap:18px">
      <div class="slab">
        <div class="slab-head"><strong>Веса сигналов</strong><span class="kicker">${state.cfg.auto ? 'авто' : 'ручные'}</span></div>
        ${Object.entries(modelsMeta)
          .map(
            ([, [name, w, count, err]]) => `<div class="signal-row">
              <span>${name}</span>
              <div class="signal-meter"><i style="width:${Math.min(100, w * 230)}%"></i></div>
              <span class="mono muted" style="text-align:right">${count} · ${err.toFixed(2)} <b style="color:var(--ink)">${w.toFixed(2)}</b></span>
            </div>`,
          )
          .join('')}
      </div>

      <div class="slab">
        <div class="slab-head"><strong>Жанры · 7 дней</strong><span class="kicker">текущая / прошлая</span></div>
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
            <div class="slab-head"><strong>Разрешённые источники</strong><button class="btn ghost" data-act="sourceStatus" style="height:26px;font-size:11.5px">Очередь поиска</button></div>
            <div class="flat-list">
              ${permRow('listenbrainz', 'ListenBrainz', 'Похожие треки по метаданным')}
              ${permRow('subsonic', 'OpenSubsonic', 'Файлы и обложки с подключённого сервера')}
              ${permRow('openverse', 'Openverse', 'Открытые аудиофайлы CC0')}
              ${permRow('jamendo', 'Jamendo', 'Потоки независимых артистов')}
              ${permRow('youtube', 'YouTube Music', 'Видео открывается отдельно от очереди')}
              ${permRow('automatic', 'Автопоиск при импорте', 'Искать недостающие файлы автоматически')}
            </div>
          </div>`
        : `<div class="stack" style="gap:20px">
            <div class="slab">
              <div class="slab-head"><strong>Flow</strong><span class="kicker dot">активен</span></div>
              <div class="flat-list">
                <div class="flat-row"><div><div>Параметры подбора</div><small>Новизна, похожесть, фильтр ИИ и веса</small></div><button class="btn" data-act="tuneModal">Настроить</button></div>
                <label class="flat-row" style="cursor:pointer"><div><div>Автозагрузка нескачанных треков</div><small>Скачивать на сервер при выборе в очереди</small></div><input type="checkbox" class="switch" data-setting="onDemand" ${state.onDemand ? 'checked' : ''}></label>
                <label class="flat-row"><div><div>Предзагрузка следующих треков</div><small>Кешировать заранее по позициям впереди</small></div><select class="compact-select" id="prefetchSel">${[0, 1, 2, 3, 5].map((n) => `<option value="${n}" ${state.prefetch === n ? 'selected' : ''}>${n || 'Выкл.'}</option>`).join('')}</select></label>
              </div>
            </div>

            <div class="slab">
              <div class="slab-head"><strong>Правила артистов</strong><button class="btn ghost" data-act="ruleModal" style="height:26px;font-size:11.5px">Добавить</button></div>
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
                <div class="flat-row"><div><div>Хранилище</div><small>Устройство ${tracks.filter((t) => t.availability === 'device').length} · сервер ${tracks.filter((t) => t.availability === 'server').length}</small></div><button class="btn" data-act="import">Импорт</button></div>
                <div class="flat-row"><div><div>Сессия</div><small>Экран входа</small></div><button class="btn danger" data-act="loginModal">Выйти</button></div>
              </div>
            </div>
          </div>`

  const tabLabels = { general: 'Основные', sources: 'Источники', analytics: 'Аналитика' }
  return `${renderTopbar('Настройки', tabLabels[state.settingsTab])}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Система</span>
        <h1>Настройки</h1>
      </div>
    </div>
    <div class="seg-tabs" role="tablist">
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

// --- Floating Mini-Player ---
function renderMiniPlayer() {
  if (state.page === 'listen') return ''
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.downloadingIds.has(t.id)
  return `<div class="mini-player" style="--p:${(state.seconds / t.duration) * 100}%">
    <div class="mini-progress"><i></i></div>
    ${coverEl(t, { loading: isPrep })}
    <button class="mini-track-btn" data-act="go:listen" aria-label="Открыть плеер">
      <b class="ellipsis">${e(t.title)}</b>
      <small class="ellipsis">${isPrep ? 'Загружаю трек…' : `${e(t.artist)} · ${e(state.contextName)}`}</small>
    </button>
    <div class="hide-mobile">${availControl(t)}</div>
    <button class="icon-btn hide-mobile ${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="Нравится">${icon('heart')}</button>
    <button class="mini-play" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">${icon(isPrep ? 'loader' : state.playing ? 'pause' : 'play', isPrep ? 'spin' : '')}</button>
    <button class="icon-btn" data-act="next" aria-label="Следующий">${icon('skip-forward')}</button>
  </div>`
}

// --- Waveform ---
function drawWaveform() {
  const ruler = $('.ruler')
  const bar = $('.bar')
  if (!ruler || !bar) return
  const width = bar.clientWidth || 320
  const count = Math.max(38, Math.floor(width / 5))
  let seed = currentTrack().id * 97 + 71
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  let html = ''
  for (let i = 0; i < count; i++) {
    const x = i / count
    const env = (0.3 + 0.7 * Math.sin(x * 16 + 1) ** 2) * (0.52 + 0.48 * Math.cos(39 * x + 2) ** 2)
    const h = 16 + env * (26 + 56 * rand())
    html += `<i style="height:${h.toFixed(1)}%"></i>`
  }
  ruler.innerHTML = html
  paintWaveformProgress()
}

function paintWaveformProgress() {
  const t = currentTrack()
  const frac = t.duration ? state.seconds / t.duration : 0
  const bars = document.querySelectorAll('.ruler i')
  if (!bars.length) return
  const cur = Math.floor(frac * bars.length)
  bars.forEach((b, idx) => {
    b.classList.toggle('played', idx < cur)
    b.classList.toggle('near-cursor', idx === cur)
  })
}

function updateProgress() {
  const t = currentTrack()
  const p = (state.seconds / t.duration) * 100 + '%'
  const seek = $('.seek')
  if (seek) seek.style.setProperty('--p', p)
  const pos = $('.seek .pos')
  if (pos && !state.downloadingIds.has(t.id)) pos.textContent = fmtTime(state.seconds)
  const input = $('.bar input')
  if (input) input.value = state.seconds
  const mini = $('.mini-player')
  if (mini) mini.style.setProperty('--p', p)
  paintWaveformProgress()
}

// --- Render Root ---
function draw() {
  let content = ''
  switch (state.page) {
    case 'flow':
      content = renderFlow()
      break
    case 'library':
      content = renderLibrary()
      break
    case 'playlist':
      content = renderDetail()
      break
    case 'search':
      content = renderSearch()
      break
    case 'history':
      content = renderHistory()
      break
    case 'settings':
      content = renderSettings()
      break
    default:
      content = renderListen()
  }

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
    if (document.activeElement?.id !== 'libQuery' && state.libQuery) {
      libInput.focus()
      libInput.setSelectionRange(libInput.value.length, libInput.value.length)
    }
    libInput.oninput = (ev) => {
      state.libQuery = ev.target.value
      const caret = ev.target.selectionStart
      draw()
      const next = $('#libQuery')
      if (next) {
        next.focus()
        if (caret !== null) next.setSelectionRange(caret, caret)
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

  const flowSpacing = $('#flowSpacing')
  if (flowSpacing) {
    flowSpacing.onchange = () => {
      state.cfg.spacing = Math.max(0, Math.min(20, Number(flowSpacing.value) || 0))
    }
  }
}

// --- Playback ---
function activateTrack(t, timelineIdx = null, contextName = null) {
  if (contextName) state.contextName = contextName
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

  if (state.onDemand && (t.availability === 'missing' || t.availability === 'failed')) {
    state.playing = false
    triggerDownload(t.id, () => {
      state.playing = true
    })
    return
  }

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
    `<button class="btn ghost" data-act="openFlowDeck">Открыть консоль Flow</button>`,
  )
}

function openTuneModal() {
  const fader = (k, label) => {
    const v = state.cfg[k]
    return `<label class="fader">
      <div class="fader-top"><span>${label}</span><span class="fader-val" id="lbl-${k}">${Number(v).toFixed(2)}</span></div>
      <input type="range" class="studio-range" min="0" max="1" step="0.01" value="${v}" style="--pct:${v * 100}%" data-cfg="${k}">
    </label>`
  }
  modal(
    'Параметры Flow',
    `<div class="spread"><span class="kicker dot">${modes[state.mode][0]}</span><button class="btn ghost" data-act="resetFlow" style="height:26px;font-size:11.5px">Сбросить</button></div>
    ${['novelty', 'similarity', 'explore', 'recent'].map((k) => fader(k, scaleLabels[k])).join('')}
    <details><summary>Звучание и фильтр ИИ</summary><div class="stack">
      ${fader('energy', scaleLabels.energy)}
      ${fader('valence', scaleLabels.valence)}
      ${fader('ai', scaleLabels.ai)}
      <label class="field-row"><span>Автоматические веса</span><input type="checkbox" class="switch" data-cfg-bool="auto" ${state.cfg.auto ? 'checked' : ''}></label>
    </div></details>`,
    `<button class="btn ghost" data-act="close">Отмена</button><button class="btn primary" data-act="applyTune">Применить</button>`,
  )
}

function openTrackMenu(t) {
  const liked = state.liked.has(t.id)
  const availActionHtml =
    t.availability === 'missing'
      ? `<button class="menu-item" data-act="fetch:${t.id}">${availBadgeStatic('missing')}<span>Скачать на сервер</span></button>`
      : t.availability === 'failed'
        ? `<button class="menu-item" data-act="fetch:${t.id}">${availBadgeStatic('failed')}<span>Повторить загрузку</span></button>`
        : t.availability === 'server'
          ? `<button class="menu-item" data-act="downloadDevice:${t.id}">${availBadgeStatic('device')}<span>Скачать на устройство</span></button>`
          : ''

  modal(
    t.title,
    `<div class="flex">${coverEl(t)}<div class="grow"><b>${e(t.artist)}</b><br><small class="muted">${e(t.album)} · ${AVAIL_LABELS[t.availability]}</small></div>${availControl(t)}</div>
    <div class="menu-list">
      <button class="menu-item" data-act="pick:${t.id}">${icon('play')}<span>Воспроизвести</span></button>
      ${availActionHtml}
      ${t.youtube && state.permissions.youtube ? `<button class="menu-item" data-act="video:${t.id}">${icon('globe')}<span>Смотреть видео</span></button>` : ''}
      <div class="menu-sep"></div>
      <button class="menu-item" data-act="openAlbum:${e(t.album)}">${icon('layers')}<span>Перейти к альбому</span></button>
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
    <p class="mono" style="font-size:11.5px">Обложка · ${t.cover !== null ? 'есть' : 'нет (фолбэк)'} · ИИ ${t.ai.toFixed(2)}</p>`,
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
    <details><summary>Признаки (JSONL)</summary><div class="stack">
      <input type="file" accept=".jsonl">
      <div><button class="btn" data-act="toast:Признаки импортированы">Импортировать признаки</button></div>
    </div></details>`,
  )
}

function openSourceStatusModal() {
  modal(
    'Очередь поиска',
    `<p class="mono">в очереди ${state.sourceJobsLeft} · устройство ${tracks.filter((t) => t.availability === 'device').length} · сервер ${tracks.filter((t) => t.availability === 'server').length} · не скачано ${tracks.filter((t) => t.availability === 'missing').length} · ошибки ${tracks.filter((t) => t.availability === 'failed').length}</p>
    <div class="flat-list">
      <div class="flat-row"><span><b>Open Eye Signal</b> <span class="faint">· Jon Hopkins</span></span>${availControl(tracks[4])}</div>
      <div class="flat-row"><span><b>Two Thousand and Seventeen</b> <span class="faint">· Four Tet</span></span>${availControl(tracks[6])}</div>
      <div class="flat-row"><span><b>Nightcall (Tape Demo)</b> <span class="faint">· Kavinsky</span></span>${availControl(tracks[9])}</div>
    </div>`,
    state.sourceJobsLeft ? `<button class="btn danger" data-act="cancelJobs">Остановить</button>` : '',
  )
}

function openVideoModal(t) {
  state.playing = false
  draw()
  modal(
    t.title,
    `<div style="aspect-ratio:16/9;border-radius:4px;background:#090908;border:1px solid var(--line);display:grid;place-items:center;color:var(--muted);font-family:var(--mono);font-size:12px">ВНЕШНЕЕ ВИДЕО</div>
    <p>Видео открывается отдельно от основной очереди Flow.</p>`,
  )
}

function openLoginModal() {
  modal(
    'Вход',
    `<div class="stack" style="align-items:center;padding:8px 0">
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

// --- Actions ---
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
      window.scrollTo(0, 0)
      return draw()
    case 'railMode':
      state.railMode = arg
      return draw()
    case 'likes':
      state.page = 'library'
      state.libTab = 'tracks'
      state.trackFilter = 'liked'
      window.scrollTo(0, 0)
      return draw()
    case 'libTab':
      state.libTab = arg
      return draw()
    case 'trackFilter':
      state.trackFilter = arg
      return draw()
    case 'openPlaylist':
      state.detailKind = 'playlist'
      state.detailId = Number(arg)
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'openAlbum':
      if (sheet.open) sheet.close()
      state.detailKind = 'album'
      state.detailId = arg
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'playPlaylist': {
      const pl = state.playlists.find((p) => p.id === Number(arg))
      if (!pl || !pl.ids.length) return toast('Плейлист пуст')
      pl.lastPlayed = 0
      state.playlists.forEach((x) => {
        if (x.id !== pl.id) x.lastPlayed++
      })
      state.timeline = [...pl.ids]
      state.currentIndex = 0
      state.contextName = pl.name
      state.seconds = 0
      state.page = 'listen'
      state.playing = true
      toast(`Играет плейлист «${pl.name}»`)
      window.scrollTo(0, 0)
      return draw()
    }
    case 'playAlbum': {
      const al = getAlbums().find((a) => a.id === arg)
      if (!al || !al.ids.length) return
      state.timeline = [...al.ids]
      state.currentIndex = 0
      state.contextName = al.title
      state.seconds = 0
      state.page = 'listen'
      state.playing = true
      toast(`Играет альбом «${al.title}»`)
      window.scrollTo(0, 0)
      return draw()
    }
    case 'addContextToQueue': {
      const ids =
        arg === 'playlist'
          ? state.playlists.find((p) => p.id === Number(state.detailId))?.ids || []
          : getAlbums().find((a) => a.id === state.detailId)?.ids || []
      state.timeline.push(...ids)
      return toast(`Добавлено в очередь: ${ids.length}`)
    }
    case 'togglePin': {
      const pl = state.playlists.find((p) => p.id === Number(arg))
      if (!pl) return
      pl.pinned = !pl.pinned
      toast(pl.pinned ? `«${pl.name}» закреплён` : `«${pl.name}» откреплён`)
      return draw()
    }
    case 'deletePlaylist':
      state.playlists = state.playlists.filter((p) => p.id !== Number(arg))
      state.page = 'library'
      state.libTab = 'playlists'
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
      const pl = { id: Date.now(), name, desc: '', ids: [currentTrack().id], pinned: true, lastPlayed: 0 }
      state.playlists.unshift(pl)
      sheet.close()
      toast(`Создан «${name}»`)
      return draw()
    }
    case 'fetch': {
      if (sheet.open) sheet.close()
      return triggerDownload(Number(arg))
    }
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
      if (sheet.open) sheet.close()
      return activateTrack(byId(Number(arg)))
    case 'toggle':
      if (state.downloadingIds.has(currentTrack().id)) return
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
      if (!state.timeline.length) return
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
    case 'pickFlowMode':
      state.mode = arg
      return draw()
    case 'pickFlowSource':
      state.source = arg
      if (arg === 'list' && state.playlists[0]) state.seed = String(state.playlists[0].id)
      if (arg === 'artist') state.seed = getArtists()[0].name
      if (arg === 'track') state.seed = String(currentTrack().id)
      return draw()
    case 'pickFlowSeed':
      state.seed = arg
      return draw()
    case 'resetFlow':
      Object.assign(state.cfg, {
        novelty: 0.42,
        similarity: 0.71,
        explore: 0.28,
        recent: 0.35,
        energy: 0.62,
        valence: 0.48,
        ai: 0.7,
        spacing: 3,
      })
      toast('Параметры сброшены')
      return draw()
    case 'launchFlow': {
      const modeName = modes[state.mode][0]
      state.contextName = state.source === 'all' ? modeName : `${modeName} · ${sourceLabel()}`
      state.timeline = [7, 8, 2, 0, 1, 3, 4, 5, 6, 9, 10]
      if (state.mode === 'new') state.timeline = [4, 6, 9, 10, 5, 1, 2]
      if (state.mode === 'forgotten') state.timeline = [8, 2, 7, 11, 3, 0]
      if (state.mode === 'venture') state.timeline = [9, 6, 4, 10, 8, 5, 1]
      state.currentIndex = 0
      state.seconds = 0
      state.playing = true
      state.page = 'listen'
      toast(`Запущен ${state.contextName}`)
      window.scrollTo(0, 0)
      return draw()
    }
    case 'openFlowDeck':
      sheet.close()
      state.page = 'flow'
      window.scrollTo(0, 0)
      return draw()
    case 'modeModal':
      return openModeModal()
    case 'setMode':
      state.mode = arg
      state.contextName = modes[arg][0]
      sheet.close()
      toast(`Режим: ${modes[arg][0]}`)
      return draw()
    case 'fromTrack':
      state.source = 'track'
      state.seed = arg
      state.contextName = `По треку · ${byId(arg).title}`
      sheet.close()
      state.page = 'listen'
      toast(state.contextName)
      return draw()
    case 'fromArtist':
      state.source = 'artist'
      state.seed = arg
      state.contextName = `Flow · ${arg}`
      if (sheet.open) sheet.close()
      state.page = 'listen'
      toast(state.contextName)
      return draw()
    case 'tuneModal':
      return openTuneModal()
    case 'applyTune':
      sheet.close()
      toast('Параметры Flow сохранены')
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
              `<button class="choice" data-act="putIn:${p.id}:${arg}"><span class="choice-left">${icon('list-music')}<span>${e(p.name)}</span></span><span class="mono faint">${p.ids.length}</span></button>`,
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
  if (el) {
    ev.stopPropagation()
    handleAction(el.dataset.act)
  }
})

document.addEventListener('input', (ev) => {
  if (ev.target.type === 'range' && ev.target.closest('.seek')) {
    state.seconds = Number(ev.target.value)
    updateProgress()
  }
  if (ev.target.dataset?.cfg) {
    const k = ev.target.dataset.cfg
    const val = Number(ev.target.value)
    state.cfg[k] = val
    ev.target.style.setProperty('--pct', val * 100 + '%')
    const lbl1 = $('#lbl-' + k)
    if (lbl1) lbl1.textContent = val.toFixed(2)
    const lbl2 = $('#flow-lbl-' + k)
    if (lbl2) lbl2.textContent = val.toFixed(2)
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
  if (cfgBool) {
    state.cfg[cfgBool] = ev.target.checked
    draw()
  }
})

window.addEventListener('keydown', (ev) => {
  if (ev.target.tagName === 'INPUT' || ev.target.tagName === 'TEXTAREA') return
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
  if (state.playing && !state.downloadingIds.has(currentTrack().id) && !sheet.open && !document.hidden) {
    const t = currentTrack()
    if (++state.seconds >= t.duration) handleAction('next')
    else updateProgress()
  }
}, 1000)
