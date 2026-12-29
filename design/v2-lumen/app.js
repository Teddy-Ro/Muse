const $ = (s) => document.querySelector(s)
const sheet = $('#sheet')
const toastEl = $('#toast')

const extraIcons = {
  pin: '  <path d="M12 17v5" />\n  <path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 1 1 0 0 0 1-1V4a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v1a1 1 0 0 0 1 1 1 1 0 0 1 1 1z" />',
  shuffle:
    '  <path d="m18 14 4 4-4 4" />\n  <path d="m18 2 4 4-4 4" />\n  <path d="M2 18h1.973a4 4 0 0 0 3.3-1.7l5.454-8.6a4 4 0 0 1 3.3-1.7H22" />\n  <path d="M2 6h1.972a4 4 0 0 1 3.6 2.2" />\n  <path d="M22 18h-6.041a4 4 0 0 1-3.3-1.8l-.359-.45" />',
  'arrow-left': '  <path d="m12 19-7-7 7-7" />\n  <path d="M19 12H5" />',
  disc: '  <circle cx="12" cy="12" r="10" />\n  <circle cx="12" cy="12" r="3" />',
}

const e = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  )
const fmtTime = (s) =>
  !Number.isFinite(s) ? '0:00' : Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0')
const fmtTotalMin = (sec) => Math.max(1, Math.round(sec / 60)) + ' мин'
const pad2 = (n) => String(n).padStart(2, '0')
const icon = (name, cls = '') =>
  `<svg class="i ${name} ${cls}" aria-hidden="true" viewBox="0 0 24 24">${icons[name] || extraIcons[name] || ''}</svg>`
const coverStyle = (idx) => `--cx:${(idx % 3) * 50}%;--cy:${Math.floor(idx / 3) * 50}%`

function pluralTracks(n) {
  const m10 = n % 10
  const m100 = n % 100
  if (m10 === 1 && m100 !== 11) return `${n} трек`
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return `${n} трека`
  return `${n} треков`
}

function brandMark() {
  return `<span class="brand-mark" aria-label="F"><svg class="mark-svg" viewBox="0 0 64 56" fill="none" aria-hidden="true">
    <path d="M23.5 23.8C17.2 26.8 11.4 23.8 12.2 17.4C13.1 10.2 21.8 6.4 33.4 8.2C42.2 9.6 49.8 13.4 55.6 10.6C57.6 9.6 58.6 7.8 57.8 6.2" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/>
    <path d="M39.8 11.8C34.2 14.5 31.1 20.6 28.4 28.4C25.9 35.8 23.6 43.2 17.8 46.8C12.2 50.2 5.4 47.9 5.6 42.1C5.8 37.3 10.8 34.4 15.6 35.8C18.6 36.7 19.6 39.6 17.6 41.8" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/>
    <path d="M37.4 13.4C33.8 17.6 31.3 23.4 29.1 29.8C27.2 35.4 25.1 40.9 21.6 44.5" stroke="currentColor" stroke-width="4.2" stroke-linecap="round"/>
    <path d="M18.8 30.8C22.4 26.2 28.4 25.4 34.4 27.1C38.8 28.3 43.2 27.6 45.4 23.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
  </svg></span>`
}

// 4 Exact Track Availability States (15px crisp SVG):
// - device: white outline circle WITH checkmark (stroke="#f4f3ef")
// - server: white outline circle WITHOUT checkmark (exact same size, stroke width, and #f4f3ef color)
// - missing: clickable download arrow-down icon -> simulates 1.2s spinner -> switches to server
// - failed: clickable muted faded red × cross (#b55b5b) -> retries 1.2s download -> switches to server
function availIcon(t, opts = {}) {
  const { interactive = true } = opts
  const isDownloading = t.id >= 0 && (state.downloadingIds.has(t.id) || state.preparingId === t.id)

  if (isDownloading) {
    return `<span class="avail is-loading" title="Загружается на сервер…" aria-label="Загружается"><svg width="15" height="15" viewBox="0 0 16 16" fill="none" class="spin" aria-hidden="true"><circle cx="8" cy="8" r="6" stroke="rgba(244,243,239,0.22)" stroke-width="1.45"/><path d="M8 2A6 6 0 0 1 14 8" stroke="#e89b5a" stroke-width="1.55" stroke-linecap="round"/></svg></span>`
  }
  if (t.availability === 'device') {
    return `<span class="avail is-device" title="Скачан на устройстве" aria-label="Скачан на устройстве"><svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="6" stroke="#f4f3ef" stroke-width="1.45"/><path d="M5.35 8.15L7.1 9.9L10.75 6.25" stroke="#f4f3ef" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`
  }
  if (t.availability === 'server') {
    return `<span class="avail is-server" title="Есть на сервере" aria-label="Есть на сервере"><svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="6" stroke="#f4f3ef" stroke-width="1.45"/></svg></span>`
  }
  if (t.availability === 'failed') {
    const svg = `<svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4.6 4.6L11.4 11.4M11.4 4.6L4.6 11.4" stroke="#b55b5b" stroke-width="1.55" stroke-linecap="round"/></svg>`
    if (!interactive) return `<span class="avail is-failed" title="Ошибка скачивания">${svg}</span>`
    return `<button type="button" class="avail avail-action is-failed" data-act="dlTrack:${t.id}" title="Не удалось скачать · повторить" aria-label="Повторить скачивание">${svg}</button>`
  }
  // missing
  const svg = `<svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M8 2.6V10.4M8 10.4L5.25 7.65M8 10.4L10.75 7.65" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/><path d="M3.5 13H12.5" stroke="currentColor" stroke-width="1.45" stroke-linecap="round"/></svg>`
  if (!interactive) return `<span class="avail is-missing" title="Нет на сервере">${svg}</span>`
  return `<button type="button" class="avail avail-action is-missing" data-act="dlTrack:${t.id}" title="Нет ни на сервере, ни на устройстве · скачать" aria-label="Скачать на сервер">${svg}</button>`
}

function availText(av) {
  if (av === 'device') return 'Скачан на устройстве'
  if (av === 'server') return 'Есть на сервере'
  if (av === 'failed') return 'Ошибка загрузки (повторить)'
  return 'Не скачан'
}

// Demo catalog containing ALL 4 availability states + cover: null fallback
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
    valence: 0.41,
    ai: 0.02,
    why: {
      score: 0.88,
      affinity: 0.85,
      fresh: false,
      features: { taste: 0.9, sound: 0.87, session: 0.79 },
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
      score: 0.86,
      affinity: 0.84,
      fresh: false,
      features: { taste: 0.92, sound: 0.84, lists: 0.79 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14 },
    },
  },
  {
    id: 4,
    title: 'Coastal Brake',
    artist: 'Tycho',
    album: 'Dive',
    duration: 334,
    cover: 2,
    playable: true,
    availability: 'server',
    year: 2011,
    genre: 'Ambient',
    language: 'Инструментал',
    energy: 0.51,
    valence: 0.66,
    ai: 0.01,
    why: {
      score: 0.84,
      affinity: 0.81,
      fresh: false,
      features: { taste: 0.87, sound: 0.85, lists: 0.75 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14 },
    },
  },
  {
    id: 5,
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
    id: 6,
    title: 'Collider',
    artist: 'Jon Hopkins',
    album: 'Immunity',
    duration: 561,
    cover: 3,
    playable: true,
    availability: 'failed',
    year: 2013,
    genre: 'Techno',
    language: 'Инструментал',
    energy: 0.81,
    valence: 0.32,
    ai: 0.03,
    why: {
      score: 0.82,
      affinity: 0.78,
      fresh: true,
      features: { taste: 0.8, sound: 0.88, related: 0.77 },
      weights: { taste: 0.36, sound: 0.28, related: 0.16 },
    },
  },
  {
    id: 7,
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
    id: 8,
    title: 'Burnt',
    artist: 'Kiasmos',
    album: 'Kiasmos',
    duration: 322,
    cover: 4,
    playable: true,
    availability: 'device',
    year: 2014,
    genre: 'Minimal',
    language: 'Инструментал',
    energy: 0.59,
    valence: 0.39,
    ai: 0.02,
    why: {
      score: 0.81,
      affinity: 0.79,
      fresh: false,
      features: { taste: 0.83, sound: 0.86, session: 0.71 },
      weights: { taste: 0.36, sound: 0.28, session: 0.12 },
    },
  },
  {
    id: 9,
    title: 'Two Thousand and Seventeen',
    artist: 'Four Tet',
    album: 'New Energy',
    duration: 252,
    cover: 5,
    playable: true,
    availability: 'missing',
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
    id: 10,
    title: 'Rosewood',
    artist: 'Bonobo',
    album: 'Fragments',
    duration: 242,
    cover: 6,
    playable: true,
    availability: 'device',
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
    id: 11,
    title: 'Loud Places',
    artist: 'Jamie xx',
    album: 'In Colour',
    duration: 283,
    cover: 7,
    playable: true,
    availability: 'server',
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
    id: 12,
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
    id: 13,
    title: 'Nightcall (Tape Demo)',
    artist: 'Kavinsky',
    album: 'Unreleased Sessions',
    duration: 258,
    cover: null,
    playable: true,
    availability: 'server',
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
    id: 14,
    title: 'Recovery',
    artist: 'Rival Consoles',
    album: 'Persona',
    duration: 294,
    cover: 4,
    playable: true,
    availability: 'failed',
    year: 2018,
    genre: 'IDM',
    language: 'Инструментал',
    energy: 0.69,
    valence: 0.45,
    ai: 0.02,
    why: {
      score: 0.78,
      affinity: 0.75,
      fresh: true,
      features: { taste: 0.79, sound: 0.82, related: 0.72 },
      weights: { taste: 0.36, sound: 0.28, related: 0.16 },
    },
  },
  {
    id: 15,
    title: 'Emerald Rush',
    artist: 'Jon Hopkins',
    album: 'Singularity',
    duration: 336,
    cover: null,
    playable: false,
    availability: 'missing',
    youtube: 'dQw4w9WgXcQ',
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
  mix: {
    name: 'Flow',
    desc: 'Любимое и новое в твоём вкусе',
    icon: 'audio-lines',
    tone: 'sand',
    queue: [11, 10, 12, 0, 2, 5, 6, 7, 13, 3],
  },
  new: {
    name: 'Открытия',
    desc: 'Только незнакомая музыка и свежие грани',
    icon: 'compass',
    tone: 'terra',
    queue: [5, 9, 14, 13, 6, 1, 4, 8],
  },
  forgotten: {
    name: 'Забытое',
    desc: 'Из старых лайков, давно не звучало',
    icon: 'history',
    tone: 'smoke',
    queue: [12, 2, 3, 11, 7, 13, 0],
  },
  venture: {
    name: 'Эксперимент',
    desc: 'Смелее привычных артистов и жанров',
    icon: 'orbit',
    tone: 'slate',
    queue: [14, 6, 5, 13, 8, 9, 1, 12],
  },
}

const navItems = [
  ['listen', 'audio-lines', 'Слушать'],
  ['flow', 'compass', 'Flow'],
  ['library', 'library', 'Коллекция'],
  ['history', 'history', 'История'],
]

const sourcesMap = {
  all: 'Вся коллекция',
  recent: 'Недавнее',
  list: 'Плейлист',
  artist: 'Исполнитель',
  track: 'Трек',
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

const rawInitialPage = new URLSearchParams(location.search).get('page')
const mappedInitialPage = rawInitialPage === 'home' ? 'listen' : rawInitialPage
const validPages = new Set(['listen', 'flow', 'library', 'playlist', 'search', 'history', 'settings'])

const state = {
  page: validPages.has(mappedInitialPage) ? mappedInitialPage : 'listen',
  mode: 'mix',
  source: 'all',
  seed: '',
  contextName: 'В дороге',
  contextTarget: { kind: 'playlist', id: 1 },
  timeline: [11, 10, 12, 0, 2, 5, 6, 7, 13, 3],
  currentIndex: 3,
  seconds: 86,
  playing: true,
  preparingId: null,
  downloadingIds: new Set(),
  openMenuTrackId: null,
  liked: new Set([3, 10, 0, 12]),
  reported: new Set(),
  railListMode: 'pinned', // 'pinned' | 'recent'
  playlists: [
    {
      id: 1,
      name: 'В дороге',
      desc: 'Вечерняя электроника и мягкий ритм для трассы',
      tone: 'sand',
      pinned: true,
      recentOrder: 4,
      ids: [0, 3, 7, 9, 4, 1],
    },
    {
      id: 2,
      name: 'После полуночи',
      desc: 'Глубокий гараж, эмбиент и ночные текстуры',
      tone: 'smoke',
      pinned: true,
      recentOrder: 2,
      ids: [12, 11, 5, 6, 13],
    },
    {
      id: 3,
      name: 'Фокус и свет',
      desc: 'Минимализм и тёплый пульс без вокала',
      tone: 'terra',
      pinned: false,
      recentOrder: 3,
      ids: [2, 7, 8, 10, 14],
    },
    {
      id: 4,
      name: 'Аналоговый архив',
      desc: 'Редкие демо, синтезаторы и эксперименты',
      tone: 'slate',
      pinned: false,
      recentOrder: 1,
      ids: [13, 14, 6, 12, 15],
    },
  ],
  recentClock: 5,
  // Collection state
  libSection: 'albums', // 'albums' | 'artists' | 'playlists' | 'tracks'
  libTrackFilter: 'all', // 'all' | 'device' | 'server' | 'missing' | 'failed' | 'liked' | 'reports'
  libQuery: '',
  // Dedicated Playlist / Album / Artist detail screen target
  detailView: { kind: 'playlist', id: 1 }, // kind: 'playlist' | 'liked' | 'album' | 'artist'
  // Dedicated Search page state
  searchQuery: '',
  searchScope: 'local', // 'local' | 'external'
  searchHistory: ['Bonobo', 'Jon Hopkins', 'Immunity', 'Burial', 'Ambient'],
  // Listening History page state
  historyFilter: 'all', // 'all' | 'finish' | 'like' | 'skip'
  historyLog: [
    { id: 0, day: 'Сегодня', time: '19:18', status: 'finish' },
    { id: 12, day: 'Сегодня', time: '19:13', status: 'like' },
    { id: 10, day: 'Сегодня', time: '19:08', status: 'like' },
    { id: 11, day: 'Сегодня', time: '18:54', status: 'finish' },
    { id: 6, day: 'Сегодня', time: '18:46', status: 'skip' },
    { id: 3, day: 'Вчера', time: '23:41', status: 'like' },
    { id: 7, day: 'Вчера', time: '23:32', status: 'finish' },
    { id: 9, day: 'Вчера', time: '23:27', status: 'skip' },
    { id: 2, day: 'Вчера', time: '22:15', status: 'finish' },
    { id: 13, day: 'На этой неделе', time: '27 дек', status: 'finish' },
    { id: 14, day: 'На этой неделе', time: '26 дек', status: 'skip' },
  ],
  // Settings sub-tab (includes Analytics)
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
    'Synthetic Loop Pack': 'block',
    Bonobo: 'allow',
  },
  cfg: {
    novelty: 0.42,
    similarity: 0.71,
    explore: 0.28,
    recent: 0.35,
    popularity: null,
    energy: 0.66,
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

function getAlbums() {
  const map = new Map()
  for (const t of tracks) {
    const key = t.album
    if (!map.has(key)) {
      map.set(key, {
        name: t.album,
        artist: t.artist,
        year: t.year,
        cover: t.cover,
        ids: [],
        duration: 0,
      })
    }
    const al = map.get(key)
    if (al.cover === null && t.cover !== null) al.cover = t.cover
    al.ids.push(t.id)
    al.duration += t.duration
  }
  return [...map.values()]
}

function getArtists() {
  const map = new Map()
  for (const t of tracks) {
    if (!map.has(t.artist)) {
      map.set(t.artist, {
        name: t.artist,
        genre: t.genre,
        cover: t.cover ?? 0,
        ids: [],
        albums: new Set(),
      })
    }
    const ar = map.get(t.artist)
    if (t.cover !== null && ar.cover === null) ar.cover = t.cover
    ar.ids.push(t.id)
    ar.albums.add(t.album)
  }
  return [...map.values()].map((a) => ({ ...a, albumCount: a.albums.size }))
}

let toastTimer, prepareTimer, jobTimer
const downloadTimers = new Map()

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
  const coverIdx = typeof t === 'number' || t === null ? t : t.cover
  const playable = typeof t === 'object' && t !== null && 'playable' in t ? t.playable : true
  const cls = ['cover', coverIdx === null ? 'no-cover' : ''].filter(Boolean).join(' ')
  const style = coverIdx === null ? '' : coverStyle(coverIdx)
  const overlay = interactive
    ? `<span class="cover-overlay ${loading ? 'is-loading' : ''}">${icon(
        loading ? 'loader' : !playable ? 'music-2' : current && state.playing ? 'audio-lines' : 'play',
        loading ? 'spin' : '',
      )}</span>`
    : ''
  return `<span class="${cls}" style="${style}">${coverIdx === null ? icon('music-2') : ''}${overlay}</span>`
}

function sourceLabel() {
  if (state.source === 'list') return state.playlists.find((p) => p.id === Number(state.seed))?.name || 'В дороге'
  if (state.source === 'track') return byId(state.seed || 0).title
  if (state.source === 'artist') return state.seed || 'Bonobo'
  return sourcesMap[state.source] || 'Вся коллекция'
}

// Simulate 1.2s download to server for missing / failed tracks
function triggerDownloadToServer(id) {
  const t = byId(id)
  if (!t || state.downloadingIds.has(t.id)) return
  const wasRetry = t.availability === 'failed'
  state.downloadingIds.add(t.id)
  draw()
  if (sheet.open && state.openMenuTrackId === t.id) openTrackMenu(t)
  toast(wasRetry ? `Повторная загрузка «${t.title}»…` : `Скачиваю «${t.title}» на сервер…`)

  clearTimeout(downloadTimers.get(t.id))
  const timer = setTimeout(() => {
    state.downloadingIds.delete(t.id)
    t.availability = 'server'
    t.playable = true
    downloadTimers.delete(t.id)
    draw()
    if (sheet.open && state.openMenuTrackId === t.id) openTrackMenu(t)
    toast(`«${t.title}» доступен на сервере`)
  }, 1200)
  downloadTimers.set(t.id, timer)
}

// --- Left Sidebar Rail (Search button + Pinned/Recent playlists toggle) ---
function renderSidebar() {
  const navHtml = navItems
    .map(
      ([key, ic, label]) =>
        `<button class="rail-btn ${state.page === key ? 'selected' : ''}" data-act="go:${key}" aria-label="${label}" title="${label}">${icon(ic)}<span>${label}</span></button>`,
    )
    .join('')

  const mobileSearchNav = `<button class="rail-btn mobile-only-nav ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск" title="Поиск">${icon('search')}<span>Поиск</span></button>`

  const isLikedPage = state.page === 'playlist' && state.detailView?.kind === 'liked'
  const visiblePlaylists =
    state.railListMode === 'pinned'
      ? state.playlists.filter((p) => p.pinned)
      : state.playlists.slice().sort((a, b) => b.recentOrder - a.recentOrder)

  const playlistsRows = visiblePlaylists.length
    ? visiblePlaylists
        .map((p) => {
          const isSelected = state.page === 'playlist' && state.detailView?.kind === 'playlist' && state.detailView?.id === p.id
          return `<div class="rail-pl-row ${isSelected ? 'selected' : ''}">
            <button class="rail-btn ${isSelected ? 'selected' : ''}" data-act="openPlaylist:${p.id}" title="${e(p.name)}">
              <span class="rail-pl-dot tone-${e(p.tone)}"></span>
              <span class="ellipsis">${e(p.name)}</span>
              <span class="rail-count">${p.ids.length}</span>
            </button>
            <button class="rail-pin-btn ${p.pinned ? 'is-pinned' : ''}" data-act="togglePin:${p.id}" title="${p.pinned ? 'Открепить' : 'Закрепить'}" aria-label="${p.pinned ? 'Открепить' : 'Закрепить'}">${icon('pin')}</button>
          </div>`
        })
        .join('')
    : `<div class="rail-empty">Нет закреплённых</div>`

  return `<aside class="rail">
    <div class="rail-head">
      <button data-act="go:listen" aria-label="На главную">${brandMark()}</button>
    </div>
    <button class="rail-search ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск">
      ${icon('search')}<span>Поиск</span>
    </button>
    <nav class="rail-nav" aria-label="Основная навигация">${navHtml}${mobileSearchNav}</nav>
    <div class="rail-playlists">
      <div class="rail-section-head">
        <span>Плейлисты</span>
        <button class="icon-btn" data-act="newPlaylist" aria-label="Новый плейлист" title="Новый плейлист">${icon('plus')}</button>
      </div>
      <div class="rail-mode-switch" role="tablist" aria-label="Фильтр плейлистов">
        <button class="${state.railListMode === 'pinned' ? 'on' : ''}" data-act="railMode:pinned">Закреплённые</button>
        <button class="${state.railListMode === 'recent' ? 'on' : ''}" data-act="railMode:recent">Недавние</button>
      </div>
      <button class="rail-btn ${isLikedPage ? 'selected' : ''}" data-act="openLiked">
        ${icon('heart')}<span>Любимое</span><span class="rail-count">${state.liked.size}</span>
      </button>
      ${playlistsRows}
    </div>
    <div class="rail-bottom">
      <button class="rail-btn" data-act="import">${icon('plus')}<span>Добавить музыку</span></button>
      <button class="rail-btn ${state.page === 'settings' ? 'selected' : ''}" data-act="go:settings">${icon('settings')}<span>Настройки</span></button>
    </div>
  </aside>`
}

function renderMobileHeader(overHero = false) {
  return `<div class="mobile-head ${overHero ? 'over-hero' : ''}">
    <button data-act="go:listen" aria-label="Слушать">${brandMark()}</button>
    <div class="flex">
      <button class="icon-btn glass-circle" data-act="go:search" aria-label="Поиск">${icon('search')}</button>
      <button class="icon-btn glass-circle" data-act="go:settings" aria-label="Настройки">${icon('settings')}</button>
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
    statusTag = '',
  } = opts
  const isLoading = t.id === state.preparingId || state.downloadingIds.has(t.id)
  const liked = state.liked.has(t.id)
  const pickAct = timelineIdx !== null ? `pickAt:${timelineIdx}` : `pick:${t.id}`

  let badgeHtml = ''
  if (statusTag === 'like') badgeHtml = `<span class="row-badge is-like">лайк</span>`
  else if (statusTag === 'skip') badgeHtml = `<span class="row-badge is-skip">пропуск</span>`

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
    ${showAlbum ? `<button class="row-album" data-act="openAlbum:${e(t.album)}" title="Открыть альбом">${e(t.album)}</button>` : ''}
    ${badgeHtml}
    ${when ? `<span class="row-when">${e(when)}</span>` : ''}
    ${availIcon(t)}
    <time class="row-time">${fmtTime(t.duration)}</time>
    ${
      showActions
        ? `<div class="row-acts">
            <button class="icon-btn ${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button>
            <button class="icon-btn" data-act="menu:${t.id}" aria-label="Ещё">${icon('ellipsis')}</button>
          </div>`
        : ''
    }
  </div>`
}

// =========================================================
// SCREEN 1: СЛУШАТЬ (01 Кадр Hero + Unified Single Queue)
// =========================================================
function renderHero() {
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.preparingId === t.id

  const artHtml =
    t.cover !== null
      ? `<div class="hero-img" style="${coverStyle(t.cover)}"></div>`
      : `<div class="hero-fallback">${brandMark()}</div>`

  const ctxAct =
    state.contextTarget?.kind === 'playlist'
      ? `openPlaylist:${state.contextTarget.id}`
      : state.contextTarget?.kind === 'liked'
        ? 'openLiked'
        : state.contextTarget?.kind === 'album'
          ? `openAlbum:${state.contextTarget.name}`
          : state.contextTarget?.kind === 'artist'
            ? `openArtist:${state.contextTarget.name}`
            : 'modeModal'

  return `<section class="hero-stage">
    ${renderMobileHeader(true)}
    <div class="hero-art">${artHtml}</div>
    <div class="hero-col">
      <div class="station-line">
        <button class="context-pill ${state.playing && !isPrep ? 'is-playing' : ''}" data-act="${e(ctxAct)}" title="Активный контекст">
          <span class="live-dot"></span>
          <span class="ctx-bullet">•</span>
          <span>${e(state.contextName)}</span>
        </button>
        <button class="source-chip" data-act="modeModal" title="Режим Flow">
          ${icon('compass')}<span>${e(modes[state.mode].name)}</span>
        </button>
        <button class="tune-btn" data-act="tuneModal" aria-label="Параметры Flow" title="Параметры Flow">${icon('sliders-horizontal')}</button>
      </div>

      <div class="hero-now" style="--length:${t.title.length}">
        <h1>${e(t.title)}</h1>
        <div class="hero-artist-row">
          <button class="hero-artist-btn" data-act="openArtist:${e(t.artist)}">${e(t.artist)}</button>
          <button class="hero-album-link" data-act="openAlbum:${e(t.album)}">${e(t.album)}</button>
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
        <button class="ctrl-circle subtle" data-act="less:${t.id}" aria-label="Меньше такого" title="Меньше такого">${icon('circle-minus')}</button>
        <button class="ctrl-circle transport solid" data-act="prev" aria-label="Предыдущий">${icon('skip-back')}</button>
        <button class="main-play solid" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">${icon(isPrep ? 'loader' : state.playing ? 'pause' : 'play', isPrep ? 'spin' : '')}</button>
        <button class="ctrl-circle transport solid" data-act="next" aria-label="Следующий">${icon('skip-forward')}</button>
        <button class="ctrl-circle ${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button>
        <button class="ctrl-circle subtle" data-act="menu:${t.id}" aria-label="Ещё" title="Ещё">${icon('ellipsis')}</button>
      </div>
    </div>
  </section>`
}

function renderListen() {
  return `${renderSourceBanner()}
    ${renderHero()}
    <section class="queue-wrap">
      <div class="qhead">
        <h2>Очередь</h2>
        <span class="qhead-ctx">• ${e(state.contextName)}</span>
        <div class="qactions">
          <button class="btn glass" data-act="scrollCurrent">${icon('audio-lines')}<span>К текущему</span></button>
          <button class="btn ghost" data-act="clearQueue">${icon('list-x')}<span>Очистить</span></button>
        </div>
      </div>
      <div class="queue-slab">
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
              : `<div class="empty-clean"><span class="kicker">Очередь</span><h3>Очередь пуста</h3><p>Запусти Flow или выбери альбом и плейлист в коллекции.</p><button class="btn primary" data-act="launchFlow">Запустить Flow</button></div>`
          }
        </div>
      </div>
    </section>`
}

function renderTopbar(root, current = '', rightHtml = '', backAct = '') {
  const rootEl = backAct
    ? `<button class="root flex" data-act="${e(backAct)}">${icon('arrow-left')}<span>${e(root)}</span></button>`
    : `<span class="root">${e(root)}</span>`
  return `${renderMobileHeader(false)}
    <div class="topbar">
      <div class="crumb">${rootEl}${current ? `<span class="sep">/</span><strong class="ellipsis">${e(current)}</strong>` : ''}</div>
      <div class="flex">${rightHtml}</div>
    </div>`
}

// =========================================================
// SCREEN 2: FLOW (Overview Luminous Matte Gradient Mode Tiles)
// =========================================================
function renderFlow() {
  const curMode = modes[state.mode]
  const artistsList = getArtists().slice(0, 6)

  let seedPickerHtml = ''
  if (state.source === 'list') {
    seedPickerHtml = `<div class="seed-strip">${state.playlists
      .map(
        (p) =>
          `<button class="seed-chip ${Number(state.seed) === p.id ? 'on' : ''}" data-act="setSeed:${p.id}">${e(p.name)}</button>`,
      )
      .join('')}</div>`
  } else if (state.source === 'artist') {
    seedPickerHtml = `<div class="seed-strip">${artistsList
      .map(
        (a) =>
          `<button class="seed-chip ${state.seed === a.name ? 'on' : ''}" data-act="setSeed:${e(a.name)}">${e(a.name)}</button>`,
      )
      .join('')}</div>`
  } else if (state.source === 'track') {
    seedPickerHtml = `<div class="seed-strip">${tracks
      .slice(0, 6)
      .map(
        (tr) =>
          `<button class="seed-chip ${Number(state.seed) === tr.id ? 'on' : ''}" data-act="setSeed:${tr.id}">${e(tr.title)}</button>`,
      )
      .join('')}</div>`
  }

  const quickSliders = ['novelty', 'similarity', 'explore', 'ai']
    .map((k) => {
      const val = state.cfg[k] ?? 0.5
      return `<label class="field">
        <div class="spread"><span>${scaleLabels[k]}</span><span class="mono" id="flow-lbl-${k}">${Number(val).toFixed(2)}</span></div>
        <input type="range" min="0" max="1" step="0.01" value="${val}" data-cfg="${k}">
      </label>`
    })
    .join('')

  return `${renderTopbar(
    'Flow',
    curMode.name,
    `<button class="btn glass" data-act="tuneModal">${icon('sliders-horizontal')}<span>Все параметры</span></button>`,
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Персональная волна</span>
        <h1>Режимы Flow</h1>
      </div>
      <p>Выбери характер потока, основу подбора и запусти непрерывную волну.</p>
    </div>

    <div class="lumen-modes-grid">
      ${Object.entries(modes)
        .map(([key, m]) => {
          const active = state.mode === key
          return `<button class="lumen-tile tone-${m.tone} ${active ? 'is-active' : ''}" data-act="pickFlowMode:${key}">
            <div class="lumen-tile-top">
              ${active ? `<span class="lumen-status-pill"><i></i>Активен</span>` : '<span></span>'}
              <span class="lumen-dots" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
            </div>
            <div class="lumen-tile-center">
              <span class="lumen-tile-title">${e(m.name)}</span>
              <span class="lumen-tile-sub">${e(m.desc)}</span>
            </div>
          </button>`
        })
        .join('')}
    </div>

    <div class="flow-launch-banner">
      <div class="flow-launch-info">
        <span class="kicker dot">Готов к запуску</span>
        <h2>${e(curMode.name)} · ${e(sourceLabel())}</h2>
        <p>${e(curMode.desc)} · интервал артиста ${state.cfg.spacing} тр.</p>
      </div>
      <div class="flow-launch-actions">
        <button class="flow-play-cta" data-act="launchFlowNow">${icon('play')}<span>Запустить Flow</span></button>
      </div>
    </div>

    <div class="flow-deck">
      <div class="flow-panel">
        <div class="spread">
          <h3>Источник волны</h3>
          <span class="kicker">${e(sourceLabel())}</span>
        </div>
        <div class="source-grid">
          ${Object.entries(sourcesMap)
            .map(([k, label]) => {
              const ic =
                k === 'list' ? 'list-music' : k === 'artist' ? 'mic' : k === 'track' ? 'music-2' : k === 'recent' ? 'clock-3' : 'layers'
              return `<button class="tactile-opt ${state.source === k ? 'on' : ''}" data-act="flowSource:${k}">${icon(ic)}<span>${label}</span></button>`
            })
            .join('')}
        </div>
        ${seedPickerHtml}
        <p>Волна учитывает локальные файлы на устройстве, треки на сервере и разрешённые внешние каталоги.</p>
      </div>

      <div class="flow-panel">
        <div class="spread">
          <h3>Быстрая настройка</h3>
          <button class="btn ghost" data-act="tuneModal">Подробнее</button>
        </div>
        ${quickSliders}
      </div>
    </div>
  </div>`
}

// =========================================================
// SCREEN 3: КОЛЛЕКЦИЯ (Альбомы, Исполнители, Плейлисты, Треки)
// =========================================================
function getFilteredTracks() {
  let list = tracks.slice()
  const f = state.libTrackFilter
  if (f === 'device') list = list.filter((t) => t.availability === 'device')
  else if (f === 'server') list = list.filter((t) => t.availability === 'server')
  else if (f === 'missing') list = list.filter((t) => t.availability === 'missing')
  else if (f === 'failed') list = list.filter((t) => t.availability === 'failed')
  else if (f === 'liked') list = list.filter((t) => state.liked.has(t.id))
  else if (f === 'reports') list = list.filter((t) => state.reported.has(t.id))

  const q = state.libQuery.trim().toLowerCase()
  if (q) list = list.filter((t) => `${t.title} ${t.artist} ${t.album} ${t.genre}`.toLowerCase().includes(q))
  return list
}

function trackFilterCount(k) {
  if (k === 'all') return tracks.length
  if (k === 'device') return tracks.filter((t) => t.availability === 'device').length
  if (k === 'server') return tracks.filter((t) => t.availability === 'server').length
  if (k === 'missing') return tracks.filter((t) => t.availability === 'missing').length
  if (k === 'failed') return tracks.filter((t) => t.availability === 'failed').length
  if (k === 'liked') return state.liked.size
  return 0
}

function renderLegend() {
  return `<div class="legend" aria-label="Статусы доступности">
    <span class="legend-item">${availIcon({ id: -1, availability: 'device' }, { interactive: false })}<span>на устройстве</span></span>
    <span class="legend-item">${availIcon({ id: -2, availability: 'server' }, { interactive: false })}<span>на сервере</span></span>
    <span class="legend-item">${availIcon({ id: -3, availability: 'missing' }, { interactive: false })}<span>не скачан</span></span>
    <span class="legend-item">${availIcon({ id: -4, availability: 'failed' }, { interactive: false })}<span>ошибка загрузки</span></span>
  </div>`
}

function renderLibrarySectionBody() {
  const q = state.libQuery.trim().toLowerCase()

  if (state.libSection === 'albums') {
    const albums = getAlbums().filter((a) => !q || `${a.name} ${a.artist} ${a.year}`.toLowerCase().includes(q))
    if (!albums.length) {
      return `<div class="slab"><div class="empty-clean"><h3>Альбомы не найдены</h3><p>Измени поисковый фильтр коллекции.</p></div></div>`
    }
    return `<div class="album-grid">
      ${albums
        .map(
          (al) => `<div class="album-card">
            <div class="album-cover-wrap">
              <button class="album-cover-btn" data-act="openAlbum:${e(al.name)}" aria-label="Открыть альбом ${e(al.name)}">
                ${coverEl(al.cover)}
              </button>
              <button class="tile-play-fab" data-act="playAlbum:${e(al.name)}" title="Слушать альбом" aria-label="Слушать ${e(al.name)}">${icon('play')}</button>
            </div>
            <button class="album-meta-btn" data-act="openAlbum:${e(al.name)}">
              <b class="ellipsis">${e(al.name)}</b>
              <small class="ellipsis">${e(al.artist)} · ${al.year} · ${pluralTracks(al.ids.length)}</small>
            </button>
          </div>`,
        )
        .join('')}
    </div>`
  }

  if (state.libSection === 'artists') {
    const artists = getArtists().filter((a) => !q || `${a.name} ${a.genre}`.toLowerCase().includes(q))
    if (!artists.length) {
      return `<div class="slab"><div class="empty-clean"><h3>Исполнители не найдены</h3><p>Измени запрос фильтра.</p></div></div>`
    }
    return `<div class="artist-grid">
      ${artists
        .map(
          (ar) => `<div class="artist-card">
            <button class="artist-open-btn" data-act="openArtist:${e(ar.name)}">
              <span class="artist-avatar" style="${coverStyle(ar.cover ?? 0)}"></span>
              <b class="ellipsis">${e(ar.name)}</b>
              <small>${e(ar.genre)} · ${pluralTracks(ar.ids.length)}</small>
            </button>
            <button class="btn glass" data-act="fromArtist:${e(ar.name)}">${icon('compass')}<span>Flow</span></button>
          </div>`,
        )
        .join('')}
    </div>`
  }

  if (state.libSection === 'playlists') {
    const lists = state.playlists.filter((p) => !q || `${p.name} ${p.desc}`.toLowerCase().includes(q))
    const showLiked = !q || 'любимое'.includes(q)
    return `<div class="playlist-grid">
      ${
        showLiked
          ? `<div class="playlist-card tone-clay">
              <div class="pl-card-top">
                <span class="lumen-status-pill">${icon('heart')}<span>Коллекция</span></span>
                <span class="lumen-dots" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
              </div>
              <button class="pl-card-main" data-act="openLiked">
                <b>Любимое</b>
                <small>Отмеченные лайком треки · ${pluralTracks(state.liked.size)}</small>
              </button>
              <button class="tile-play-fab" data-act="playLiked" title="Слушать Любимое" aria-label="Слушать Любимое">${icon('play')}</button>
            </div>`
          : ''
      }
      ${lists
        .map(
          (p) => `<div class="playlist-card tone-${e(p.tone)}">
            <div class="pl-card-top">
              <span class="lumen-status-pill">${pluralTracks(p.ids.length)}</span>
              <button class="icon-btn glass-circle ${p.pinned ? 'liked' : ''}" style="width:32px;height:32px" data-act="togglePin:${p.id}" title="${p.pinned ? 'Открепить' : 'Закрепить'}" aria-label="${p.pinned ? 'Открепить' : 'Закрепить'}">${icon('pin')}</button>
            </div>
            <button class="pl-card-main" data-act="openPlaylist:${p.id}">
              <b>${e(p.name)}</b>
              <small>${e(p.desc || 'Пользовательский плейлист')}</small>
            </button>
            <button class="tile-play-fab" data-act="playPlaylist:${p.id}" title="Слушать ${e(p.name)}" aria-label="Слушать ${e(p.name)}">${icon('play')}</button>
          </div>`,
        )
        .join('')}
      <button class="playlist-card is-create" data-act="newPlaylist">
        <span class="icon-btn glass-circle">${icon('plus')}</span>
        <b>Новый плейлист</b>
        <small>Собрать свою подборку</small>
      </button>
    </div>`
  }

  // tracks view
  const trackTabs = {
    all: 'Все',
    device: 'На устройстве',
    server: 'На сервере',
    missing: 'Не скачаны',
    failed: 'Ошибки',
    liked: 'Любимое',
  }
  const items = getFilteredTracks()
  return `<div class="stack" style="gap:18px">
    <div class="spread" style="flex-wrap:wrap;gap:14px">
      <div class="filter-rail" role="tablist" style="border-bottom:0">
        ${Object.entries(trackTabs)
          .map(
            ([k, label]) =>
              `<button class="${state.libTrackFilter === k ? 'on' : ''}" data-act="libTrackFilter:${k}">${label} <sup>${trackFilterCount(k)}</sup></button>`,
          )
          .join('')}
      </div>
      ${renderLegend()}
    </div>
    <div class="slab">
      <div class="track-list">
        ${
          items.length
            ? items.map((t, i) => renderRow(t, i)).join('')
            : `<div class="empty-clean"><h3>Треки не найдены</h3><p>Попробуй другой фильтр или добавь музыку.</p><button class="btn" data-act="import">Добавить музыку</button></div>`
        }
      </div>
    </div>
  </div>`
}

function renderLibrary() {
  const albumsCount = getAlbums().length
  const artistsCount = getArtists().length
  const playlistsCount = state.playlists.length + 1
  const secNames = {
    albums: 'Альбомы',
    artists: 'Исполнители',
    playlists: 'Плейлисты',
    tracks: 'Треки',
  }

  return `${renderTopbar(
    'Коллекция',
    secNames[state.libSection],
    `<button class="btn primary" data-act="import">${icon('plus')}<span>Добавить</span></button>`,
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Медиатека</span>
        <h1>Коллекция</h1>
      </div>
      <label class="inline-filter">
        ${icon('search')}
        <input id="libQuery" type="search" value="${e(state.libQuery)}" placeholder="Фильтр по коллекции…" aria-label="Фильтр по коллекции">
        ${state.libQuery ? `<button class="icon-btn" style="width:24px;height:24px" data-act="clearLibQuery" aria-label="Очистить">${icon('x')}</button>` : ''}
      </label>
    </div>

    <div class="filter-rail" role="tablist">
      <button class="${state.libSection === 'albums' ? 'on' : ''}" data-act="libSection:albums">Альбомы <sup>${albumsCount}</sup></button>
      <button class="${state.libSection === 'artists' ? 'on' : ''}" data-act="libSection:artists">Исполнители <sup>${artistsCount}</sup></button>
      <button class="${state.libSection === 'playlists' ? 'on' : ''}" data-act="libSection:playlists">Плейлисты <sup>${playlistsCount}</sup></button>
      <button class="${state.libSection === 'tracks' ? 'on' : ''}" data-act="libSection:tracks">Треки <sup>${tracks.length}</sup></button>
    </div>

    <div id="libSectionBody">${renderLibrarySectionBody()}</div>
  </div>`
}

// =========================================================
// SCREEN 4: СТРАНИЦА ПЛЕЙЛИСТА / АЛЬБОМА / ИСПОЛНИТЕЛЯ
// =========================================================
function resolveDetailEntity() {
  const dv = state.detailView || { kind: 'playlist', id: 1 }
  if (dv.kind === 'liked') {
    const list = [...state.liked].map(byId)
    const dur = list.reduce((s, t) => s + t.duration, 0)
    return {
      kind: 'liked',
      kicker: 'Плейлист',
      title: 'Любимое',
      subtitle: `Твои отмеченные треки · ${pluralTracks(list.length)}${list.length ? ' · ' + fmtTotalMin(dur) : ''}`,
      tone: 'clay',
      cover: null,
      lumenIcon: 'heart',
      tracks: list,
      playAct: 'playLiked',
      shuffleAct: 'shuffleLiked',
      flowAct: 'flowFromLiked',
      pinned: false,
      canPin: false,
    }
  }
  if (dv.kind === 'album') {
    const al = getAlbums().find((a) => a.name === dv.name) || getAlbums()[0]
    const list = al.ids.map(byId)
    const matchingPl = state.playlists.find((p) => p.name === al.name)
    return {
      kind: 'album',
      kicker: 'Альбом',
      title: al.name,
      subtitle: `${al.artist} · ${al.year} · ${pluralTracks(list.length)} · ${fmtTotalMin(al.duration)}`,
      tone: 'sand',
      cover: al.cover,
      tracks: list,
      playAct: `playAlbum:${al.name}`,
      shuffleAct: `shuffleAlbum:${al.name}`,
      flowAct: `fromArtist:${al.artist}`,
      canPin: true,
      pinned: Boolean(matchingPl?.pinned),
      pinAct: `pinAlbum:${al.name}`,
    }
  }
  if (dv.kind === 'artist') {
    const ar = getArtists().find((a) => a.name === dv.name) || getArtists()[0]
    const list = ar.ids.map(byId)
    const dur = list.reduce((s, t) => s + t.duration, 0)
    return {
      kind: 'artist',
      kicker: 'Исполнитель',
      title: ar.name,
      subtitle: `${ar.genre} · ${pluralTracks(list.length)} · ${fmtTotalMin(dur)}`,
      tone: 'slate',
      cover: ar.cover,
      isArtist: true,
      tracks: list,
      playAct: `playArtist:${ar.name}`,
      shuffleAct: `shuffleArtist:${ar.name}`,
      flowAct: `fromArtist:${ar.name}`,
      canPin: false,
    }
  }
  // playlist
  const pl = state.playlists.find((p) => p.id === Number(dv.id)) || state.playlists[0]
  if (!pl) {
    state.detailView = { kind: 'liked' }
    return resolveDetailEntity()
  }
  const list = pl.ids.map(byId)
  const dur = list.reduce((s, t) => s + t.duration, 0)
  return {
    kind: 'playlist',
    id: pl.id,
    kicker: 'Плейлист',
    title: pl.name,
    subtitle: `${pl.desc ? pl.desc + ' · ' : ''}${pluralTracks(list.length)}${list.length ? ' · ' + fmtTotalMin(dur) : ''}`,
    tone: pl.tone || 'sand',
    cover: null,
    lumenIcon: 'list-music',
    tracks: list,
    playAct: `playPlaylist:${pl.id}`,
    shuffleAct: `shufflePlaylist:${pl.id}`,
    flowAct: `flowFromPlaylist:${pl.id}`,
    canPin: true,
    pinned: Boolean(pl.pinned),
    pinAct: `togglePin:${pl.id}`,
    deletable: true,
  }
}

function renderPlaylistPage() {
  const ent = resolveDetailEntity()
  const coverBox = ent.lumenIcon
    ? `<div class="detail-cover is-lumen tone-${e(ent.tone)}">${icon(ent.lumenIcon)}</div>`
    : `<div class="detail-cover ${ent.isArtist ? 'is-artist' : ''}">${coverEl(ent.cover)}</div>`

  return `${renderTopbar(
    'Коллекция',
    ent.title,
    ent.deletable
      ? `<button class="btn ghost" data-act="deletePlaylist:${ent.id}">${icon('trash-2')}<span>Удалить</span></button>`
      : '',
    'go:library',
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <section class="detail-hero">
      <div class="detail-backdrop tone-${e(ent.tone)}"></div>
      ${coverBox}
      <div class="detail-info">
        <span class="kicker dot">${e(ent.kicker)}</span>
        <h1>${e(ent.title)}</h1>
        <p class="detail-meta">${e(ent.subtitle)}</p>
        <div class="detail-actions">
          <button class="btn primary" data-act="${e(ent.playAct)}" ${!ent.tracks.length ? 'disabled' : ''}>${icon('play')}<span>Слушать</span></button>
          ${
            ent.canPin
              ? `<button class="btn glass ${ent.pinned ? 'is-on' : ''}" data-act="${e(ent.pinAct)}">${icon('pin')}<span>${ent.pinned ? 'Закреплено' : 'Закрепить'}</span></button>`
              : ''
          }
          <button class="btn glass" data-act="${e(ent.shuffleAct)}" ${!ent.tracks.length ? 'disabled' : ''}>${icon('shuffle')}<span>Перемешать</span></button>
          <button class="btn glass" data-act="${e(ent.flowAct)}">${icon('compass')}<span>Flow</span></button>
        </div>
      </div>
    </section>

    <div class="spread" style="flex-wrap:wrap;gap:12px">
      <h3>Список треков</h3>
      ${renderLegend()}
    </div>

    <div class="slab">
      <div class="track-list">
        ${
          ent.tracks.length
            ? ent.tracks.map((t, idx) => renderRow(t, idx, { showAlbum: ent.kind !== 'album' })).join('')
            : `<div class="empty-clean"><h3>Пока нет треков</h3><p>Открой меню любого трека, чтобы добавить его сюда.</p><button class="btn" data-act="go:library">К коллекции</button></div>`
        }
      </div>
    </div>
  </div>`
}

// =========================================================
// SCREEN 5: ПОИСК (Search History + Local & External Tabs)
// =========================================================
function getSearchMatches(rawQuery) {
  const q = rawQuery.trim().toLowerCase()
  if (!q) return { tracks: [], albums: [], artists: [], playlists: [] }
  return {
    tracks: tracks.filter((t) => `${t.title} ${t.artist} ${t.album} ${t.genre}`.toLowerCase().includes(q)),
    albums: getAlbums().filter((a) => `${a.name} ${a.artist}`.toLowerCase().includes(q)),
    artists: getArtists().filter((a) => `${a.name} ${a.genre}`.toLowerCase().includes(q)),
    playlists: state.playlists.filter((p) => `${p.name} ${p.desc}`.toLowerCase().includes(q)),
  }
}

function renderSearchBodyContent() {
  const q = state.searchQuery.trim()
  const matches = getSearchMatches(q)

  if (state.searchScope === 'external') {
    const labelQuery = q || 'Jon Hopkins'
    return `<div class="slab">
      <div class="slab-head">
        <strong>Внешние каталоги</strong>
        <button class="btn ghost" data-act="sourceStatus">Очередь поиска</button>
      </div>
      <div class="flat-list">
        <div class="flat-row">
          <div><b>${e(labelQuery)} — Open Eye Signal (Club Mix)</b><small>OpenSubsonic · FLAC 24-bit · 8:02</small></div>
          <button class="btn" data-act="simJobs">${icon('download')}<span>Скачать</span></button>
        </div>
        <div class="flat-row">
          <div><b>${e(labelQuery)} — Two Thousand and Seventeen</b><small>Openverse · CC0 · 4:12</small></div>
          <button class="btn" data-act="simJobs">${icon('download')}<span>Скачать</span></button>
        </div>
        <div class="flat-row">
          <div><b>${e(labelQuery)} — Похожие релизы и рекомендации</b><small>ListenBrainz · метаданные и связи</small></div>
          <button class="btn" data-act="simJobs">${icon('plus')}<span>Импорт</span></button>
        </div>
        <div class="flat-row">
          <div><b>Jon Hopkins — Emerald Rush (Official Video)</b><small>YouTube Music · видео · 5:36</small></div>
          <button class="btn ghost" data-act="video:15">Открыть</button>
        </div>
      </div>
    </div>`
  }

  if (!q) {
    return `<div class="slab">
        <div class="slab-head">
          <strong>История поиска</strong>
          ${
            state.searchHistory.length
              ? `<button class="btn ghost" data-act="clearSearchHist">Очистить</button>`
              : `<span class="kicker">пусто</span>`
          }
        </div>
        ${
          state.searchHistory.length
            ? `<div class="hist-list">${state.searchHistory
                .map(
                  (term, idx) =>
                    `<div class="hist-item">
                      <button class="hist-pick" data-act="applySearch:${e(term)}">${icon('history')}<span>${e(term)}</span></button>
                      <button class="icon-btn" data-act="delSearchHist:${idx}" aria-label="Удалить из истории">${icon('x')}</button>
                    </div>`,
                )
                .join('')}</div>`
            : `<div class="empty-clean"><p>История запросов пуста. Введи название трека, альбома или исполнителя.</p></div>`
        }
      </div>

      <div class="stack">
        <h3>Быстрый переход к альбомам</h3>
        <div class="album-grid">
          ${getAlbums()
            .slice(0, 4)
            .map(
              (al) => `<div class="album-card">
                <div class="album-cover-wrap">
                  <button class="album-cover-btn" data-act="openAlbum:${e(al.name)}">${coverEl(al.cover)}</button>
                  <button class="tile-play-fab" data-act="playAlbum:${e(al.name)}" aria-label="Слушать">${icon('play')}</button>
                </div>
                <button class="album-meta-btn" data-act="openAlbum:${e(al.name)}">
                  <b class="ellipsis">${e(al.name)}</b>
                  <small class="ellipsis">${e(al.artist)}</small>
                </button>
              </div>`,
            )
            .join('')}
        </div>
      </div>`
  }

  const totalLocal = matches.tracks.length + matches.albums.length + matches.artists.length + matches.playlists.length
  if (!totalLocal) {
    return `<div class="slab">
      <div class="empty-clean">
        <h3>В локальной коллекции не найдено</h3>
        <p>Попробуй проверить подключённые внешние источники по запросу «${e(q)}».</p>
        <button class="btn primary" data-act="searchScope:external">Искать во внешних источниках</button>
      </div>
    </div>`
  }

  return `<div class="stack" style="gap:22px">
    ${
      matches.albums.length
        ? `<div class="stack" style="gap:12px">
            <h3>Альбомы</h3>
            <div class="album-grid">
              ${matches.albums
                .map(
                  (al) => `<div class="album-card">
                    <div class="album-cover-wrap">
                      <button class="album-cover-btn" data-act="openAlbum:${e(al.name)}">${coverEl(al.cover)}</button>
                      <button class="tile-play-fab" data-act="playAlbum:${e(al.name)}" aria-label="Слушать">${icon('play')}</button>
                    </div>
                    <button class="album-meta-btn" data-act="openAlbum:${e(al.name)}">
                      <b class="ellipsis">${e(al.name)}</b>
                      <small class="ellipsis">${e(al.artist)} · ${al.year}</small>
                    </button>
                  </div>`,
                )
                .join('')}
            </div>
          </div>`
        : ''
    }
    ${
      matches.artists.length
        ? `<div class="slab">
            <div class="slab-head"><strong>Исполнители</strong><span class="kicker">${matches.artists.length}</span></div>
            <div class="flat-list">
              ${matches.artists
                .map(
                  (ar) => `<div class="flat-row">
                    <button class="flex" data-act="openArtist:${e(ar.name)}">
                      <span class="artist-avatar" style="width:38px;height:38px;${coverStyle(ar.cover)}"></span>
                      <span><b>${e(ar.name)}</b><small>${e(ar.genre)} · ${pluralTracks(ar.ids.length)}</small></span>
                    </button>
                    <button class="btn glass" data-act="fromArtist:${e(ar.name)}">${icon('compass')}<span>Flow</span></button>
                  </div>`,
                )
                .join('')}
            </div>
          </div>`
        : ''
    }
    ${
      matches.tracks.length
        ? `<div class="slab">
            <div class="slab-head"><strong>Треки</strong><span class="kicker">${matches.tracks.length}</span></div>
            <div class="track-list">${matches.tracks.map((t, i) => renderRow(t, i)).join('')}</div>
          </div>`
        : ''
    }
  </div>`
}

function renderSearch() {
  const q = state.searchQuery.trim()
  const matches = getSearchMatches(q)
  const localCount = q ? matches.tracks.length + matches.albums.length : tracks.length

  return `${renderTopbar('Поиск', state.searchScope === 'local' ? 'В коллекции' : 'Внешние источники')}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="stack" style="gap:16px">
      <div class="tactile-search-box">
        ${icon('search')}
        <input id="pageSearch" type="search" value="${e(state.searchQuery)}" placeholder="Трек, исполнитель, альбом или жанр…" aria-label="Поиск">
        <button id="clearSearchBtn" class="icon-btn" data-act="clearSearchInput" aria-label="Очистить" ${state.searchQuery ? '' : 'hidden'}>${icon('x')}</button>
      </div>
      <div class="filter-rail" role="tablist">
        <button class="${state.searchScope === 'local' ? 'on' : ''}" data-act="searchScope:local">В коллекции <sup id="searchLocalCount">${localCount}</sup></button>
        <button class="${state.searchScope === 'external' ? 'on' : ''}" data-act="searchScope:external">Внешние источники</button>
      </div>
    </div>
    <div id="searchBody">${renderSearchBodyContent()}</div>
  </div>`
}

// =========================================================
// SCREEN 6: ИСТОРИЯ (Grouped by Day + Clean Pill-Free Filter Bar)
// =========================================================
function renderHistory() {
  const filters = {
    all: 'Все',
    finish: 'Дослушано',
    like: 'Лайки',
    skip: 'Пропуски',
  }
  const rows =
    state.historyFilter === 'all'
      ? state.historyLog
      : state.historyLog.filter((item) => item.status === state.historyFilter)
  const days = ['Сегодня', 'Вчера', 'На этой неделе'].filter((d) => rows.some((r) => r.day === d))

  return `${renderTopbar(
    'История',
    filters[state.historyFilter],
    `<button class="btn glass" data-act="go:listen">${icon('audio-lines')}<span>К плееру</span></button>`,
  )}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Журнал прослушиваний</span>
        <h1>История</h1>
      </div>
      ${renderLegend()}
    </div>

    <div class="filter-rail" role="tablist">
      ${Object.entries(filters)
        .map(([k, label]) => {
          const cnt =
            k === 'all' ? state.historyLog.length : state.historyLog.filter((r) => r.status === k).length
          return `<button class="${state.historyFilter === k ? 'on' : ''}" data-act="histFilter:${k}">${label} <sup>${cnt}</sup></button>`
        })
        .join('')}
    </div>

    ${
      days.length
        ? days
            .map((day) => {
              const items = rows.filter((r) => r.day === day)
              return `<div class="slab">
                <div class="slab-head"><strong>${day}</strong><span class="kicker">${pluralTracks(items.length)}</span></div>
                <div class="track-list">${items
                  .map((r, i) =>
                    renderRow(byId(r.id), i, {
                      showNum: false,
                      when: r.time,
                      statusTag: r.status,
                    }),
                  )
                  .join('')}</div>
              </div>`
            })
            .join('')
        : `<div class="slab"><div class="empty-clean"><h3>Записей нет</h3><p>В этой категории пока нет прослушанных треков.</p></div></div>`
    }
  </div>`
}

// =========================================================
// SCREEN 7: НАСТРОЙКИ (Основные / Источники / Аналитика)
// =========================================================
function renderSettingsAnalytics() {
  const genres = [
    ['Electronic', 18, 12],
    ['Ambient', 11, 9],
    ['IDM / Minimal', 9, 11],
    ['UK Garage', 7, 4],
    ['Synthwave', 5, 2],
  ]
  const devCount = tracks.filter((t) => t.availability === 'device').length
  const srvCount = tracks.filter((t) => t.availability === 'server').length

  return `<div class="stack" style="gap:22px">
    <div class="metrics-row">
      <div class="metric-tile"><span class="kicker">На устройстве</span><strong>${devCount}</strong></div>
      <div class="metric-tile"><span class="kicker">На сервере</span><strong>${srvCount}</strong></div>
      <div class="metric-tile"><span class="kicker">За 7 дней</span><strong>48</strong></div>
      <div class="metric-tile"><span class="kicker">Ошибка модели</span><strong>.138</strong></div>
    </div>

    <div class="grid-2">
      <div class="slab">
        <div class="slab-head"><strong>Веса сигналов Flow</strong><span class="kicker">${state.cfg.auto ? 'автообучение' : 'ручные'}</span></div>
        ${Object.entries(modelsMeta)
          .map(
            ([, [name, w, count, , err]]) => `<div class="signal-row">
              <span>${name}</span>
              <div class="signal-meter"><i style="width:${Math.min(100, w * 235)}%"></i></div>
              <span class="mono muted" style="text-align:right">${count} · ${err.toFixed(2)} <b style="color:var(--ink)">${w.toFixed(2)}</b></span>
            </div>`,
          )
          .join('')}
      </div>

      <div class="slab">
        <div class="slab-head"><strong>Жанры · 7 дней</strong><span class="kicker">сейчас / пред.</span></div>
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

    <div class="slab" style="padding:4px 20px">
      <details style="border-top:0">
        <summary>История обучения весов</summary>
        <div class="flat-list">
          <div class="flat-row"><span>№14 · Лайк трека · автообновление</span><button class="btn ghost" data-act="toast:Веса возвращены к шагу №14">Вернуть</button></div>
          <div class="flat-row"><span>№13 · Пропуск · автообновление</span><button class="btn ghost" data-act="toast:Веса возвращены к шагу №13">Вернуть</button></div>
          <div class="flat-row"><span>Сброс персонализации</span><button class="btn" data-act="toast:Исходные веса восстановлены">Сбросить веса</button></div>
        </div>
      </details>
    </div>
  </div>`
}

function renderSettings() {
  const permRow = (k, title, sub) =>
    `<label class="flat-row" style="cursor:pointer"><div><div>${title}</div><small>${sub}</small></div><input type="checkbox" class="switch" data-perm="${k}" ${state.permissions[k] ? 'checked' : ''}></label>`

  const devCount = tracks.filter((t) => t.availability === 'device').length
  const srvCount = tracks.filter((t) => t.availability === 'server').length
  const misCount = tracks.filter((t) => t.availability === 'missing').length
  const errCount = tracks.filter((t) => t.availability === 'failed').length

  const tabBody =
    state.settingsTab === 'analytics'
      ? renderSettingsAnalytics()
      : state.settingsTab === 'sources'
        ? `<div class="slab">
            <div class="slab-head"><strong>Внешние источники</strong><button class="btn ghost" data-act="sourceStatus">Очередь поиска</button></div>
            <div class="flat-list">
              ${permRow('listenbrainz', 'ListenBrainz', 'Рекомендации и связи по метаданным')}
              ${permRow('subsonic', 'OpenSubsonic', 'Потоки, файлы и обложки с личного сервера')}
              ${permRow('openverse', 'Openverse', 'Открытые аудиозаписи CC0')}
              ${permRow('jamendo', 'Jamendo', 'Каталог независимых релизов')}
              ${permRow('youtube', 'YouTube Music', 'Открытие клипов отдельно от аудиоочереди')}
              ${permRow('automatic', 'Автопоиск при импорте', 'Докачивать недостающие треки на сервер')}
            </div>
          </div>`
        : `<div class="stack" style="gap:22px">
            <div class="slab">
              <div class="slab-head"><strong>Flow и воспроизведение</strong><span class="kicker dot">активен</span></div>
              <div class="flat-list">
                <div class="flat-row"><div><div>Параметры алгоритма Flow</div><small>Новизна, похожесть звучания, фильтр ИИ и интервалы</small></div><button class="btn" data-act="tuneModal">Настроить</button></div>
                <label class="flat-row" style="cursor:pointer"><div><div>Автозагрузка нескачанных треков</div><small>Загружать на сервер при запуске трека в очереди</small></div><input type="checkbox" class="switch" data-setting="onDemand" ${state.onDemand ? 'checked' : ''}></label>
                <label class="flat-row"><div><div>Предзагрузка впереди по очереди</div><small>Кешировать следующие позиции заранее</small></div><select class="compact-select" id="prefetchSel">${[0, 1, 2, 3, 5].map((n) => `<option value="${n}" ${state.prefetch === n ? 'selected' : ''}>${n ? n + ' тр.' : 'Выкл.'}</option>`).join('')}</select></label>
              </div>
            </div>

            <div class="slab">
              <div class="slab-head"><strong>Правила исполнителей</strong><button class="btn ghost" data-act="ruleModal">Добавить</button></div>
              <div class="flat-list">
                ${
                  Object.entries(state.rules)
                    .map(
                      ([name, kind]) =>
                        `<div class="flat-row"><span>${e(name)} <span class="faint">· ${kind === 'block' ? 'заблокирован' : 'белый список'}</span></span><button class="icon-btn" data-act="unrule:${e(name)}" aria-label="Удалить">${icon('x')}</button></div>`,
                    )
                    .join('') || '<div class="flat-row faint">Правил пока нет</div>'
                }
              </div>
            </div>

            <div class="slab">
              <div class="slab-head"><strong>Хранилище и доступ</strong></div>
              <div class="flat-list">
                <div class="flat-row">
                  <div>
                    <div>Состояние фонотеки</div>
                    <small>Устройство: ${devCount} · Сервер: ${srvCount} · Не скачаны: ${misCount} · Ошибки: ${errCount}</small>
                  </div>
                  <button class="btn" data-act="import">Импорт</button>
                </div>
                <div class="flat-row"><div><div>Аккаунт и сессия</div><small>Авторизация личного сервера</small></div><button class="btn danger" data-act="loginModal">Выйти</button></div>
              </div>
            </div>
          </div>`

  const tabLabels = {
    general: 'Основные',
    sources: 'Источники',
    analytics: 'Аналитика',
  }

  return `${renderTopbar('Настройки', tabLabels[state.settingsTab])}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker dot">Система</span>
        <h1>Настройки</h1>
      </div>
    </div>
    <div class="filter-rail" role="tablist">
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

// --- Floating Mini-Player on non-listen screens ---
function renderMiniPlayer() {
  if (state.page === 'listen') return ''
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.preparingId === t.id
  return `<div class="mini-player" style="--p:${(state.seconds / t.duration) * 100}%">
    <div class="mini-progress"><i></i></div>
    ${coverEl(t, { loading: isPrep })}
    <button class="mini-track-btn" data-act="go:listen" aria-label="Открыть плеер">
      <b class="ellipsis">${e(t.title)}</b>
      <small class="ellipsis">${isPrep ? 'Загружаю трек…' : `${e(t.artist)} · • ${e(state.contextName)}`}</small>
    </button>
    ${availIcon(t)}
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
  const count = Math.max(36, Math.floor(width / 4.4))
  let seed = currentTrack().id * 97 + 71
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  let html = ''
  for (let i = 0; i < count; i++) {
    const x = i / count
    const env = (0.28 + 0.72 * Math.sin(x * 18 + 1) ** 2) * (0.5 + 0.5 * Math.cos(42 * x + 2) ** 2)
    const h = 12 + env * (24 + 60 * rand())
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
    state.page === 'listen'
      ? renderListen()
      : state.page === 'flow'
        ? renderFlow()
        : state.page === 'library'
          ? renderLibrary()
          : state.page === 'playlist'
            ? renderPlaylistPage()
            : state.page === 'search'
              ? renderSearch()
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
    searchInp.oninput = (ev) => {
      state.searchQuery = ev.target.value
      const body = $('#searchBody')
      if (body) body.innerHTML = renderSearchBodyContent()
      const clearBtn = $('#clearSearchBtn')
      if (clearBtn) clearBtn.hidden = !state.searchQuery
      const cntEl = $('#searchLocalCount')
      if (cntEl) {
        const q = state.searchQuery.trim()
        const m = getSearchMatches(q)
        cntEl.textContent = q ? m.tracks.length + m.albums.length : tracks.length
      }
    }
    searchInp.onkeydown = (ev) => {
      if (ev.key === 'Enter' && state.searchQuery.trim()) {
        recordSearchTerm(state.searchQuery.trim())
      }
    }
  }

  const libInput = $('#libQuery')
  if (libInput) {
    libInput.oninput = (ev) => {
      state.libQuery = ev.target.value
      const box = $('#libSectionBody')
      if (box) box.innerHTML = renderLibrarySectionBody()
    }
  }

  const prefetchSel = $('#prefetchSel')
  if (prefetchSel) {
    prefetchSel.onchange = () => {
      state.prefetch = Number(prefetchSel.value)
      toast(`Предзагрузка: ${state.prefetch ? state.prefetch + ' тр.' : 'выкл.'}`)
    }
  }
}

function recordSearchTerm(term) {
  const clean = term.trim()
  if (!clean) return
  state.searchHistory = [
    clean,
    ...state.searchHistory.filter((x) => x.toLowerCase() !== clean.toLowerCase()),
  ].slice(0, 8)
}

function startQueueWithContext(trackIds, contextName, contextTarget, shuffle = false) {
  const playableIds = trackIds.filter((id) => byId(id).playable)
  const list = (playableIds.length ? playableIds : trackIds).slice()
  if (!list.length) return toast('В подборке пока нет треков')
  if (shuffle) {
    for (let i = list.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1))
      ;[list[i], list[j]] = [list[j], list[i]]
    }
  }
  state.timeline = list
  state.currentIndex = 0
  state.contextName = contextName
  state.contextTarget = contextTarget
  state.page = 'listen'
  window.scrollTo(0, 0)
  activateTrack(byId(list[0]), 0)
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
  if (state.onDemand && (t.availability === 'missing' || t.availability === 'failed')) {
    state.preparingId = t.id
    state.playing = false
    draw()
    toast(`Загружаю «${t.title}» на сервер…`)
    prepareTimer = setTimeout(() => {
      t.availability = 'server'
      state.preparingId = null
      state.playing = true
      draw()
      toast(`Играет: ${t.title}`)
    }, 1200)
    return
  }

  state.preparingId = null
  state.playing = true
  draw()
}

// =========================================================
// MODALS
// =========================================================
function openModeModal() {
  modal(
    'Режим Flow',
    `<div class="choice-list">
      ${Object.entries(modes)
        .map(
          ([k, m]) =>
            `<button class="choice ${state.mode === k ? 'on' : ''}" data-act="setMode:${k}">
              <span class="choice-left">${icon(m.icon)}<span><b>${e(m.name)}</b><br><small>${e(m.desc)}</small></span></span>
              ${state.mode === k ? icon('check') : ''}
            </button>`,
        )
        .join('')}
    </div>`,
    `<button class="btn ghost" data-act="goFlowPage">Открыть страницу Flow</button>`,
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
    `<div class="spread"><span class="kicker dot">${e(modes[state.mode].name)}</span><button class="btn ghost" data-act="resetTune">Сбросить</button></div>
    ${['novelty', 'similarity', 'explore', 'recent'].map((k) => sliderRow(k, scaleLabels[k])).join('')}
    <label class="field-row"><span>Интервал артиста, треков</span><input type="number" min="0" max="50" value="${state.cfg.spacing}" id="spacingInp"></label>
    <details><summary>Звучание и настроение</summary><div class="stack">
      ${sliderRow('energy', scaleLabels.energy)}
      ${sliderRow('valence', scaleLabels.valence)}
      ${sliderRow('popularity', scaleLabels.popularity)}
      ${chkRow('strict', 'Только с известными значениями')}
    </div></details>
    <details><summary>Годы, жанры и языки</summary><div class="stack">
      <div class="grid-2"><label class="field">Год от<input type="number" value="${state.cfg.start}"></label><label class="field">Год до<input type="number" value="${state.cfg.end}"></label></div>
      <label class="field">Жанры<input type="text" placeholder="Electronic, Ambient, IDM"></label>
    </div></details>
    <details><summary>Знакомость и фильтр ИИ</summary><div class="stack">
      ${sliderRow('familiar', scaleLabels.familiar)}
      ${sliderRow('ai', scaleLabels.ai)}
      ${chkRow('auto', 'Автоматическое обучение весов')}
    </div></details>`,
    `<button class="btn ghost" data-act="close">Отмена</button><button class="btn primary" data-act="applyTune">Применить</button>`,
  )
}

function openTrackMenu(t) {
  state.openMenuTrackId = t.id
  const liked = state.liked.has(t.id)
  const isDownloading = state.downloadingIds.has(t.id) || state.preparingId === t.id

  let dlActionHtml = ''
  if (isDownloading) {
    dlActionHtml = `<button class="menu-item" disabled>${icon('loader', 'spin')}<span>Загружается на сервер…</span></button>`
  } else if (t.availability === 'missing') {
    dlActionHtml = `<button class="menu-item" data-act="dlTrack:${t.id}">${icon('download')}<span>Скачать на сервер</span></button>`
  } else if (t.availability === 'failed') {
    dlActionHtml = `<button class="menu-item" data-act="dlTrack:${t.id}">${icon('refresh-cw')}<span>Повторить скачивание на сервер</span></button>`
  } else if (t.availability === 'server' && t.playable) {
    dlActionHtml = `<button class="menu-item" data-act="downloadDevice:${t.id}">${icon('download')}<span>Сохранить на устройство</span></button>`
  }

  modal(
    t.title,
    `<div class="flex" style="gap:12px">
      ${coverEl(t)}
      <div class="grow">
        <b>${e(t.artist)}</b><br>
        <small>${e(t.album)} · ${e(availText(t.availability))}</small>
      </div>
      ${availIcon(t)}
    </div>
    <div class="menu-list">
      ${t.playable ? `<button class="menu-item" data-act="pick:${t.id}">${icon('play')}<span>Воспроизвести</span></button>` : `<button class="menu-item" data-act="dlTrack:${t.id}">${icon('download')}<span>Найти и скачать аудио</span></button>`}
      ${dlActionHtml}
      ${t.youtube && state.permissions.youtube ? `<button class="menu-item" data-act="video:${t.id}">${icon('play')}<span>Открыть видео на YouTube</span></button>` : ''}
      <div class="menu-sep"></div>
      <button class="menu-item" data-act="openAlbum:${e(t.album)}">${icon('disc')}<span>Перейти к альбому «${e(t.album)}»</span></button>
      <button class="menu-item" data-act="openArtist:${e(t.artist)}">${icon('mic')}<span>Перейти к исполнителю</span></button>
      <button class="menu-item" data-act="addTo:${t.id}">${icon('list-plus')}<span>Добавить в плейлист</span></button>
      <div class="menu-sep"></div>
      <button class="menu-item" data-act="why:${t.id}">${icon('info')}<span>Почему этот трек?</span></button>
      <button class="menu-item" data-act="fromTrack:${t.id}">${icon('radio')}<span>Flow по треку</span></button>
      <button class="menu-item" data-act="fromArtist:${e(t.artist)}">${icon('compass')}<span>Flow по исполнителю</span></button>
      <div class="menu-sep"></div>
      <button class="menu-item" data-act="like:${t.id}">${icon('heart')}<span>${liked ? 'Убрать из Любимого' : 'Добавить в Любимое'}</span></button>
      <button class="menu-item" data-act="edit:${t.id}">${icon('pencil')}<span>Изменить признаки</span></button>
      <button class="menu-item" data-act="ruleModal:${e(t.artist)}">${icon('shield')}<span>Правило для исполнителя</span></button>
      <button class="menu-item danger" data-act="report:${t.id}">${icon('bot')}<span>${state.reported.has(t.id) ? 'Снять отметку об ИИ' : 'Подозрение на ИИ'}</span></button>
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
        ? `<p>${w.fresh ? 'Незнакомый трек' : 'Знакомый трек'} · итоговый ранг <b class="mono" style="color:var(--ink)">${w.score.toFixed(3)}</b> (близость — ${w.affinity.toFixed(3)}).</p>
           <div class="flat-list">${Object.entries(w.features)
             .map(
               ([k, v]) =>
                 `<div class="flat-row"><span>${modelsMeta[k]?.[0] || k}</span><span class="mono">${v.toFixed(2)} × ${(w.weights[k] || 0).toFixed(2)}</span></div>`,
             )
             .join('')}</div>`
        : '<p>Выбран из коллекции напрямую.</p>'
    }
    <p>Статус · ${e(availText(t.availability))}<br>Обложка · ${t.cover !== null ? '1:1 квадрат' : 'нет (фолбэк)'} · ИИ · ${t.ai.toFixed(2)}</p>`,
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
      <label class="field">Вероятность ИИ<input type="number" step="0.01" min="0" max="1" value="${t.ai}"></label>
    </div>`,
    `<button class="btn ghost" data-act="close">Отмена</button><button class="btn primary" data-act="saveEdit">Сохранить</button>`,
  )
}

function openImportModal() {
  modal(
    'Добавить музыку',
    `<div class="stack">
      <p>Аудиофайлы MP3, FLAC, M4A, WAV, OGG, Opus · до 150 МБ на файл.</p>
      <input type="file" multiple accept="audio/*,.flac,.opus,.m4a">
      <div><button class="btn primary" data-act="toast:Файлы поставлены в очередь импорта">Загрузить аудио</button></div>
    </div>
    <details open><summary>Список треков текстом</summary><div class="stack">
      <textarea placeholder="Bonobo — Kerala&#10;Four Tet — Angel Echoes"></textarea>
      <input type="text" placeholder="Название нового плейлиста (необязательно)">
      <div><button class="btn" data-act="simJobs">Импортировать и найти источники</button></div>
    </div></details>
    <details><summary>Пакет признаков (JSONL)</summary><div class="stack">
      <input type="file" accept=".jsonl">
      <div><button class="btn" data-act="toast:Признаки обновлены">Загрузить JSONL</button></div>
    </div></details>`,
  )
}

function openSourceStatusModal() {
  modal(
    'Очередь внешних источников',
    `<p class="mono">активных задач: ${state.sourceJobsLeft} · локальных: ${tracks.filter((t) => t.availability === 'device').length} · сервер: ${tracks.filter((t) => t.availability === 'server').length}</p>
    <div class="flat-list">
      <div class="flat-row"><span><b>Open Eye Signal</b> <span class="faint">· Jon Hopkins</span></span>${availIcon(tracks[5])}</div>
      <div class="flat-row"><span><b>Collider</b> <span class="faint">· Jon Hopkins</span></span>${availIcon(tracks[6])}</div>
      <div class="flat-row"><span><b>Two Thousand and Seventeen</b> <span class="faint">· Four Tet</span></span>${availIcon(tracks[9])}</div>
      <div class="flat-row"><span><b>Recovery</b> <span class="faint">· Rival Consoles</span></span>${availIcon(tracks[14])}</div>
    </div>`,
    state.sourceJobsLeft ? `<button class="btn danger" data-act="cancelJobs">Остановить</button>` : '',
  )
}

function openVideoModal(t) {
  state.playing = false
  draw()
  modal(
    t.title,
    `<div style="aspect-ratio:16/9;border-radius:14px;background:#090908;border:1px solid var(--line-strong);display:grid;place-items:center;color:var(--muted)"><span>YouTube · ${e(t.artist)} — ${e(t.title)}</span></div>
    <p>Видео воспроизводится в отдельном окне и не прерывает структуру очереди Flow.</p>`,
  )
}

function openLoginModal() {
  modal(
    'Сессия сервера',
    `<div class="stack" style="align-items:center;padding:8px 0">
      <div style="margin-bottom:6px">${brandMark()}</div>
      <label class="field" style="width:100%">Адрес или ключ доступа<input type="password" placeholder="••••••••"></label>
      <button class="btn primary" style="width:100%" data-act="close">Подключить</button>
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
      toast('Поиск во внешних источниках завершён')
    }
    draw()
  }, 1200)
}

function touchPlaylistRecent(pl) {
  if (!pl) return
  pl.recentOrder = ++state.recentClock
}

// =========================================================
// ACTION DISPATCHER
// =========================================================
function handleAction(raw) {
  const sep = raw.indexOf(':')
  const act = sep >= 0 ? raw.slice(0, sep) : raw
  const arg = sep >= 0 ? raw.slice(sep + 1) : ''

  switch (act) {
    case 'close':
      state.openMenuTrackId = null
      return sheet.close()
    case 'toast':
      return toast(arg)
    case 'go':
      state.page = arg
      if (sheet.open) sheet.close()
      window.scrollTo(0, 0)
      return draw()
    case 'goFlowPage':
      sheet.close()
      state.page = 'flow'
      window.scrollTo(0, 0)
      return draw()
    case 'railMode':
      state.railListMode = arg
      return draw()
    case 'togglePin': {
      const pl = state.playlists.find((p) => p.id === Number(arg))
      if (!pl) return
      pl.pinned = !pl.pinned
      toast(pl.pinned ? `«${pl.name}» закреплён` : `«${pl.name}» откреплён`)
      return draw()
    }
    case 'pinAlbum': {
      const al = getAlbums().find((a) => a.name === arg)
      if (!al) return
      const existing = state.playlists.find((p) => p.name === al.name)
      if (existing) {
        existing.pinned = !existing.pinned
        toast(existing.pinned ? `«${al.name}» закреплён` : `«${al.name}» откреплён`)
      } else {
        state.playlists.push({
          id: Date.now(),
          name: al.name,
          desc: `Альбом · ${al.artist} (${al.year})`,
          tone: 'sand',
          pinned: true,
          recentOrder: ++state.recentClock,
          ids: al.ids.slice(),
        })
        toast(`«${al.name}» добавлен в закреплённые`)
      }
      return draw()
    }
    case 'openLiked':
      if (sheet.open) sheet.close()
      state.detailView = { kind: 'liked' }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'openPlaylist': {
      if (sheet.open) sheet.close()
      const pl = state.playlists.find((p) => p.id === Number(arg))
      touchPlaylistRecent(pl)
      state.detailView = { kind: 'playlist', id: Number(arg) }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    }
    case 'openAlbum':
      if (sheet.open) sheet.close()
      if (state.page === 'search' && state.searchQuery.trim()) recordSearchTerm(state.searchQuery)
      state.detailView = { kind: 'album', name: arg }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'openArtist':
      if (sheet.open) sheet.close()
      if (state.page === 'search' && state.searchQuery.trim()) recordSearchTerm(state.searchQuery)
      state.detailView = { kind: 'artist', name: arg }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'playPlaylist':
    case 'shufflePlaylist': {
      const pl = state.playlists.find((p) => p.id === Number(arg))
      if (!pl) return
      touchPlaylistRecent(pl)
      return startQueueWithContext(pl.ids, pl.name, { kind: 'playlist', id: pl.id }, act === 'shufflePlaylist')
    }
    case 'playLiked':
    case 'shuffleLiked':
      return startQueueWithContext([...state.liked], 'Любимое', { kind: 'liked' }, act === 'shuffleLiked')
    case 'playAlbum':
    case 'shuffleAlbum': {
      const al = getAlbums().find((a) => a.name === arg)
      if (!al) return
      return startQueueWithContext(al.ids, al.name, { kind: 'album', name: al.name }, act === 'shuffleAlbum')
    }
    case 'playArtist':
    case 'shuffleArtist': {
      const ar = getArtists().find((a) => a.name === arg)
      if (!ar) return
      return startQueueWithContext(ar.ids, ar.name, { kind: 'artist', name: ar.name }, act === 'shuffleArtist')
    }
    case 'deletePlaylist': {
      const pl = state.playlists.find((p) => p.id === Number(arg))
      state.playlists = state.playlists.filter((p) => p.id !== Number(arg))
      state.page = 'library'
      state.libSection = 'playlists'
      toast(pl ? `Плейлист «${pl.name}» удалён` : 'Плейлист удалён')
      return draw()
    }
    case 'newPlaylist':
      return modal(
        'Новый плейлист',
        `<label class="field">Название<input id="plName" type="text" placeholder="Например: Ночной экспресс"></label>
         <label class="field">Описание<input id="plDesc" type="text" placeholder="Короткая заметка о настроении"></label>`,
        `<button class="btn ghost" data-act="close">Отмена</button><button class="btn primary" data-act="createPlaylist">Создать</button>`,
      )
    case 'createPlaylist': {
      const name = $('#plName')?.value.trim()
      const desc = $('#plDesc')?.value.trim() || 'Пользовательский плейлист'
      if (!name) return toast('Введи название плейлиста')
      const tones = ['sand', 'terra', 'smoke', 'slate']
      const newPl = {
        id: Date.now(),
        name,
        desc,
        tone: tones[state.playlists.length % tones.length],
        pinned: true,
        recentOrder: ++state.recentClock,
        ids: [currentTrack().id],
      }
      state.playlists.push(newPl)
      sheet.close()
      state.detailView = { kind: 'playlist', id: newPl.id }
      state.page = 'playlist'
      toast(`Создан плейлист «${name}»`)
      return draw()
    }
    case 'libSection':
      state.libSection = arg
      return draw()
    case 'libTrackFilter':
      state.libTrackFilter = arg
      return draw()
    case 'clearLibQuery':
      state.libQuery = ''
      return draw()
    case 'searchScope':
      state.searchScope = arg
      return draw()
    case 'applySearch':
      state.searchQuery = arg
      recordSearchTerm(arg)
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
    case 'dlTrack':
      return triggerDownloadToServer(Number(arg))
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
      if (state.page === 'search' && state.searchQuery.trim()) recordSearchTerm(state.searchQuery)
      if (sheet.open) sheet.close()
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
      toast('Похожих треков станет меньше')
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
      toast('Отметка об ИИ обновлена')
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
    case 'flowSource':
      state.source = arg
      if (arg === 'list' && state.playlists[0]) state.seed = String(state.playlists[0].id)
      else if (arg === 'artist') state.seed = currentTrack().artist
      else if (arg === 'track') state.seed = String(currentTrack().id)
      else state.seed = ''
      return draw()
    case 'setSeed':
      state.seed = arg
      return draw()
    case 'launchFlow':
    case 'launchFlowNow': {
      const m = modes[state.mode]
      let q = m.queue.slice()
      if (state.source === 'artist' && state.seed) {
        const artistIds = tracks.filter((t) => t.artist === state.seed && t.playable).map((t) => t.id)
        q = [...new Set([...artistIds, ...q])]
      } else if (state.source === 'list' && state.seed) {
        const pl = state.playlists.find((p) => p.id === Number(state.seed))
        if (pl) q = [...new Set([...pl.ids.filter((id) => byId(id).playable), ...q])]
      } else if (state.source === 'track' && state.seed) {
        const seedId = Number(state.seed)
        q = [seedId, ...q.filter((id) => id !== seedId)]
      }
      state.timeline = q
      state.currentIndex = 0
      const ctxLabel = state.mode === 'mix' ? 'Flow' : `Flow · ${m.name}`
      state.contextName = ctxLabel
      state.contextTarget = { kind: 'flow' }
      state.page = 'listen'
      window.scrollTo(0, 0)
      toast(`Запущен ${ctxLabel}`)
      return activateTrack(byId(q[0]), 0)
    }
    case 'flowFromPlaylist': {
      const pl = state.playlists.find((p) => p.id === Number(arg))
      if (!pl) return
      state.source = 'list'
      state.seed = String(pl.id)
      state.mode = 'mix'
      return handleAction('launchFlowNow')
    }
    case 'flowFromLiked':
      state.source = 'recent'
      state.mode = 'mix'
      return handleAction('launchFlowNow')
    case 'modeModal':
      return openModeModal()
    case 'setMode': {
      state.mode = arg
      const m = modes[arg]
      state.contextName = arg === 'mix' ? 'Flow' : m.name
      state.contextTarget = { kind: 'flow' }
      sheet.close()
      toast(`Режим: ${m.name}`)
      return draw()
    }
    case 'fromTrack':
      state.source = 'track'
      state.seed = arg
      if (sheet.open) sheet.close()
      state.contextName = `Flow · ${byId(arg).title}`
      state.contextTarget = { kind: 'flow' }
      state.page = 'listen'
      toast(`Flow по треку «${byId(arg).title}»`)
      return draw()
    case 'fromArtist': {
      state.source = 'artist'
      state.seed = arg
      if (sheet.open) sheet.close()
      const artistIds = tracks.filter((t) => t.artist === arg && t.playable).map((t) => t.id)
      const rest = modes[state.mode].queue.filter((id) => !artistIds.includes(id))
      state.timeline = [...artistIds, ...rest]
      state.currentIndex = 0
      state.contextName = `Flow · ${arg}`
      state.contextTarget = { kind: 'flow' }
      state.page = 'listen'
      window.scrollTo(0, 0)
      toast(`Flow по исполнителю ${arg}`)
      return activateTrack(byId(state.timeline[0]), 0)
    }
    case 'tuneModal':
      return openTuneModal()
    case 'resetTune':
      state.cfg.novelty = 0.42
      state.cfg.similarity = 0.71
      state.cfg.explore = 0.28
      state.cfg.recent = 0.35
      state.cfg.ai = 0.7
      toast('Параметры сброшены')
      return openTuneModal()
    case 'applyTune': {
      const sp = $('#spacingInp')
      if (sp) state.cfg.spacing = Math.max(0, Number(sp.value) || 0)
      sheet.close()
      toast('Параметры Flow применены')
      return draw()
    }
    case 'menu':
      return openTrackMenu(byId(arg))
    case 'why':
      return openWhyModal(byId(arg))
    case 'edit':
      return openEditModal(byId(arg))
    case 'saveEdit':
      sheet.close()
      return toast('Признаки трека сохранены')
    case 'addTo':
      return modal(
        'Добавить в плейлист',
        `<div class="choice-list">${state.playlists
          .map(
            (p) =>
              `<button class="choice" data-act="putIn:${p.id}:${arg}"><span class="choice-left"><span class="rail-pl-dot tone-${e(p.tone)}"></span><span>${e(p.name)}</span></span><span class="mono faint">${p.ids.length}</span></button>`,
          )
          .join('')}</div>`,
        `<button class="btn ghost" data-act="newPlaylist">Новый плейлист</button>`,
      )
    case 'putIn': {
      const [pid, tid] = arg.split(':').map(Number)
      const pl = state.playlists.find((p) => p.id === pid)
      if (pl && !pl.ids.includes(tid)) pl.ids.push(tid)
      sheet.close()
      toast(pl ? `Добавлено в «${pl.name}»` : 'Добавлено')
      return draw()
    }
    case 'ruleModal':
      return modal(
        'Правило для исполнителя',
        `<label class="field">Исполнитель<input id="ruleArtist" type="text" value="${e(arg)}" placeholder="Имя исполнителя"></label>`,
        `<button class="btn danger" data-act="addRule:block">Заблокировать</button><button class="btn primary" data-act="addRule:allow">В белый список</button>`,
      )
    case 'addRule': {
      const name = $('#ruleArtist')?.value.trim()
      if (!name) return toast('Введи имя исполнителя')
      state.rules[name] = arg
      sheet.close()
      toast('Правило сохранено')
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
    state.openMenuTrackId = null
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
    const flowLbl = $('#flow-lbl-' + k)
    if (flowLbl) flowLbl.textContent = state.cfg[k].toFixed(2)
  }
})

document.addEventListener('change', (ev) => {
  const perm = ev.target.dataset?.perm
  if (perm) {
    state.permissions[perm] = ev.target.checked
    toast('Настройки источников обновлены')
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
