const $ = (s) => document.querySelector(s)
const sheet = $('#sheet')
const toastEl = $('#toast')

const e = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  )

// Colon format for scrubber and tracklists (e.g. 3:57)
const fmtTime = (s) =>
  !Number.isFinite(s) ? '0:00' : Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0')
const fmtTotalDuration = (secs) => {
  const m = Math.round(secs / 60)
  if (m < 60) return `${m} мин`
  const h = Math.floor(m / 60)
  const rem = m % 60
  return rem ? `${h} ч ${rem} мин` : `${h} ч`
}
const pad2 = (n) => String(n).padStart(2, '0')
const coverStyle = (idx) => `--cx:${(idx % 3) * 50}%;--cy:${Math.floor(idx / 3) * 50}%`

// Extra Lucide-style 24x24 paths not present in ../icons.js
const extraIcons = {
  pin: '<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
  disc: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="2"/>',
}

const icon = (name, cls = '') =>
  `<svg class="i ${name} ${cls}" aria-hidden="true" viewBox="0 0 24 24">${icons[name] || extraIcons[name] || ''}</svg>`

function brandMark() {
  return `<span class="brand-mark" aria-label="F"><svg class="mark-svg" viewBox="0 0 64 56" fill="none" aria-hidden="true">
    <path d="M23.5 23.8C17.2 26.8 11.4 23.8 12.2 17.4C13.1 10.2 21.8 6.4 33.4 8.2C42.2 9.6 49.8 13.4 55.6 10.6C57.6 9.6 58.6 7.8 57.8 6.2" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/>
    <path d="M39.8 11.8C34.2 14.5 31.1 20.6 28.4 28.4C25.9 35.8 23.6 43.2 17.8 46.8C12.2 50.2 5.4 47.9 5.6 42.1C5.8 37.3 10.8 34.4 15.6 35.8C18.6 36.7 19.6 39.6 17.6 41.8" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"/>
    <path d="M37.4 13.4C33.8 17.6 31.3 23.4 29.1 29.8C27.2 35.4 25.1 40.9 21.6 44.5" stroke="currentColor" stroke-width="4.2" stroke-linecap="round"/>
    <path d="M18.8 30.8C22.4 26.2 28.4 25.4 34.4 27.1C38.8 28.3 43.2 27.6 45.4 23.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
  </svg></span>`
}

// 4 exact Track Availability States (15px crisp SVG):
// 1. device  -> white outline circle WITH checkmark (#f4f3ef)
// 2. server  -> white outline circle WITHOUT checkmark (#f4f3ef, identical size, stroke width & white color)
// 3. missing -> download arrow-down (clickable -> 1.2s spinner -> server)
// 4. failed  -> muted faded red x cross (#b55b5b, clickable -> retries download)
function availIcon(t, interactive = true) {
  const isDownloading = state.downloadingIds.has(t.id) || state.preparingId === t.id
  if (isDownloading) {
    return `<span class="avail loading" title="Загружается…"><svg viewBox="0 0 16 16" fill="none" class="spin"><circle cx="8" cy="8" r="5.75" stroke="currentColor" stroke-width="1.45" stroke-dasharray="22 14" stroke-linecap="round"/></svg></span>`
  }
  if (t.availability === 'device') {
    return `<span class="avail device" title="Скачан на устройстве"><svg viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="5.75" stroke="#f4f3ef" stroke-width="1.45"/><path d="M5.4 8.2L7.15 9.95L10.7 6.25" stroke="#f4f3ef" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`
  }
  if (t.availability === 'server') {
    return `<span class="avail server" title="Есть на сервере"><svg viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="5.75" stroke="#f4f3ef" stroke-width="1.45"/></svg></span>`
  }
  if (t.availability === 'failed') {
    const svg = `<svg viewBox="0 0 16 16" fill="none"><path d="M4.75 4.75L11.25 11.25M11.25 4.75L4.75 11.25" stroke="#b55b5b" stroke-width="1.55" stroke-linecap="round"/></svg>`
    if (interactive && t.id >= 0) {
      return `<button class="avail failed" data-act="fetch:${t.id}" title="Ошибка загрузки — повторить" aria-label="Повторить загрузку">${svg}</button>`
    }
    return `<span class="avail failed" title="Ошибка загрузки">${svg}</span>`
  }
  // missing
  const dlSvg = `<svg viewBox="0 0 16 16" fill="none"><path d="M8 2.75V10.75M4.75 7.75L8 11L11.25 7.75M3.25 13.25H12.75" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`
  if (interactive && t.id >= 0) {
    return `<button class="avail missing" data-act="fetch:${t.id}" title="Не скачан — скачать на сервер" aria-label="Скачать трек">${dlSvg}</button>`
  }
  return `<span class="avail missing" title="Не скачан">${dlSvg}</span>`
}

// Demo Tracks covering ALL 4 availability states + 1 track with cover: null
const tracks = [
  {
    id: 0,
    title: 'Kerala',
    artist: 'Bonobo',
    album: 'Migration',
    albumId: 'alb-migration',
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
    title: 'Angel Echoes',
    artist: 'Four Tet',
    album: 'There Is Love in You',
    albumId: 'alb-love',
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
    id: 2,
    title: 'A Walk',
    artist: 'Tycho',
    album: 'Dive',
    albumId: 'alb-dive',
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
    id: 3,
    title: 'Open Eye Signal',
    artist: 'Jon Hopkins',
    album: 'Immunity',
    albumId: 'alb-immunity',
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
    id: 4,
    title: 'Looped',
    artist: 'Kiasmos',
    album: 'Kiasmos',
    albumId: 'alb-kiasmos',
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
    id: 5,
    title: 'Two Thousand and Seventeen',
    artist: 'Four Tet',
    album: 'New Energy',
    albumId: 'alb-energy',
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
    id: 6,
    title: 'Bambro Koyo Ganda',
    artist: 'Bonobo',
    album: 'Migration',
    albumId: 'alb-migration',
    duration: 303,
    cover: 0,
    playable: true,
    availability: 'device',
    year: 2017,
    genre: 'Electronic',
    language: 'Арабский',
    energy: 0.78,
    valence: 0.54,
    ai: 0.02,
    why: {
      score: 0.82,
      affinity: 0.79,
      fresh: false,
      features: { taste: 0.86, sound: 0.79, lists: 0.72 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14 },
    },
  },
  {
    id: 7,
    title: 'Loud Places',
    artist: 'Jamie xx',
    album: 'In Colour',
    albumId: 'alb-colour',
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
    id: 8,
    title: 'Archangel',
    artist: 'Burial',
    album: 'Untrue',
    albumId: 'alb-untrue',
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
    albumId: 'alb-sessions',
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
    id: 10,
    title: 'Emerald Rush',
    artist: 'Jon Hopkins',
    album: 'Singularity',
    albumId: 'alb-singularity',
    duration: 336,
    cover: 6,
    playable: true,
    availability: 'failed',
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
  {
    id: 11,
    title: 'Outlier',
    artist: 'Bonobo',
    album: 'Migration',
    albumId: 'alb-migration',
    duration: 474,
    cover: 0,
    playable: true,
    availability: 'failed',
    year: 2017,
    genre: 'Electronic',
    language: 'Инструментал',
    energy: 0.74,
    valence: 0.46,
    ai: 0.01,
    why: {
      score: 0.85,
      affinity: 0.81,
      fresh: false,
      features: { taste: 0.89, sound: 0.85, lists: 0.76 },
      weights: { taste: 0.36, sound: 0.28, lists: 0.14 },
    },
  },
  {
    id: 12,
    title: 'Sing',
    artist: 'Four Tet',
    album: 'There Is Love in You',
    albumId: 'alb-love',
    duration: 411,
    cover: 1,
    playable: true,
    availability: 'missing',
    year: 2010,
    genre: 'IDM',
    language: 'Инструментал',
    energy: 0.69,
    valence: 0.61,
    ai: 0.01,
    why: {
      score: 0.79,
      affinity: 0.75,
      fresh: true,
      features: { taste: 0.81, sound: 0.82, related: 0.73 },
      weights: { taste: 0.36, sound: 0.28, related: 0.16 },
    },
  },
  {
    id: 13,
    title: 'Dive',
    artist: 'Tycho',
    album: 'Dive',
    albumId: 'alb-dive',
    duration: 499,
    cover: 2,
    playable: true,
    availability: 'device',
    year: 2011,
    genre: 'Ambient',
    language: 'Инструментал',
    energy: 0.52,
    valence: 0.65,
    ai: 0.01,
    why: {
      score: 0.84,
      affinity: 0.82,
      fresh: false,
      features: { taste: 0.9, sound: 0.86, session: 0.79 },
      weights: { taste: 0.36, sound: 0.28, session: 0.12 },
    },
  },
]

const albums = [
  {
    id: 'alb-migration',
    title: 'Migration',
    artist: 'Bonobo',
    year: 2017,
    cover: 0,
    desc: 'Кинематографичная электроника о движении, пространствах и поиске дома между континентами.',
    ids: [0, 6, 11],
  },
  {
    id: 'alb-love',
    title: 'There Is Love in You',
    artist: 'Four Tet',
    year: 2010,
    cover: 1,
    desc: 'Тёплый, тактильный хаус и хрупкие вокальные петли, собранные с ювелирной точностью.',
    ids: [1, 12],
  },
  {
    id: 'alb-dive',
    title: 'Dive',
    artist: 'Tycho',
    year: 2011,
    cover: 2,
    desc: 'Аналоговый эмбиент с выцветшими синтезаторами и ощущением бесконечного рассвета.',
    ids: [2, 13],
  },
  {
    id: 'alb-immunity',
    title: 'Immunity',
    artist: 'Jon Hopkins',
    year: 2013,
    cover: 3,
    desc: 'Напряжённый ночной техно-маршрут от индустриального импульса к тихой фортепианной разрядке.',
    ids: [3],
  },
  {
    id: 'alb-kiasmos',
    title: 'Kiasmos',
    artist: 'Kiasmos',
    year: 2014,
    cover: 4,
    desc: 'Исландский минимал-техно, в котором струнные и акустика дышат рядом с прямой бочкой.',
    ids: [4],
  },
  {
    id: 'alb-energy',
    title: 'New Energy',
    artist: 'Four Tet',
    year: 2017,
    cover: 5,
    desc: 'Спокойная фолктроника и камерные ритмы, перетекающие из медитации в клубный грув.',
    ids: [5],
  },
  {
    id: 'alb-singularity',
    title: 'Singularity',
    artist: 'Jon Hopkins',
    year: 2018,
    cover: 6,
    desc: 'Масштабный звуковой цикл от плотной сингулярности к невесомому эмбиенту.',
    ids: [10],
  },
  {
    id: 'alb-colour',
    title: 'In Colour',
    artist: 'Jamie xx',
    year: 2015,
    cover: 7,
    desc: 'Поздний лондонский UK garage и ностальгия по танцполам в яркой палитре сэмплов.',
    ids: [7],
  },
  {
    id: 'alb-untrue',
    title: 'Untrue',
    artist: 'Burial',
    year: 2007,
    cover: 8,
    desc: 'Виниловый треск, дождь на стекле ночного автобуса и призрачный соул-вокал.',
    ids: [8],
  },
  {
    id: 'alb-sessions',
    title: 'Unreleased Sessions',
    artist: 'Kavinsky',
    year: 2010,
    cover: null,
    desc: 'Архивные кассетные дубли и ранние синтвейв-эскизы без официальной обложки.',
    ids: [9],
  },
]

const modes = {
  mix: ['Flow', 'Любимое и новое в твоём вкусе', 'audio-lines'],
  new: ['Открытия', 'Только незнакомая музыка рядом с твоим вкусом', 'compass'],
  forgotten: ['Забытое', 'Из старых лайков, которые давно не звучали', 'history'],
  venture: ['Эксперимент', 'Смелее привычных артистов, эпох и жанров', 'orbit'],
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

const trackFilterTabs = {
  '': 'Все',
  device: 'На устройстве',
  server: 'На сервере',
  missing: 'Не скачаны',
  failed: 'Ошибка',
  liked: 'Любимое',
}

const initialPage = new URLSearchParams(location.search).get('page')
const validPages = new Set(['listen', 'flow', 'library', 'playlist', 'search', 'history', 'settings'])

const state = {
  page: validPages.has(initialPage) ? initialPage : 'listen',
  mode: 'mix',
  source: 'all',
  seed: '',
  context: { type: 'flow', name: 'Flow', id: null },
  timeline: [7, 6, 8, 0, 1, 2, 3, 4, 10, 5, 9, 11],
  currentIndex: 3,
  seconds: 86,
  playing: true,
  preparingId: null,
  downloadingIds: new Set(),
  liked: new Set([0, 2, 6, 8]),
  likedCollections: new Set(['pl:1', 'alb:alb-migration']),
  reported: new Set(),
  railPlaylistMode: 'pinned', // 'pinned' | 'recent'
  playlists: [
    {
      id: 1,
      name: 'В дороге',
      desc: 'Ровный ночной пульс для трассы, поезда и длинных перегонов.',
      cover: 2,
      pinned: true,
      recentOrder: 1,
      ids: [2, 0, 5, 4, 13, 11],
    },
    {
      id: 2,
      name: 'После полуночи',
      desc: 'Глубокий бас, дождливый город и приглушённый свет.',
      cover: 8,
      pinned: true,
      recentOrder: 2,
      ids: [8, 7, 3, 9, 10],
    },
    {
      id: 3,
      name: 'Для работы',
      desc: 'Собранный инструментальный фокус без лишнего вокала.',
      cover: 1,
      pinned: false,
      recentOrder: 3,
      ids: [1, 4, 6, 2, 12],
    },
    {
      id: 4,
      name: 'Ночные текстуры',
      desc: 'Минимал и тёплый аналоговый эмбиент для позднего часа.',
      cover: 4,
      pinned: false,
      recentOrder: 4,
      ids: [4, 3, 10, 8, 0],
    },
  ],
  // Active playlist / album detail page target
  collectionView: { kind: 'playlist', id: 1 }, // kind: 'playlist' | 'album' | 'likes'
  // Library view switcher: 'albums' | 'artists' | 'playlists' | 'tracks'
  libSection: 'albums',
  libFilter: '',
  libQuery: '',
  // Search page state
  searchQuery: '',
  searchScope: 'local', // 'local' | 'external'
  searchHistory: ['Bonobo', 'Migration', 'Jon Hopkins', 'Burial Untrue', 'Four Tet'],
  // History page state
  historyFilter: 'all', // 'all' | 'finish' | 'like' | 'skip'
  historyLog: [
    { id: 0, day: 'Сегодня', time: '19:18', status: 'finish' },
    { id: 8, day: 'Сегодня', time: '19:13', status: 'finish' },
    { id: 6, day: 'Сегодня', time: '19:08', status: 'like' },
    { id: 10, day: 'Сегодня', time: '18:59', status: 'skip' },
    { id: 7, day: 'Сегодня', time: '18:54', status: 'finish' },
    { id: 2, day: 'Вчера', time: '23:41', status: 'like' },
    { id: 4, day: 'Вчера', time: '23:32', status: 'finish' },
    { id: 5, day: 'Вчера', time: '23:27', status: 'skip' },
    { id: 1, day: 'Вчера', time: '22:15', status: 'finish' },
    { id: 9, day: 'На этой неделе', time: '27 дек', status: 'finish' },
    { id: 11, day: 'На этой неделе', time: '26 дек', status: 'finish' },
  ],
  // Settings sub-tab: 'general' | 'sources' | 'analytics'
  settingsTab: 'general',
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
    'Synthetic Loops AI': 'block',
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
const getAlbum = (id) => albums.find((a) => a.id === id)
const getPlaylist = (id) => state.playlists.find((p) => p.id === Number(id))

let toastTimer, prepareTimer, jobTimer
const dlTimers = new Map()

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
        loading ? 'loader' : current && state.playing ? 'audio-lines' : 'play',
        loading ? 'spin' : '',
      )}</span>`
    : ''
  return `<span class="${cls}" style="${style}">${t.cover === null ? icon('music-2') : ''}${overlay}</span>`
}

function renderArtworkSquare(coverIdx, fallbackTrackIds = []) {
  if (coverIdx !== null && coverIdx !== undefined) {
    return `<div class="editorial-cover-single" style="${coverStyle(coverIdx)}"></div>`
  }
  const covers = fallbackTrackIds
    .map((id) => byId(id).cover)
    .filter((c) => c !== null && c !== undefined)
  if (covers.length >= 4) {
    return `<div class="editorial-cover-mosaic">${covers
      .slice(0, 4)
      .map((c) => `<span style="${coverStyle(c)}"></span>`)
      .join('')}</div>`
  }
  if (covers.length > 0) {
    return `<div class="editorial-cover-single" style="${coverStyle(covers[0])}"></div>`
  }
  return `<div class="editorial-cover-fallback">${brandMark()}</div>`
}

function sourceLabel() {
  if (state.source === 'list') return getPlaylist(state.seed)?.name || state.playlists[0]?.name || 'Плейлист'
  if (state.source === 'track') return byId(state.seed).title
  if (state.source === 'artist') return state.seed || currentTrack().artist
  return sourcesMap[state.source] || 'Вся коллекция'
}

// Simulate 1.2s download for missing / failed track -> switches to 'server'
function startTrackDownload(id) {
  const t = byId(id)
  if (!t || state.downloadingIds.has(t.id)) return
  const wasFailed = t.availability === 'failed'
  state.downloadingIds.add(t.id)
  draw()
  toast(wasFailed ? `Повторяю загрузку «${t.title}»…` : `Скачиваю «${t.title}» на сервер…`)
  clearTimeout(dlTimers.get(t.id))
  const timer = setTimeout(() => {
    state.downloadingIds.delete(t.id)
    t.availability = 'server'
    dlTimers.delete(t.id)
    draw()
    toast(`Доступно на сервере: ${t.title}`)
  }, 1200)
  dlTimers.set(t.id, timer)
}

// --- Sidebar (Clean Search button, Pinned / Recent playlist toggle) ---
function renderSidebar() {
  const navHtml = navItems
    .map(
      ([key, ic, label]) =>
        `<button class="rail-btn ${state.page === key ? 'selected' : ''}" data-act="go:${key}" aria-label="${label}" title="${label}">${icon(ic)}<span>${label}</span></button>`,
    )
    .join('')

  const mobileSearchNav = `<button class="rail-btn mobile-only-nav ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск" title="Поиск">${icon('search')}<span>Поиск</span></button>`

  const shownPlaylists =
    state.railPlaylistMode === 'pinned'
      ? state.playlists.filter((p) => p.pinned)
      : state.playlists.slice().sort((a, b) => a.recentOrder - b.recentOrder)

  const isLikesOpen = state.page === 'playlist' && state.collectionView.kind === 'likes'
  const playlistsHtml =
    `<button class="rail-btn ${isLikesOpen ? 'selected' : ''}" data-act="openLikes">${icon('heart')}<span>Любимое</span><span class="rail-count">${state.liked.size}</span></button>` +
    (shownPlaylists.length
      ? shownPlaylists
          .map((p) => {
            const active =
              state.page === 'playlist' &&
              state.collectionView.kind === 'playlist' &&
              state.collectionView.id === p.id
            return `<button class="rail-btn ${active ? 'selected' : ''}" data-act="openPlaylist:${p.id}">${icon('list-music')}<span class="ellipsis">${e(p.name)}</span><span class="rail-count">${p.ids.length}</span></button>`
          })
          .join('')
      : `<div class="rail-empty-note">Нет закреплённых</div>`)

  return `<aside class="rail">
    <div class="rail-head">
      <button class="rail-brand-btn" data-act="go:listen" aria-label="На главную">${brandMark()}</button>
    </div>
    <button class="rail-search ${state.page === 'search' ? 'selected' : ''}" data-act="go:search" aria-label="Поиск">${icon('search')}<span>Поиск</span></button>
    <nav class="rail-nav" aria-label="Основная навигация">${navHtml}${mobileSearchNav}</nav>
    <div class="rail-playlists">
      <div class="rail-section-head">
        <div class="rail-pl-toggle" role="tablist" aria-label="Плейлисты">
          <button class="${state.railPlaylistMode === 'pinned' ? 'on' : ''}" data-act="railPlMode:pinned">Закреплённые</button>
          <button class="${state.railPlaylistMode === 'recent' ? 'on' : ''}" data-act="railPlMode:recent">Недавние</button>
        </div>
        <button class="icon-btn" data-act="newPlaylist" aria-label="Новый плейлист" title="Новый плейлист">${icon('plus')}</button>
      </div>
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
    <button class="rail-brand-btn" data-act="go:listen" aria-label="Слушать">${brandMark()}</button>
    <div class="flex">
      <button class="icon-btn" data-act="import" aria-label="Добавить музыку">${icon('plus')}</button>
      <button class="icon-btn" data-act="go:settings" aria-label="Настройки">${icon('settings')}</button>
    </div>
  </div>`
}

function renderSourceBanner() {
  if (!state.sourceJobsLeft) return ''
  return `<button class="source-banner" data-act="sourceStatus">${icon('loader', 'spin')}<span>поиск в источниках · осталось ${state.sourceJobsLeft}</span></button>`
}

function renderTableHead(opts = {}) {
  const { showNum = true, showAlbum = true } = opts
  return `<div class="track-table-head">
    <div class="th-title">
      ${showNum ? '<span class="th-num">#</span>' : ''}
      <span>Трек</span>
    </div>
    ${showAlbum ? '<span class="th-album">Альбом</span>' : ''}
    <span class="th-avail" aria-hidden="true"></span>
    <span class="th-time" aria-label="Длительность">${icon('clock-3')}</span>
    <span class="th-acts" aria-hidden="true"></span>
  </div>`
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
    collectionContext = null,
  } = opts
  const isLoading = t.id === state.preparingId || state.downloadingIds.has(t.id)
  const liked = state.liked.has(t.id)
  const pickAct =
    timelineIdx !== null
      ? `pickAt:${timelineIdx}`
      : collectionContext
        ? `pickInContext:${collectionContext.kind}:${collectionContext.id}:${t.id}`
        : `pick:${t.id}`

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
    ${showAlbum ? `<button class="row-album-btn" data-act="openAlbum:${e(t.albumId)}">${e(t.album)}</button>` : ''}
    ${when ? `<span class="row-when">${e(when)}</span>` : ''}
    ${availIcon(t, true)}
    <time class="row-time">${fmtTime(t.duration)}</time>
    ${
      showActions
        ? `<div class="row-acts"><button class="icon-btn ${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button><button class="icon-btn" data-act="menu:${t.id}" aria-label="Ещё">${icon('ellipsis')}</button></div>`
        : ''
    }
  </div>`
}

// --- Screen 1: Слушать (01 Кадр Hero + Unified Queue Timeline) ---
function renderHero() {
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.preparingId === t.id || state.downloadingIds.has(t.id)
  const isFlow = state.context.type === 'flow'
  const ctxName = isFlow ? modes[state.mode][0] : state.context.name

  const artHtml =
    t.cover !== null
      ? `<div class="hero-img-blur" style="${coverStyle(t.cover)}"></div><div class="hero-img" style="${coverStyle(t.cover)}"></div>`
      : `<div class="hero-fallback">${brandMark()}</div>`

  const contextAct = isFlow
    ? 'modeModal'
    : state.context.type === 'playlist'
      ? `openPlaylist:${state.context.id}`
      : state.context.type === 'album'
        ? `openAlbum:${state.context.id}`
        : state.context.type === 'likes'
          ? 'openLikes'
          : 'go:library'

  return `<section class="hero-stage">
    ${renderMobileHeader(true)}
    <div class="hero-art">${artHtml}</div>
    <div class="hero-col">
      <div class="station-line">
        <button class="context-btn ${state.playing && !isPrep ? 'is-playing' : ''}" data-act="${contextAct}">
          <span class="live-dot"></span>
          <span>${e(ctxName)}</span>
          ${isFlow ? icon('chevron-down') : ''}
        </button>
        <span class="station-sep"></span>
        ${
          isFlow
            ? `<button class="source-chip" data-act="sourceModal">${e(sourceLabel())}</button>
               <button class="tune-btn" data-act="tuneModal" aria-label="Параметры Flow" title="Параметры Flow">${icon('sliders-horizontal')}</button>`
            : `<span class="kicker">${state.context.type === 'album' ? 'Альбом' : state.context.type === 'playlist' ? 'Плейлист' : 'Коллекция'}</span>
               <button class="source-chip" data-act="go:flow">К Flow</button>`
        }
      </div>
      <div class="hero-now" style="--length:${t.title.length}">
        <h1>${e(t.title)}</h1>
        <div class="hero-artist-row">
          <p>${e(t.artist)}</p>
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
        ${availIcon(t, true)}
        <button class="subtle" data-act="less:${t.id}" aria-label="Не нравится" title="Не нравится">${icon('heart-off')}</button>
        <button class="solid" data-act="prev" aria-label="Предыдущий">${icon('skip-back')}</button>
        <button class="solid main-play" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">${icon(isPrep ? 'loader' : state.playing ? 'pause' : 'play', isPrep ? 'spin' : '')}</button>
        <button class="solid" data-act="next" aria-label="Следующий">${icon('skip-forward')}</button>
        <button class="${liked ? 'liked' : ''}" data-act="like:${t.id}" aria-label="${liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button>
        <button class="subtle" data-act="menu:${t.id}" aria-label="Ещё" title="Ещё">${icon('ellipsis')}</button>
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
            : `<div class="empty-clean"><span class="kicker">Очередь</span><h3>Здесь пока тихо</h3><p>Запусти Flow или выбери альбом в коллекции.</p><button class="btn primary" data-act="launchFlow">Запустить Flow</button></div>`
        }
      </div>
    </section>`
}

function renderTopbar(root, current = '', rightHtml = '', backAct = '') {
  return `${renderMobileHeader(false)}
    <div class="topbar">
      <div class="crumb">
        ${backAct ? `<button class="crumb-back" data-act="${backAct}" aria-label="Назад">${icon('chevron-left')}</button>` : ''}
        <span class="root">${e(root)}</span>
        ${current ? `<span class="sep">/</span><strong class="ellipsis">${e(current)}</strong>` : ''}
      </div>
      <div class="flex">${rightHtml}</div>
    </div>`
}

// --- Screen 2: Dedicated Flow Page ---
function renderFlowPage() {
  const [modeName, modeDesc] = modes[state.mode]
  const quickSliders = ['novelty', 'similarity', 'explore', 'recent']

  return `${renderTopbar(
    'Flow',
    modeName,
    `<button class="btn ghost" data-act="tuneModal">${icon('sliders-horizontal')}<span>Все параметры</span></button>`,
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="flow-hero">
      <div>
        <span class="kicker dot">Бесконечный поток</span>
        <h1>Настрой Flow</h1>
        <p>${e(modeDesc)}. Источник: <b style="color:var(--ink)">${e(sourceLabel())}</b>.</p>
      </div>
      <button class="flow-launch-btn" data-act="launchFlow">
        ${icon('play')}
        <span>Запустить ${e(modeName)}</span>
      </button>
    </div>

    <div class="section-block">
      <div class="section-head"><strong>Режим Flow</strong><span class="kicker">4 пресета</span></div>
      <div class="flow-modes">
        ${Object.entries(modes)
          .map(
            ([k, [name, desc, ic]]) => `<button class="flow-mode-card ${state.mode === k ? 'on' : ''}" data-act="flowMode:${k}">
              <div class="mode-top">${icon(ic)}<span class="mode-dot"></span></div>
              <div><b>${e(name)}</b><small>${e(desc)}</small></div>
            </button>`,
          )
          .join('')}
      </div>
    </div>

    <div class="flow-grid">
      <div>
        <div class="flow-section-head">
          <strong>Источник подбора</strong>
          <span class="kicker">${e(sourceLabel())}</span>
        </div>
        <div class="source-list">
          ${Object.entries(sourcesMap)
            .map(([k, name]) => {
              const ic = k === 'list' ? 'list-music' : k === 'artist' ? 'mic' : k === 'track' ? 'music-2' : 'layers'
              const sub =
                k === 'list'
                  ? state.playlists[0]?.name || ''
                  : k === 'artist'
                    ? state.seed && state.source === 'artist'
                      ? state.seed
                      : currentTrack().artist
                    : k === 'track'
                      ? currentTrack().title
                      : ''
              return `<button class="source-opt ${state.source === k ? 'on' : ''}" data-act="flowSource:${k}">
                <span class="flex">${icon(ic)}<span>${e(name)}${sub ? ` <span class="faint">· ${e(sub)}</span>` : ''}</span></span>
                ${state.source === k ? icon('check') : ''}
              </button>`
            })
            .join('')}
        </div>
      </div>

      <div>
        <div class="flow-section-head">
          <strong>Баланс подбора</strong>
          <button class="link-act" data-act="tuneModal">Тонкая настройка ${icon('arrow-right')}</button>
        </div>
        <div class="slider-stack">
          ${quickSliders
            .map(
              (k) => `<label class="slider-row">
                <div class="spread"><span>${scaleLabels[k]}</span><span class="mono muted" id="lbl-${k}">${Number(state.cfg[k]).toFixed(2)}</span></div>
                <input type="range" min="0" max="1" step="0.01" value="${state.cfg[k]}" data-cfg="${k}">
              </label>`,
            )
            .join('')}
        </div>
      </div>
    </div>
  </div>`
}

// --- Screen 3: Коллекция (Альбомы / Исполнители / Плейлисты / Треки) ---
function filteredLibraryTracks() {
  let list = tracks.slice()
  if (state.libFilter === 'device') list = list.filter((t) => t.availability === 'device')
  else if (state.libFilter === 'server') list = list.filter((t) => t.availability === 'server')
  else if (state.libFilter === 'missing') list = list.filter((t) => t.availability === 'missing')
  else if (state.libFilter === 'failed') list = list.filter((t) => t.availability === 'failed')
  else if (state.libFilter === 'liked') list = list.filter((t) => state.liked.has(t.id))

  const q = state.libQuery.trim().toLowerCase()
  if (q) list = list.filter((t) => `${t.title} ${t.artist} ${t.album}`.toLowerCase().includes(q))
  return list
}

function libTrackCount(key) {
  if (key === '') return tracks.length
  if (key === 'device') return tracks.filter((t) => t.availability === 'device').length
  if (key === 'server') return tracks.filter((t) => t.availability === 'server').length
  if (key === 'missing') return tracks.filter((t) => t.availability === 'missing').length
  if (key === 'failed') return tracks.filter((t) => t.availability === 'failed').length
  if (key === 'liked') return state.liked.size
  return 0
}

function renderAlbumTile(alb) {
  const artHtml =
    alb.cover !== null
      ? `<div class="tile-art-single" style="${coverStyle(alb.cover)}"></div>`
      : `<div class="editorial-cover-fallback">${brandMark()}</div>`
  return `<button class="tile-card" data-act="openAlbum:${e(alb.id)}">
    <div class="tile-art">
      ${artHtml}
      <span class="tile-play-badge">${icon('play')}</span>
    </div>
    <div class="tile-meta">
      <b>${e(alb.title)}</b>
      <small>${e(alb.artist)} · ${alb.year}</small>
    </div>
  </button>`
}

function renderPlaylistTile(pl) {
  return `<button class="tile-card" data-act="openPlaylist:${pl.id}">
    <div class="tile-art">
      ${renderArtworkSquare(pl.cover, pl.ids)}
      ${pl.pinned ? `<span class="tile-pin-dot" title="Закреплён в меню">${icon('pin')}</span>` : ''}
      <span class="tile-play-badge">${icon('play')}</span>
    </div>
    <div class="tile-meta">
      <b>${e(pl.name)}</b>
      <small>${pl.ids.length} треков${pl.pinned ? ' · закреплён' : ''}</small>
    </div>
  </button>`
}

function getArtistsSummary() {
  const map = new Map()
  tracks.forEach((t) => {
    if (!map.has(t.artist)) {
      map.set(t.artist, { name: t.artist, cover: t.cover, tracks: [], albums: new Set() })
    }
    const item = map.get(t.artist)
    item.tracks.push(t)
    item.albums.add(t.album)
    if (item.cover === null && t.cover !== null) item.cover = t.cover
  })
  return [...map.values()]
}

function renderLibrary() {
  const q = state.libQuery.trim().toLowerCase()
  const sections = {
    albums: ['Альбомы', albums.length],
    artists: ['Исполнители', getArtistsSummary().length],
    playlists: ['Плейлисты', state.playlists.length + 1],
    tracks: ['Треки', tracks.length],
  }

  let bodyHtml = ''
  if (state.libSection === 'albums') {
    const list = q
      ? albums.filter((a) => `${a.title} ${a.artist} ${a.year}`.toLowerCase().includes(q))
      : albums
    bodyHtml = list.length
      ? `<div class="tile-grid">${list.map(renderAlbumTile).join('')}</div>`
      : `<div class="empty-clean"><h3>Альбомы не найдены</h3><p>Попробуй другой запрос.</p></div>`
  } else if (state.libSection === 'artists') {
    const list = getArtistsSummary().filter((a) => !q || a.name.toLowerCase().includes(q))
    bodyHtml = list.length
      ? `<div class="artist-list">${list
          .map(
            (a) => `<div class="artist-row">
              <div class="artist-avatar ${a.cover === null ? 'no-cover' : ''}" style="${a.cover !== null ? coverStyle(a.cover) : ''}">${a.cover === null ? icon('mic') : ''}</div>
              <div class="grow">
                <b style="font-size:14.5px;font-weight:620">${e(a.name)}</b>
                <small style="display:block;margin-top:2px">${a.albums.size} альб. · ${a.tracks.length} треков</small>
              </div>
              <button class="btn ghost" data-act="fromArtist:${e(a.name)}">${icon('compass')}<span>Flow</span></button>
              <button class="btn" data-act="filterArtist:${e(a.name)}">Треки</button>
            </div>`,
          )
          .join('')}</div>`
      : `<div class="empty-clean"><h3>Исполнители не найдены</h3></div>`
  } else if (state.libSection === 'playlists') {
    const list = q
      ? state.playlists.filter((p) => p.name.toLowerCase().includes(q))
      : state.playlists
    const likesTile = !q || 'любимое'.includes(q)
      ? `<button class="tile-card" data-act="openLikes">
          <div class="tile-art">
            ${renderArtworkSquare(null, [...state.liked])}
            <span class="tile-play-badge">${icon('play')}</span>
          </div>
          <div class="tile-meta">
            <b>Любимое</b>
            <small>${state.liked.size} треков</small>
          </div>
        </button>`
      : ''
    bodyHtml = `<div class="tile-grid">${likesTile}${list.map(renderPlaylistTile).join('')}</div>`
  } else {
    const items = filteredLibraryTracks()
    bodyHtml = `<div class="stack" style="gap:18px">
      <div class="spread" style="flex-wrap:wrap;gap:14px">
        <div class="sub-strip" role="tablist">
          ${Object.entries(trackFilterTabs)
            .map(
              ([k, label]) =>
                `<button class="${state.libFilter === k ? 'on' : ''}" data-act="libFilter:${k}">${label}<sup>${libTrackCount(k)}</sup></button>`,
            )
            .join('')}
        </div>
        <div class="legend">
          <span>${availIcon({ id: -1, availability: 'device' }, false)} устройство</span>
          <span>${availIcon({ id: -2, availability: 'server' }, false)} сервер</span>
          <span>${availIcon({ id: -3, availability: 'missing' }, false)} не скачан</span>
          <span>${availIcon({ id: -4, availability: 'failed' }, false)} ошибка</span>
        </div>
      </div>
      <div>
        ${renderTableHead()}
        <div class="track-list" id="libResults">
          ${
            items.length
              ? items
                  .map((t, i) =>
                    renderRow(t, i, {
                      isCurrent: currentTrack().id === t.id,
                    }),
                  )
                  .join('')
              : `<div class="empty-clean"><h3>Здесь пусто</h3><p>Измени фильтр или добавь музыку в коллекцию.</p><button class="btn" data-act="import">Добавить музыку</button></div>`
          }
        </div>
      </div>
    </div>`
  }

  return `${renderTopbar(
    'Коллекция',
    sections[state.libSection][0],
    `<button class="btn ghost" data-act="newPlaylist">${icon('plus')}<span>Плейлист</span></button><button class="btn primary" data-act="import">${icon('plus')}<span>Добавить</span></button>`,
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

    <div class="filter-strip" role="tablist">
      ${Object.entries(sections)
        .map(
          ([k, [label, cnt]]) =>
            `<button class="${state.libSection === k ? 'on' : ''}" data-act="libSection:${k}">${label}<sup>${cnt}</sup></button>`,
        )
        .join('')}
    </div>

    <div id="libSectionBody">${bodyHtml}</div>
  </div>`
}

// --- Screen 4: Editorial Playlist / Album Page (Playcloud / The Weeknd inspired) ---
function renderPlaylistPage() {
  const { kind, id } = state.collectionView
  let title = ''
  let kicker = ''
  let desc = ''
  let metaOwner = ''
  let cover = null
  let trackIds = []
  let isPlaylist = false
  let isPinned = false
  let colKey = ''

  if (kind === 'album') {
    const alb = getAlbum(id) || albums[0]
    kicker = 'Альбом'
    title = alb.title
    desc = alb.desc
    metaOwner = `${alb.artist} · ${alb.year}`
    cover = alb.cover
    trackIds = alb.ids
    colKey = `alb:${alb.id}`
  } else if (kind === 'likes') {
    kicker = 'Плейлист'
    title = 'Любимое'
    desc = 'Отмеченные треки, на которые опирается твой личный вкус и подбор Flow.'
    metaOwner = 'Личная коллекция'
    cover = null
    trackIds = [...state.liked]
    colKey = 'likes'
  } else {
    const pl = getPlaylist(id) || state.playlists[0]
    kicker = 'Плейлист'
    title = pl.name
    desc = pl.desc || 'Пользовательский плейлист.'
    metaOwner = 'Плейлист'
    cover = pl.cover
    trackIds = pl.ids
    isPlaylist = true
    isPinned = pl.pinned
    colKey = `pl:${pl.id}`
  }

  const list = trackIds.map(byId)
  const totalSec = list.reduce((acc, t) => acc + t.duration, 0)
  const isFav = state.likedCollections.has(colKey)
  const isThisContextActive =
    (kind === 'album' && state.context.type === 'album' && state.context.id === id) ||
    (kind === 'playlist' && state.context.type === 'playlist' && state.context.id === Number(id)) ||
    (kind === 'likes' && state.context.type === 'likes')

  return `${renderTopbar(
    'Коллекция',
    title,
    isPlaylist
      ? `<button class="btn ghost" data-act="deletePlaylist:${id}">${icon('trash-2')}<span>Удалить</span></button>`
      : '',
    'go:library',
  )}
  ${renderSourceBanner()}
  <div class="page-body">
    <section class="editorial-hero">
      <div class="editorial-hero-info">
        <span class="kicker">${e(kicker)}</span>
        <h1>${e(title)}</h1>
        <p class="editorial-desc">${e(desc)}</p>
        <div class="editorial-meta">
          <b>${e(metaOwner)}</b>
          <span>·</span>
          <span class="mono">${list.length} треков</span>
          <span>·</span>
          <span>${fmtTotalDuration(totalSec)}</span>
        </div>
        <div class="editorial-actions">
          <button class="circle-btn play-xl solid ${isThisContextActive && state.playing ? 'is-live' : ''}" data-act="playCollection:${kind}:${id}" aria-label="Слушать">
            ${icon(isThisContextActive && state.playing ? 'pause' : 'play')}
          </button>
          ${
            kind !== 'likes'
              ? `<button class="circle-btn ${isFav ? 'liked' : ''}" data-act="likeCollection:${colKey}" aria-label="В избранное" title="В избранное">${icon('heart')}</button>`
              : ''
          }
          ${
            isPlaylist
              ? `<button class="circle-btn ${isPinned ? 'is-pinned' : ''}" data-act="togglePin:${id}" aria-label="${isPinned ? 'Открепить из меню' : 'Закрепить в меню'}" title="${isPinned ? 'Закреплён в меню' : 'Закрепить в меню'}">${icon('pin')}</button>`
              : ''
          }
          <button class="btn" data-act="flowFromCollection:${kind}:${id}">${icon('compass')}<span>Flow по ${kind === 'album' ? 'альбому' : 'плейлисту'}</span></button>
        </div>
      </div>
      <div class="editorial-cover-wrap">
        ${renderArtworkSquare(cover, trackIds)}
      </div>
    </section>

    <div>
      ${renderTableHead({ showAlbum: kind !== 'album' })}
      <div class="track-list">
        ${
          list.length
            ? list
                .map((t, i) =>
                  renderRow(t, i, {
                    showAlbum: kind !== 'album',
                    isCurrent: isThisContextActive && currentTrack().id === t.id,
                    collectionContext: { kind, id },
                  }),
                )
                .join('')
            : `<div class="empty-clean"><h3>В этом списке пока нет треков</h3><p>Отметь треки или добавь их через меню «…».</p></div>`
        }
      </div>
    </div>
  </div>`
}

// --- Screen 5: Dedicated Search Page (with History + Local Albums/Playlists/Artists/Tracks + External) ---
function renderSearch() {
  const q = state.searchQuery.trim().toLowerCase()
  const matchedTracks = q
    ? tracks.filter((t) => `${t.title} ${t.artist} ${t.album} ${t.genre}`.toLowerCase().includes(q))
    : []
  const matchedArtists = q
    ? getArtistsSummary().filter((a) => a.name.toLowerCase().includes(q))
    : []
  const matchedAlbums = q
    ? albums.filter((a) => `${a.title} ${a.artist} ${a.year}`.toLowerCase().includes(q))
    : []
  const matchedPlaylists = q
    ? state.playlists.filter((p) => `${p.name} ${p.desc}`.toLowerCase().includes(q))
    : []

  const localResultsHtml = q
    ? `${
        matchedTracks.length
          ? `<div class="section-block">
              <div class="section-head"><strong>Треки</strong><span class="kicker">${matchedTracks.length}</span></div>
              <div class="track-list">${matchedTracks.map((t, i) => renderRow(t, i, { isCurrent: currentTrack().id === t.id })).join('')}</div>
            </div>`
          : ''
      }
      ${
        matchedAlbums.length
          ? `<div class="section-block">
              <div class="section-head"><strong>Альбомы</strong><span class="kicker">${matchedAlbums.length}</span></div>
              <div class="tile-grid">${matchedAlbums.map(renderAlbumTile).join('')}</div>
            </div>`
          : ''
      }
      ${
        matchedArtists.length
          ? `<div class="section-block">
              <div class="section-head"><strong>Исполнители</strong><span class="kicker">${matchedArtists.length}</span></div>
              <div class="artist-list">${matchedArtists
                .map(
                  (a) => `<div class="artist-row">
                    <div class="artist-avatar ${a.cover === null ? 'no-cover' : ''}" style="${a.cover !== null ? coverStyle(a.cover) : ''}">${a.cover === null ? icon('mic') : ''}</div>
                    <div class="grow"><b>${e(a.name)}</b><small style="display:block">${a.albums.size} альб. · ${a.tracks.length} треков</small></div>
                    <button class="link-act" data-act="fromArtist:${e(a.name)}">Flow по артисту ${icon('arrow-right')}</button>
                  </div>`,
                )
                .join('')}</div>
            </div>`
          : ''
      }
      ${
        matchedPlaylists.length
          ? `<div class="section-block">
              <div class="section-head"><strong>Плейлисты</strong><span class="kicker">${matchedPlaylists.length}</span></div>
              <div class="tile-grid">${matchedPlaylists.map(renderPlaylistTile).join('')}</div>
            </div>`
          : ''
      }
      ${
        !matchedTracks.length && !matchedAlbums.length && !matchedArtists.length && !matchedPlaylists.length
          ? `<div class="empty-clean"><h3>В коллекции ничего нет</h3><p>Попробуй поискать «${e(state.searchQuery)}» во внешних источниках.</p><button class="btn" data-act="searchScope:external">Искать во внешних источниках</button></div>`
          : ''
      }`
    : `<div class="section-block">
        <div class="section-head">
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
            : `<div class="empty-clean" style="padding:20px 0"><p>Недавних запросов пока нет.</p></div>`
        }
      </div>
      <div class="section-block">
        <div class="section-head"><strong>Недавно открывали</strong><span class="kicker">4</span></div>
        <div class="track-list">${[tracks[0], tracks[3], tracks[10], tracks[9]]
          .map((t, i) => renderRow(t, i, { showNum: false, isCurrent: currentTrack().id === t.id }))
          .join('')}</div>
      </div>`

  const externalResultsHtml = `<div class="section-block">
      <div class="section-head"><strong>Внешние источники</strong><button class="btn ghost" data-act="sourceStatus">Очередь поиска</button></div>
      <div class="flat-list">
        <div class="flat-row">
          <div><b>${e(state.searchQuery || 'Jon Hopkins — Open Eye Signal')}</b><small>OpenSubsonic · FLAC · 8'02"</small></div>
          <button class="btn" data-act="simJobs">Добавить</button>
        </div>
        <div class="flat-row">
          <div><b>${e(state.searchQuery || 'Four Tet — Two Thousand and Seventeen')}</b><small>Openverse · CC0 · 4'12"</small></div>
          <button class="btn" data-act="simJobs">Добавить</button>
        </div>
        <div class="flat-row">
          <div><b>${e(state.searchQuery || 'Jon Hopkins — Emerald Rush')}</b><small>YouTube Music · видео · 5'36"</small></div>
          <button class="btn ghost" data-act="video:10">Открыть</button>
        </div>
      </div>
    </div>`

  return `${renderTopbar('Поиск', state.searchScope === 'local' ? 'Коллекция' : 'Внешние источники')}
  ${renderSourceBanner()}
  <div class="page-body">
    <div class="stack" style="gap:18px">
      <div class="big-search">
        ${icon('search')}
        <input id="pageSearch" type="search" value="${e(state.searchQuery)}" placeholder="Трек, исполнитель, альбом или плейлист…" aria-label="Поиск">
        ${state.searchQuery ? `<button class="icon-btn" data-act="clearSearchInput" aria-label="Очистить">${icon('x')}</button>` : ''}
      </div>
      <div class="filter-strip" role="tablist">
        <button class="${state.searchScope === 'local' ? 'on' : ''}" data-act="searchScope:local">В коллекции<sup>${q ? matchedTracks.length + matchedAlbums.length + matchedArtists.length + matchedPlaylists.length : tracks.length}</sup></button>
        <button class="${state.searchScope === 'external' ? 'on' : ''}" data-act="searchScope:external">Внешние источники</button>
      </div>
    </div>
    <div id="searchBody" class="stack" style="gap:28px">${state.searchScope === 'local' ? localResultsHtml : externalResultsHtml}</div>
  </div>`
}

// --- Screen 6: История (grouped by day with clean editorial filter strip) ---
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
        <h1>История прослушиваний</h1>
      </div>
    </div>

    <div class="filter-strip" role="tablist">
      ${Object.entries(filters)
        .map(
          ([k, label]) =>
            `<button class="${state.historyFilter === k ? 'on' : ''}" data-act="histFilter:${k}">${label}<sup>${k === 'all' ? state.historyLog.length : state.historyLog.filter((r) => r.status === k).length}</sup></button>`,
        )
        .join('')}
    </div>

    ${
      days.length
        ? days
            .map((day) => {
              const items = rows.filter((r) => r.day === day)
              return `<div class="section-block">
                <div class="section-head"><strong>${day}</strong><span class="kicker">${items.length}</span></div>
                <div class="track-list">${items
                  .map((r, i) =>
                    renderRow(byId(r.id), i, {
                      showNum: false,
                      when: r.time,
                      isCurrent: currentTrack().id === r.id,
                    }),
                  )
                  .join('')}</div>
              </div>`
            })
            .join('')
        : `<div class="empty-clean"><h3>Записей нет</h3><p>Здесь появится история прослушиваний.</p></div>`
    }
  </div>`
}

// --- Screen 7: Настройки (Основные / Источники / Аналитика tucked inside) ---
function renderSettingsAnalytics() {
  const genres = [
    ['Electronic', 18, 12],
    ['Ambient', 11, 9],
    ['IDM / Minimal', 9, 11],
    ['UK Garage', 7, 4],
    ['Synthwave', 5, 2],
  ]
  return `<div class="stack" style="gap:30px">
    <div class="metrics-row">
      <div><span class="kicker">На устройстве</span><strong>${tracks.filter((t) => t.availability === 'device').length}</strong></div>
      <div><span class="kicker">На сервере</span><strong>${tracks.filter((t) => t.availability === 'server').length}</strong></div>
      <div><span class="kicker">За 7 дней</span><strong>18</strong></div>
      <div><span class="kicker">Ошибка</span><strong>.142</strong></div>
    </div>

    <div class="grid-2">
      <div class="section-block">
        <div class="section-head"><strong>Веса сигналов</strong><span class="kicker">${state.cfg.auto ? 'авто' : 'ручные'}</span></div>
        <div>
          ${Object.entries(modelsMeta)
            .map(
              ([, [name, w, count, , err]]) => `<div class="signal-row">
                <span>${name}</span>
                <div class="signal-meter"><i style="width:${Math.min(100, w * 230)}%"></i></div>
                <span class="mono muted" style="text-align:right">${count} · ${err.toFixed(2)} <b style="color:var(--ink)">${w.toFixed(2)}</b></span>
              </div>`,
            )
            .join('')}
        </div>
      </div>

      <div class="section-block">
        <div class="section-head"><strong>Жанры · 7 дней</strong><span class="kicker">сейчас / прошлая</span></div>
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
        ? `<div class="section-block">
            <div class="section-head"><strong>Разрешённые источники</strong><button class="btn ghost" data-act="sourceStatus">Очередь поиска</button></div>
            <div class="flat-list">
              ${permRow('listenbrainz', 'ListenBrainz', 'Похожие треки по метаданным')}
              ${permRow('subsonic', 'OpenSubsonic', 'Файлы и обложки с подключённого сервера')}
              ${permRow('openverse', 'Openverse', 'Открытые аудиофайлы CC0')}
              ${permRow('jamendo', 'Jamendo', 'Потоки независимых артистов')}
              ${permRow('youtube', 'YouTube Music', 'Видео открывается отдельно от очереди')}
              ${permRow('automatic', 'Автопоиск при импорте', 'Искать недостающие файлы автоматически')}
            </div>
          </div>`
        : `<div class="stack" style="gap:30px">
            <div class="section-block">
              <div class="section-head"><strong>Flow и воспроизведение</strong><span class="kicker dot">активен</span></div>
              <div class="flat-list">
                <div class="flat-row"><div><div>Параметры подбора</div><small>Новизна, похожесть, фильтр ИИ и веса</small></div><button class="btn" data-act="tuneModal">Настроить</button></div>
                <label class="flat-row" style="cursor:pointer"><div><div>Автозагрузка нескачанных треков</div><small>Скачивать на сервер при выборе в очереди</small></div><input type="checkbox" class="switch" data-setting="onDemand" ${state.onDemand ? 'checked' : ''}></label>
                <label class="flat-row"><div><div>Предзагрузка следующих треков</div><small>Кешировать заранее по позициям впереди</small></div><select class="compact-select" id="prefetchSel">${[0, 1, 2, 3, 5].map((n) => `<option value="${n}" ${state.prefetch === n ? 'selected' : ''}>${n || 'Выкл.'}</option>`).join('')}</select></label>
              </div>
            </div>

            <div class="section-block">
              <div class="section-head"><strong>Правила артистов</strong><button class="btn ghost" data-act="ruleModal">Добавить</button></div>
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

            <div class="section-block">
              <div class="section-head"><strong>Библиотека и доступ</strong></div>
              <div class="flat-list">
                <div class="flat-row"><div><div>Хранилище</div><small>На устройстве ${tracks.filter((t) => t.availability === 'device').length} · на сервере ${tracks.filter((t) => t.availability === 'server').length} · не скачаны ${tracks.filter((t) => t.availability === 'missing').length}</small></div><button class="btn" data-act="import">Импорт</button></div>
                <div class="flat-row"><div><div>Сессия</div><small>Экран входа</small></div><button class="btn danger" data-act="loginModal">Выйти</button></div>
              </div>
            </div>
          </div>`

  const tabLabels = { general: 'Основные', sources: 'Источники', analytics: 'Аналитика' }
  return `${renderTopbar('Настройки', tabLabels[state.settingsTab])}
  <div class="page-body">
    <div class="page-hero">
      <div>
        <span class="kicker">Система</span>
        <h1>Настройки</h1>
      </div>
    </div>
    <div class="filter-strip" role="tablist">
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

// --- Floating Mini-Player on all non-listen screens ---
function renderMiniPlayer() {
  if (state.page === 'listen') return ''
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const isPrep = state.preparingId === t.id || state.downloadingIds.has(t.id)
  const ctxName = state.context.type === 'flow' ? modes[state.mode][0] : state.context.name
  return `<div class="mini-player" style="--p:${(state.seconds / t.duration) * 100}%">
    <div class="mini-progress"><i></i></div>
    ${coverEl(t, { loading: isPrep })}
    <button class="mini-track-btn" data-act="go:listen" aria-label="Открыть плеер">
      <b class="ellipsis">${e(t.title)}</b>
      <small class="ellipsis">${isPrep ? 'Загружаю трек…' : e(t.artist)}<span class="mini-ctx">• ${e(ctxName)}</span></small>
    </button>
    <span class="hide-mobile">${availIcon(t, true)}</span>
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
  const count = Math.max(38, Math.floor(width / 4))
  let seed = currentTrack().id * 97 + 71
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  let html = ''
  for (let i = 0; i < count; i++) {
    const x = i / count
    const env = (0.26 + 0.74 * Math.sin(x * 18 + 1) ** 2) * (0.5 + 0.5 * Math.cos(42 * x + 2) ** 2)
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
    state.page === 'listen'
      ? renderListen()
      : state.page === 'flow'
        ? renderFlowPage()
        : state.page === 'library'
          ? renderLibrary()
          : state.page === 'playlist'
            ? renderPlaylistPage()
            : state.page === 'search'
              ? renderSearch()
              : state.page === 'history'
                ? renderHistory()
                : renderSettings()

  const t = currentTrack()
  const showEchoBlur = state.page !== 'listen' && t.cover !== null
  const ambientHtml = showEchoBlur
    ? `<div class="ambient-blur" aria-hidden="true"><div class="ambient-blur-img" style="${coverStyle(t.cover)}"></div></div>`
    : '<div class="ambient-blur is-empty" aria-hidden="true"></div>'

  $('#app').innerHTML = `${ambientHtml}${renderSidebar()}<main class="canvas">${content}</main>${renderMiniPlayer()}`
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
        state.searchHistory = [
          term,
          ...state.searchHistory.filter((x) => x.toLowerCase() !== term.toLowerCase()),
        ].slice(0, 8)
      }
    }
  }

  const libInput = $('#libQuery')
  if (libInput) {
    libInput.oninput = (ev) => {
      state.libQuery = ev.target.value
      draw()
      const fresh = $('#libQuery')
      if (fresh) {
        fresh.focus()
        fresh.setSelectionRange(fresh.value.length, fresh.value.length)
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
    toast(t.availability === 'failed' ? `Повторно загружаю «${t.title}»…` : `Скачиваю «${t.title}»…`)
    prepareTimer = setTimeout(() => {
      t.availability = 'server'
      state.preparingId = null
      state.playing = true
      draw()
      toast(`Готово: ${t.title}`)
    }, 1200)
    return
  }

  state.preparingId = null
  state.playing = true
  draw()
}

function playCollection(kind, id, startTrackId = null) {
  let ids = []
  let ctx = { type: 'flow', name: 'Flow', id: null }
  if (kind === 'album') {
    const alb = getAlbum(id)
    if (!alb) return
    ids = alb.ids.slice()
    ctx = { type: 'album', name: alb.title, id: alb.id }
  } else if (kind === 'likes') {
    ids = [...state.liked]
    ctx = { type: 'likes', name: 'Любимое', id: 'likes' }
  } else {
    const pl = getPlaylist(id)
    if (!pl) return
    ids = pl.ids.slice()
    ctx = { type: 'playlist', name: pl.name, id: pl.id }
    pl.recentOrder = 0
    state.playlists.forEach((p, idx) => {
      if (p.id !== pl.id) p.recentOrder = idx + 1
    })
  }
  if (!ids.length) return toast('В этом списке нет треков')

  const isSame =
    state.context.type === ctx.type && String(state.context.id) === String(ctx.id) && startTrackId === null
  if (isSame) {
    state.playing = !state.playing
    return draw()
  }

  state.context = ctx
  state.timeline = ids
  const startIdx = startTrackId !== null ? Math.max(0, ids.indexOf(Number(startTrackId))) : 0
  state.page = 'listen'
  window.scrollTo(0, 0)
  activateTrack(byId(ids[startIdx]), startIdx)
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
    t.availability === 'device'
      ? 'Скачан на устройстве'
      : t.availability === 'server'
        ? 'Есть на сервере'
        : t.availability === 'failed'
          ? 'Ошибка загрузки'
          : 'Не скачан'

  modal(
    t.title,
    `<div class="flex">${coverEl(t)}<div class="grow"><b>${e(t.artist)}</b><br><small>${e(t.album)} · ${availLabel}</small></div>${availIcon(t, false)}</div>
    <div class="menu-list">
      <button class="menu-item" data-act="pick:${t.id}">${icon('play')}<span>Воспроизвести</span></button>
      ${
        t.availability === 'missing'
          ? `<button class="menu-item" data-act="fetchFromMenu:${t.id}">${icon('download')}<span>Скачать на сервер</span></button>`
          : t.availability === 'failed'
            ? `<button class="menu-item" data-act="fetchFromMenu:${t.id}">${icon('refresh-cw')}<span>Повторить загрузку</span></button>`
            : ''
      }
      ${
        t.availability !== 'device'
          ? `<button class="menu-item" data-act="downloadDevice:${t.id}">${icon('download')}<span>Скачать на устройство</span></button>`
          : ''
      }
      ${t.youtube && state.permissions.youtube ? `<button class="menu-item" data-act="video:${t.id}">${icon('play')}<span>Смотреть на YouTube</span></button>` : ''}
      <div class="menu-sep"></div>
      <button class="menu-item" data-act="openAlbumFromMenu:${e(t.albumId)}">${icon('disc')}<span>Открыть альбом</span></button>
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
    <details><summary>Признаки (JSONL)</summary><div class="stack">
      <input type="file" accept=".jsonl">
      <div><button class="btn" data-act="toast:Признаки импортированы">Импортировать признаки</button></div>
    </div></details>`,
  )
}

function openSourceStatusModal() {
  modal(
    'Очередь поиска',
    `<p class="mono">в очереди ${state.sourceJobsLeft} · устройство ${tracks.filter((t) => t.availability === 'device').length} · сервер ${tracks.filter((t) => t.availability === 'server').length}</p>
    <div class="flat-list">
      <div class="flat-row"><span><b>Open Eye Signal</b> <span class="faint">· Jon Hopkins</span></span>${availIcon(tracks[3], true)}</div>
      <div class="flat-row"><span><b>Two Thousand and Seventeen</b> <span class="faint">· Four Tet</span></span>${availIcon(tracks[5], true)}</div>
      <div class="flat-row"><span><b>Emerald Rush</b> <span class="faint">· Jon Hopkins</span></span>${availIcon(tracks[10], true)}</div>
    </div>`,
    state.sourceJobsLeft ? `<button class="btn danger" data-act="cancelJobs">Остановить</button>` : '',
  )
}

function openVideoModal(t) {
  state.playing = false
  draw()
  modal(
    t.title,
    `<div style="aspect-ratio:16/9;border-radius:4px;background:#000;border:1px solid var(--line);display:grid;place-items:center;color:var(--muted)"><span>Внешнее видео YouTube</span></div>
    <p>Видео открывается отдельно от основной очереди.</p>`,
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
    case 'railPlMode':
      state.railPlaylistMode = arg
      return draw()
    case 'openLikes':
      state.collectionView = { kind: 'likes', id: 'likes' }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'openPlaylist':
      state.collectionView = { kind: 'playlist', id: Number(arg) }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'openAlbum':
      state.collectionView = { kind: 'album', id: arg }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'openAlbumFromMenu':
      sheet.close()
      state.collectionView = { kind: 'album', id: arg }
      state.page = 'playlist'
      window.scrollTo(0, 0)
      return draw()
    case 'togglePin': {
      const pl = getPlaylist(arg)
      if (!pl) return
      pl.pinned = !pl.pinned
      toast(pl.pinned ? `«${pl.name}» закреплён в меню` : `«${pl.name}» откреплён`)
      return draw()
    }
    case 'likeCollection':
      if (state.likedCollections.has(arg)) state.likedCollections.delete(arg)
      else state.likedCollections.add(arg)
      return draw()
    case 'playCollection': {
      const [kind, ...rest] = arg.split(':')
      return playCollection(kind, rest.join(':'))
    }
    case 'pickInContext': {
      const parts = arg.split(':')
      const kind = parts[0]
      const tid = parts[parts.length - 1]
      const cid = parts.slice(1, -1).join(':')
      return playCollection(kind, cid, Number(tid))
    }
    case 'flowFromCollection': {
      const [kind, ...rest] = arg.split(':')
      const cid = rest.join(':')
      state.mode = 'mix'
      if (kind === 'playlist') {
        state.source = 'list'
        state.seed = cid
      } else if (kind === 'album') {
        const alb = getAlbum(cid)
        state.source = 'artist'
        state.seed = alb?.artist || ''
      } else {
        state.source = 'all'
      }
      state.context = { type: 'flow', name: modes[state.mode][0], id: null }
      state.timeline = [7, 6, 8, 0, 1, 2, 3, 4, 10, 5, 9, 11]
      state.currentIndex = 3
      state.page = 'listen'
      state.playing = true
      toast(`Запущен Flow · ${sourceLabel()}`)
      return draw()
    }
    case 'deletePlaylist':
      state.playlists = state.playlists.filter((p) => p.id !== Number(arg))
      state.page = 'library'
      state.libSection = 'playlists'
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
      const created = {
        id: Date.now(),
        name,
        desc: 'Новый пользовательский плейлист.',
        cover: currentTrack().cover,
        pinned: true,
        recentOrder: 0,
        ids: [currentTrack().id],
      }
      state.playlists.unshift(created)
      sheet.close()
      state.collectionView = { kind: 'playlist', id: created.id }
      state.page = 'playlist'
      toast(`Создан «${name}»`)
      return draw()
    }
    case 'libSection':
      state.libSection = arg
      return draw()
    case 'libFilter':
      state.libFilter = arg
      return draw()
    case 'filterArtist':
      state.libSection = 'tracks'
      state.libFilter = ''
      state.libQuery = arg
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
    case 'fetch':
      return startTrackDownload(Number(arg))
    case 'fetchFromMenu':
      sheet.close()
      return startTrackDownload(Number(arg))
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
    case 'flowMode':
      state.mode = arg
      return draw()
    case 'flowSource':
      state.source = arg
      if (arg === 'list' && state.playlists[0]) state.seed = String(state.playlists[0].id)
      if (arg === 'artist') state.seed = currentTrack().artist
      if (arg === 'track') state.seed = String(currentTrack().id)
      return draw()
    case 'launchFlow': {
      const orderByMode = {
        mix: [7, 6, 8, 0, 1, 2, 3, 4, 10, 5, 9, 11],
        new: [5, 3, 10, 12, 9, 1, 4, 0],
        forgotten: [8, 2, 13, 7, 1, 0, 6],
        venture: [9, 10, 3, 11, 8, 5, 12, 4],
      }
      state.context = { type: 'flow', name: modes[state.mode][0], id: null }
      state.timeline = orderByMode[state.mode] || orderByMode.mix
      state.currentIndex = state.mode === 'mix' ? 3 : 0
      state.seconds = 0
      state.playing = true
      state.page = 'listen'
      window.scrollTo(0, 0)
      toast(`Запущен ${modes[state.mode][0]}`)
      return draw()
    }
    case 'modeModal':
      return openModeModal()
    case 'setMode':
      state.mode = arg
      state.context = { type: 'flow', name: modes[arg][0], id: null }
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
      state.context = { type: 'flow', name: modes[state.mode][0], id: null }
      sheet.close()
      state.page = 'listen'
      toast(`Flow по треку «${byId(arg).title}»`)
      return draw()
    case 'fromArtist':
      state.source = 'artist'
      state.seed = arg
      state.context = { type: 'flow', name: modes[state.mode][0], id: null }
      if (sheet.open) sheet.close()
      state.page = 'listen'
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
      const pl = getPlaylist(pid)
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
  if (ev.target.dataset?.perm) {
    state.permissions[ev.target.dataset.perm] = ev.target.checked
    toast('Настройка источника обновлена')
  }
  if (ev.target.dataset?.setting === 'onDemand') {
    state.onDemand = ev.target.checked
    toast(state.onDemand ? 'Автозагрузка включена' : 'Автозагрузка выключена')
  }
  if (ev.target.dataset?.cfgBool) {
    state.cfg[ev.target.dataset.cfgBool] = ev.target.checked
  }
})

window.addEventListener('resize', () => {
  if (state.page === 'listen') drawWaveform()
})

setInterval(() => {
  if (!state.playing || state.preparingId !== null) return
  const t = currentTrack()
  state.seconds++
  if (state.seconds >= t.duration) {
    const nextIdx = (state.currentIndex + 1) % state.timeline.length
    activateTrack(byId(state.timeline[nextIdx]), nextIdx)
  } else {
    updateProgress()
  }
}, 1000)

draw()
