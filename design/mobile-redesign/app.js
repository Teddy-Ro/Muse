/* Muse Mobile — Final Design Reference (Monolith · Signal Red #e63946) */

const extraIcons = {
  zap: '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>',
  shuffle: '<path d="m18 14 4 4-4 4M18 2l4 4-4 4M2 18h2q2 0 3.3-1.7l5.4-8.6Q14 6 16 6h6M2 6h2q2 0 4 3m5 7q1 2 3 2h6"/>',
  repeat: '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
  pin: '<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
  'disc-3': '<circle cx="12" cy="12" r="10"/><path d="M6 12c0-1.7.7-3.2 1.8-4.2"/><circle cx="12" cy="12" r="2"/><path d="M18 12c0 1.7-.7 3.2-1.8 4.2"/>',
  'arrow-up': '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
  image: '<rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/>',
}

const ic = (name, cls = '') => {
  const path = extraIcons[name] || (typeof icons !== 'undefined' ? icons[name] : '') || ''
  return `<svg class="icon ${name} ${cls}" viewBox="0 0 24 24" aria-hidden="true">${path}</svg>`
}

const artPos = (idx) => `--x:${(idx % 3) * 50}%;--y:${Math.floor(idx / 3) * 50}%`
const fmt = (sec) => {
  const s = Math.max(0, Math.floor(sec))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
const eqHtml = (playing) =>
  `<span class="eq ${playing ? '' : 'is-paused'}" aria-label="${playing ? 'Playing' : 'Paused'}"><i></i><i></i><i></i></span>`

const TRACKS = [
  { id: 0, title: 'Open Eye Signal', artist: 'Jon Hopkins', album: 'Immunity', year: 2013, dur: 482, art: 3 },
  { id: 1, title: 'Kerala', artist: 'Bonobo', album: 'Migration', year: 2017, dur: 237, art: 0 },
  { id: 2, title: 'A Walk', artist: 'Tycho', album: 'Dive', year: 2011, dur: 316, art: 2 },
  { id: 3, title: 'Angel Echoes', artist: 'Four Tet', album: 'There Is Love in You', year: 2010, dur: 240, art: 1 },
  { id: 4, title: 'Looped', artist: 'Kiasmos', album: 'Kiasmos', year: 2014, dur: 360, art: 4 },
  { id: 5, title: 'Archangel', artist: 'Burial', album: 'Untrue', year: 2007, dur: 240, art: 5 },
  { id: 6, title: 'Two Thousand and Seventeen', artist: 'Four Tet', album: 'New Energy', year: 2017, dur: 252, art: 6 },
  { id: 7, title: 'Loud Places', artist: 'Jamie xx', album: 'In Colour', year: 2015, dur: 283, art: 7 },
  { id: 8, title: 'Helios', artist: 'Floating Points', album: 'Crush', year: 2019, dur: 328, art: 8 },
  { id: 9, title: 'Emerald Rush', artist: 'Jon Hopkins', album: 'Singularity', year: 2018, dur: 336, art: 7 },
  { id: 10, title: 'To Speak Of Solitude', artist: 'Brambles', album: 'Charcoal', year: 2012, dur: 261, art: 4 },
  { id: 11, title: 'Unsayable', artist: 'Brambles', album: 'Charcoal', year: 2012, dur: 172, art: 4 },
  { id: 12, title: 'In The Androgynous Dark', artist: 'Brambles', album: 'Charcoal', year: 2012, dur: 283, art: 4 },
  { id: 13, title: 'Salt Photographs', artist: 'Brambles', album: 'Charcoal', year: 2012, dur: 414, art: 4 },
  { id: 14, title: 'Pink And Golden Billows', artist: 'Brambles', album: 'Charcoal', year: 2012, dur: 178, art: 4 },
  { id: 15, title: 'Singularity', artist: 'Jon Hopkins', album: 'Singularity', year: 2018, dur: 381, art: 3 },
]

const MODES = [
  { id: 'mix', name: 'Flow', short: 'Mix + fresh', desc: 'Любимые треки и свежие находки в вашем вкусе', icon: 'audio-lines' },
  { id: 'new', name: 'Discover', short: 'Unfamiliar', desc: 'Незнакомая музыка рядом с вашим профилем', icon: 'compass' },
  { id: 'forgotten', name: 'Forgotten', short: 'Old likes', desc: 'Старые лайки, которые давно не звучали', icon: 'history' },
  { id: 'venture', name: 'Explore', short: 'Far out', desc: 'За рамками привычных жанров и эпох', icon: 'orbit' },
]

const PLAYLISTS = [
  { id: 'fav', code: 'PL-01', name: 'Favorites', desc: 'Liked tracks', customArt: null, defaultCustomArt: 3, ids: [0, 1, 2, 7, 11, 15], arts: [3, 0, 2, 7] },
  { id: 'v0', code: 'PL-02', name: 'В ноль', desc: 'Late ambient', customArt: 5, defaultCustomArt: 5, ids: [10, 11, 12, 13, 14, 4], arts: [4, 5, 1, 6] },
  { id: 'night', code: 'PL-03', name: 'After Midnight', desc: 'Sub & fog', customArt: 8, defaultCustomArt: 8, ids: [5, 8, 9, 4, 0, 1], arts: [5, 8, 7, 4] },
  { id: 'focus', code: 'PL-04', name: 'Deep Focus', desc: 'Instrumental', customArt: null, defaultCustomArt: 2, ids: [2, 3, 6, 13, 1, 14], arts: [2, 1, 6, 0] },
]

const ALBUMS = [
  { id: 'charcoal', name: 'Charcoal', artist: 'Brambles', year: 2012, art: 4, ids: [10, 11, 12, 13, 14] },
  { id: 'immunity', name: 'Immunity', artist: 'Jon Hopkins', year: 2013, art: 3, ids: [0, 9, 15] },
  { id: 'migration', name: 'Migration', artist: 'Bonobo', year: 2017, art: 0, ids: [1, 7, 8] },
  { id: 'dive', name: 'Dive', artist: 'Tycho', year: 2011, art: 2, ids: [2, 3, 6] },
  { id: 'untrue', name: 'Untrue', artist: 'Burial', year: 2007, art: 5, ids: [5, 4] },
  { id: 'colour', name: 'In Colour', artist: 'Jamie xx', year: 2015, art: 7, ids: [7, 8, 6] },
]

const ARTISTS = [
  { name: 'Jon Hopkins', tag: 'ELECTRONIC · UK', art: 3, tracks: [0, 9, 15, 4], albums: ['immunity'] },
  { name: 'Brambles', tag: 'AMBIENT · AU', art: 4, tracks: [10, 11, 12, 13, 14], albums: ['charcoal'] },
  { name: 'Four Tet', tag: 'IDM · UK', art: 1, tracks: [3, 6, 7], albums: ['dive', 'colour'] },
  { name: 'Bonobo', tag: 'DOWNTEMPO · UK', art: 0, tracks: [1, 2], albums: ['migration'] },
  { name: 'Tycho', tag: 'CHILLWAVE · US', art: 2, tracks: [2, 4], albums: ['dive'] },
  { name: 'Burial', tag: 'GARAGE · UK', art: 5, tracks: [5, 8], albums: ['untrue'] },
]

const SEEDS = [
  { id: 'all', name: 'Entire library', sub: '1 428 tracks', icon: 'library' },
  { id: 'fav', name: 'Favorites', sub: 'Playlist · 6', icon: 'heart' },
  { id: 'v0', name: 'В ноль', sub: 'Playlist · 6', icon: 'list-music' },
  { id: 'night', name: 'After Midnight', sub: 'Playlist · 6', icon: 'list-music' },
  { id: 'charcoal', name: 'Charcoal', sub: 'Album · Brambles', icon: 'disc-3' },
  { id: 'Jon Hopkins', name: 'Jon Hopkins', sub: 'Artist seed', icon: 'mic' },
]

const state = {
  modeIdx: 0,
  seedId: 'v0',
  customSeed: null,
  context: 'flow', // 'flow' (Boost) | 'release' (Shuffle)
  releaseLabel: 'Charcoal',
  boostOn: false,
  shuffleOn: false,
  loopOn: false,
  playing: true,
  elapsed: 64,
  liked: new Set([0, 2, 7, 11, 15]),
  pinned: new Set(['v0', 'fav']),

  queue: [
    { id: 1, from: 'History' },
    { id: 5, from: 'History' },
    { id: 3, from: 'Flow' },
    { id: 11, from: 'Flow' },
    { id: 0, from: 'Flow' },
    { id: 2, from: 'Flow' },
    { id: 7, from: 'Explore' },
    { id: 9, from: 'Explore' },
    { id: 10, from: 'В ноль' },
    { id: 12, from: 'В ноль' },
    { id: 4, from: 'В ноль' },
    { id: 6, from: 'Discover' },
    { id: 8, from: 'Discover' },
  ],
  qIndex: 3,

  libTab: 'playlists',
  libQuery: '',
  libLikedOnly: false,
  searchQuery: '',
  searchTab: 'library',
  albumFilterOpen: false,
  albumFilter: '',
  recentSearches: ['Jon Hopkins', 'Charcoal', 'Four Tet', 'В ноль'],

  openPlaylistId: 'v0',
  openAlbumId: 'charcoal',
  openArtistName: 'Brambles',

  slots: [
    { id: 'slot-flow', label: '01 · Flow', screen: 'flow', prevScreen: 'flow', sheet: null, scrolledAway: false },
    { id: 'slot-now', label: '02 · Now Playing', screen: 'now', prevScreen: 'flow', sheet: null, scrolledAway: false },
    { id: 'slot-lib', label: '03 · Library', screen: 'library', prevScreen: 'library', sheet: null, scrolledAway: false },
    { id: 'slot-album', label: '04 · Album / Playlist', screen: 'album', prevScreen: 'library', sheet: null, scrolledAway: false },
    { id: 'slot-artist', label: '05 · Artist', screen: 'artist', prevScreen: 'library', sheet: null, scrolledAway: false },
  ],

  toast: null,
  toastTimer: null,
}

const currentEntry = () => state.queue[state.qIndex] || state.queue[0]
const currentTrack = () => TRACKS[currentEntry().id] || TRACKS[0]
const prevTrack = () => TRACKS[state.queue[(state.qIndex - 1 + state.queue.length) % state.queue.length].id]
const nextTrack = () => TRACKS[state.queue[(state.qIndex + 1) % state.queue.length].id]
const currentMode = () => MODES[state.modeIdx]
const currentSeed = () => state.customSeed || SEEDS.find((s) => s.id === state.seedId) || SEEDS[0]
const getAlbum = (id) => ALBUMS.find((a) => a.id === id) || ALBUMS[0]
const getPlaylist = (id) => PLAYLISTS.find((p) => p.id === id) || PLAYLISTS[0]
const getArtist = (name) => ARTISTS.find((a) => a.name === name) || ARTISTS[0]
const findSlot = (id) => state.slots.find((s) => s.id === id)

function showToast(msg) {
  state.toast = msg
  clearTimeout(state.toastTimer)
  renderToasts()
  state.toastTimer = setTimeout(() => {
    state.toast = null
    renderToasts()
  }, 1500)
}

function renderToasts() {
  document.querySelectorAll('.phone-toast').forEach((el) => el.remove())
  if (!state.toast) return
  document.querySelectorAll('.phone').forEach((ph) => {
    const t = document.createElement('div')
    t.className = 'phone-toast'
    t.textContent = state.toast
    ph.appendChild(t)
  })
}

function waveformHtml(track, compact = false) {
  const count = compact ? 38 : 56
  const pct = track.dur ? state.elapsed / track.dur : 0
  const bars = Array.from({ length: count }, (_, i) => {
    const x = i + track.id * 7
    const amp = Math.abs(Math.sin(x * 0.23) * 0.58 + Math.cos(x * 0.59) * 0.32)
    const jitter = 0.42 + 0.58 * Math.pow(Math.sin(x * 13.7), 2)
    const h = Math.round(14 + Math.min(86, amp * jitter * 112))
    const played = i / count <= pct
    return `<span class="wf-bar ${played ? 'is-played' : ''}" style="--h:${h}%"></span>`
  }).join('')
  return `<div class="waveform ${compact ? 'is-compact' : ''}" data-seek-wave="1" aria-label="Waveform">${bars}</div>`
}

// Playlist Cover Rule:
// - Custom image set (customArt != null) -> Poster with corner marks & title
// - No custom image -> 2x2 collage of track covers
function playlistCoverHtml(pl, small = false) {
  const smCls = small ? 'is-sm' : ''
  if (pl.customArt === null || pl.customArt === undefined) {
    const trackArts = pl.ids.slice(0, 4).map((id) => TRACKS[id]?.art ?? 0)
    const cells = (trackArts.length >= 4 ? trackArts : pl.arts).slice(0, 4)
    return `<div class="pl-cover style-collage ${smCls}">${cells
      .map((a) => `<span class="art" style="${artPos(a)}"></span>`)
      .join('')}</div>`
  }
  return `<div class="pl-cover style-poster ${smCls}">
    <div class="pl-poster-img" style="${artPos(pl.customArt)}"></div>
    <i class="pl-corner tr"></i><i class="pl-corner bl"></i>
    <div class="pl-poster-ui">
      <span class="pl-poster-code">${pl.code}</span>
      <div class="pl-poster-caption">
        <div class="pl-poster-title">${pl.name}</div>
        <div class="pl-poster-foot">${pl.ids.length} tracks · ${pl.desc}</div>
      </div>
    </div>
  </div>`
}

function statusBarHtml() {
  return `<div class="status-bar">
    <span>9:41</span>
    <span class="status-icons">5G · ▮▮▮</span>
  </div>`
}

function bottomNavHtml(activeTab) {
  const nav = [
    ['flow', 'Flow', 'audio-lines'],
    ['library', 'Library', 'library'],
    ['search', 'Search', 'search'],
  ]
  return `<nav class="bottom-nav" aria-label="Навигация">
    ${nav
      .map(
        ([id, label, iconName]) =>
          `<button class="nav-btn" data-act="nav" data-arg="${id}" aria-pressed="${activeTab === id}">
            ${ic(iconName, 'sm')}<span>${label}</span>
          </button>`,
      )
      .join('')}
  </nav>
  <div class="home-indicator"><i></i></div>`
}

function miniPlayerHtml() {
  const t = currentTrack()
  const liked = state.liked.has(t.id)
  const pct = t.dur ? Math.min(100, (state.elapsed / t.dur) * 100) : 0
  return `<div class="mini-wrap">
    <div class="mini-player" data-swipe-mini="1" style="--p:${pct}%">
      <div class="mini-progress"></div>
      <button class="mini-slide" data-act="openNow" aria-label="Открыть плеер">
        <span class="art" style="${artPos(t.art)}"></span>
        <span class="mini-meta">
          <b>${t.title}</b>
          <small>${t.artist}</small>
        </span>
      </button>
      <div class="mini-actions">
        <button class="ico-btn ${liked ? 'is-liked' : ''}" data-act="like" data-arg="${t.id}" aria-label="Лайк">
          ${ic('heart', liked ? 'heart is-filled' : 'heart')}
        </button>
        <button class="mini-play-btn" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">
          ${ic(state.playing ? 'pause' : 'play', 'fill sm')}
        </button>
      </div>
    </div>
  </div>`
}

/* ===========================
   1. FLOW (HOME)
   =========================== */
function renderFlowScreen(slot) {
  const t = currentTrack()
  const mode = currentMode()
  const seed = currentSeed()
  const liked = state.liked.has(t.id)

  let prevFrom = ''
  let pastHeaderDone = false
  const queueHtml = state.queue
    .map((entry, idx) => {
      const tr = TRACKS[entry.id]
      const isPast = idx < state.qIndex
      const isCur = idx === state.qIndex
      let prefix = ''
      if (isPast && !pastHeaderDone) {
        prefix += `<div class="q-past-label">${ic('arrow-up', 'sm')} Previous in session</div>`
        pastHeaderDone = true
      }
      if (entry.from !== prevFrom) {
        prefix += `<div class="q-divider">${ic('radio', 'sm')} From: ${entry.from}</div>`
        prevFrom = entry.from
      }
      return `${prefix}
        <button class="q-row ${isPast ? 'is-past' : ''} ${isCur ? 'is-current' : ''}" data-act="jumpQ" data-arg="${idx}" ${isCur ? 'data-current-row="1"' : ''}>
          <span class="art" style="${artPos(tr.art)}"></span>
          <span class="q-row-meta">
            <b>${tr.title}</b>
            <small>${tr.artist}</small>
          </span>
          ${isCur ? eqHtml(state.playing) : `<span class="q-row-dur">${fmt(tr.dur)}</span>`}
        </button>`
    })
    .join('')

  return `<div class="flow-screen">
    <div class="flow-top-squares">
      <button class="flow-cover-btn" data-act="openNow" data-swipe-cover="1" aria-label="Открыть полный плеер">
        <div class="flow-cover-track">
          <span class="art" style="${artPos(t.art)};height:100%"></span>
        </div>
      </button>

      <div class="flow-control-square">
        <button class="flow-half is-mode" data-act="sheet" data-arg="modes" aria-label="Выбрать режим">
          <div class="flow-half-kicker">
            <span>Mode</span>
            <i class="flow-led"></i>
          </div>
          <div class="flow-half-main">
            <div style="min-width:0">
              <div class="flow-half-value">${mode.name}</div>
              <div class="flow-half-sub">${mode.short}</div>
            </div>
            <span class="flow-half-icon">${ic(mode.icon, 'sm')}</span>
          </div>
        </button>

        <button class="flow-half is-seed" data-act="sheet" data-arg="seeds" aria-label="Выбрать Seed Source">
          <div class="flow-half-kicker">
            <span>Seed source</span>
            ${ic('chevron-down', 'sm')}
          </div>
          <div class="flow-half-main">
            <div style="min-width:0">
              <div class="flow-half-value">${seed.name}</div>
              <div class="flow-half-sub">${seed.sub}</div>
            </div>
            <span class="flow-half-icon">${ic(seed.icon, 'sm')}</span>
          </div>
        </button>
      </div>
    </div>

    <div class="flow-meta">
      <div class="flow-meta-text">
        <button class="flow-title" data-act="openNow">${t.title}</button>
        <button class="flow-artist" data-act="openArtist" data-arg="${t.artist}">${t.artist} · ${t.album}</button>
      </div>
      <button class="ico-btn ${liked ? 'is-liked' : ''}" data-act="like" data-arg="${t.id}" aria-label="Лайк">
        ${ic('heart', liked ? 'heart is-filled' : 'heart')}
      </button>
    </div>

    <div class="compact-player">
      <div class="cp-top">
        <button class="cp-ico ${state.context === 'flow' ? (state.boostOn ? 'is-accent' : '') : state.shuffleOn ? 'is-accent' : ''}" data-act="contextLeft" aria-label="${state.context === 'flow' ? 'Boost' : 'Shuffle'}">
          ${state.context === 'flow' ? ic('zap', state.boostOn ? 'sm zap is-filled' : 'sm zap') : ic('shuffle', 'sm')}
        </button>
        <button class="cp-ico" data-act="prev" aria-label="Назад">${ic('skip-back', 'sm fill')}</button>
        <button class="cp-play" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">
          ${ic(state.playing ? 'pause' : 'play', 'sm fill')}
        </button>
        <button class="cp-ico" data-act="next" aria-label="Вперёд">${ic('skip-forward', 'sm fill')}</button>
        <div class="cp-wave-wrap">
          ${waveformHtml(t, true)}
          <div class="cp-times">
            <span data-elapsed="1">${fmt(state.elapsed)}</span>
            <span>${fmt(t.dur)}</span>
          </div>
        </div>
      </div>
    </div>

    <div class="flow-queue-head">
      <span>${ic('list-music', 'sm')} Queue · ${state.queue.length}</span>
      ${
        slot.scrolledAway
          ? `<button class="queue-jump-btn" data-act="toCurrent">To current</button>`
          : `<span>↑ history · ↓ next</span>`
      }
    </div>

    <div class="flow-queue-scroll" data-queue-scroll="${slot.id}">
      ${queueHtml}
    </div>
  </div>`
}

/* ===========================
   2. NOW PLAYING (FULL)
   =========================== */
function renderNowScreen() {
  const t = currentTrack()
  const p = prevTrack()
  const n = nextTrack()
  const liked = state.liked.has(t.id)
  const isFlow = state.context === 'flow'
  const leftActive = isFlow ? state.boostOn : state.shuffleOn
  const leftLabel = isFlow ? 'Boost' : 'Shuffle'
  const ctxText = isFlow ? `Flow · ${currentMode().name}` : state.releaseLabel

  return `<div class="now-screen">
    <div class="now-header">
      <button class="ico-btn" data-act="closeNow" aria-label="Свернуть">${ic('chevron-down', 'lg')}</button>
      <div class="now-head-center">
        <strong>Now Playing</strong>
        <span>${ctxText}</span>
      </div>
      <button class="ico-btn" data-act="sheet" data-arg="queue" aria-label="Очередь">${ic('list-music')}</button>
    </div>

    <div class="now-cover-stage" data-swipe-now="1">
      <div class="now-cover-strip">
        <div class="now-cover-slide"><span class="art" style="${artPos(p.art)}"></span></div>
        <div class="now-cover-slide"><span class="art" style="${artPos(t.art)}"></span></div>
        <div class="now-cover-slide"><span class="art" style="${artPos(n.art)}"></span></div>
      </div>
    </div>

    <div class="now-meta-row">
      <button class="ico-btn bordered ${liked ? 'is-liked' : ''}" data-act="like" data-arg="${t.id}" aria-label="Лайк">
        ${ic('heart', liked ? 'heart is-filled' : 'heart')}
      </button>
      <div class="now-meta-center">
        <div class="now-title">${t.title}</div>
        <button class="now-artist" data-act="openArtist" data-arg="${t.artist}">${t.artist}</button>
      </div>
      <button class="ico-btn bordered" data-act="sheet" data-arg="trackMenu" aria-label="Меню">
        ${ic('ellipsis')}
      </button>
    </div>

    <div class="now-wave-block">
      ${waveformHtml(t, false)}
      <div class="now-times">
        <span data-elapsed="1">${fmt(state.elapsed)}</span>
        <span>${fmt(t.dur)}</span>
      </div>
    </div>

    <div class="now-transport">
      <button class="t-btn is-edge ${leftActive ? 'is-active' : ''}" data-act="contextLeft" title="${leftLabel}" aria-label="${leftLabel}">
        ${isFlow ? ic('zap', leftActive ? 'zap is-filled' : 'zap') : ic('shuffle')}
      </button>
      <button class="t-btn" data-act="prev" aria-label="Предыдущий трек">${ic('skip-back', 'fill lg')}</button>
      <button class="t-play" data-act="toggle" aria-label="${state.playing ? 'Пауза' : 'Играть'}">
        ${ic(state.playing ? 'pause' : 'play', 'fill xl')}
      </button>
      <button class="t-btn" data-act="next" aria-label="Следующий трек">${ic('skip-forward', 'fill lg')}</button>
      <button class="t-btn is-edge ${state.loopOn ? 'is-active' : ''}" data-act="loop" title="Зацикливание трека" aria-label="Loop">
        ${ic('repeat')}
        ${state.loopOn ? '<span class="badge-1">1</span>' : ''}
      </button>
    </div>
  </div>`
}

/* ===========================
   3. LIBRARY
   =========================== */
function renderLibraryScreen() {
  const tabs = [
    ['playlists', 'Playlists'],
    ['albums', 'Albums'],
    ['artists', 'Artists'],
    ['tracks', 'Tracks'],
  ]
  const q = state.libQuery.trim().toLowerCase()
  let content = ''

  if (state.libTab === 'playlists') {
    const filtered = PLAYLISTS.filter((p) => p.name.toLowerCase().includes(q))
    content = `<div class="grid-2">${filtered
      .map(
        (p) => `<button class="card-tile" data-act="openPlaylist" data-arg="${p.id}">
          ${playlistCoverHtml(p)}
          <b>${p.name}</b>
          <small>${p.ids.length} tracks · ${state.pinned.has(p.id) ? 'Pinned' : p.desc}</small>
        </button>`,
      )
      .join('')}</div>`
  } else if (state.libTab === 'albums') {
    const filtered = ALBUMS.filter(
      (a) =>
        (a.name + ' ' + a.artist).toLowerCase().includes(q) &&
        (!state.libLikedOnly || a.ids.some((id) => state.liked.has(id))),
    )
    content = `<div class="grid-2">${filtered
      .map(
        (a) => `<button class="card-tile" data-act="openAlbum" data-arg="${a.id}">
          <span class="art" style="${artPos(a.art)}"></span>
          <b>${a.name}</b>
          <small>${a.artist} · ${a.year}</small>
        </button>`,
      )
      .join('')}</div>`
  } else if (state.libTab === 'artists') {
    const filtered = ARTISTS.filter((a) => a.name.toLowerCase().includes(q))
    content = filtered
      .map(
        (a) => `<button class="artist-list-item" data-act="openArtist" data-arg="${a.name}">
          <span class="art" style="${artPos(a.art)}"></span>
          <span class="artist-list-item-meta">
            <b>${a.name}</b>
            <small>${a.tag} · ${a.tracks.length} tracks</small>
          </span>
          ${ic('chevron-right', 'sm')}
        </button>`,
      )
      .join('')
  } else {
    const filtered = TRACKS.filter(
      (t) =>
        (t.title + ' ' + t.artist + ' ' + t.album).toLowerCase().includes(q) &&
        (!state.libLikedOnly || state.liked.has(t.id)),
    )
    content = filtered.map((t, i) => renderNumRow(t, i + 1, t.id === currentTrack().id)).join('')
  }

  return `<div class="view-scroll">
    <div class="page-head">
      <h1>Library</h1>
      <button class="ico-btn bordered" data-act="toast" data-arg="Новый плейлист" aria-label="Создать">${ic('plus')}</button>
    </div>
    <div class="u-tabs">
      ${tabs.map(([id, label]) => `<button data-act="libTab" data-arg="${id}" aria-pressed="${state.libTab === id}">${label}</button>`).join('')}
    </div>
    <div class="filter-row">
      <label class="search-box">${ic('search')}<input type="search" data-input="libQuery" value="${state.libQuery}" placeholder="Filter library…"></label>
      <button class="like-filter-btn" data-act="libLiked" aria-pressed="${state.libLikedOnly}" aria-label="Только лайки">
        ${ic('heart', state.libLikedOnly ? 'sm heart is-filled' : 'sm heart')}
      </button>
    </div>
    ${content}
  </div>`
}

/* ===========================
   4. ALBUM / PLAYLIST DETAIL
   =========================== */
function renderNumRow(t, idx, isActive) {
  return `<div class="num-row ${isActive ? 'is-active' : ''}">
    <button style="display:flex;align-items:center;gap:10px;flex:1;min-width:0;text-align:left" data-act="playTrackRelease" data-arg="${t.id}">
      <span class="num-idx">${isActive ? eqHtml(state.playing) : String(idx).padStart(2, '0')}</span>
      <span class="num-meta">
        <b>${t.title}</b>
        <small>${t.artist} · ${fmt(t.dur)}</small>
      </span>
    </button>
    <button class="row-more-btn" data-act="sheet" data-arg="trackMenu" aria-label="Меню">${ic('ellipsis', 'sm')}</button>
  </div>`
}

function renderDetailScreen(kind) {
  const isPl = kind === 'playlist'
  const obj = isPl ? getPlaylist(state.openPlaylistId) : getAlbum(state.openAlbumId)
  const q = state.albumFilter.trim().toLowerCase()
  const trackIds = obj.ids.filter((id) => {
    if (!q) return true
    const t = TRACKS[id]
    return (t.title + ' ' + t.artist).toLowerCase().includes(q)
  })
  const curId = currentTrack().id
  const kicker = isPl
    ? `PLAYLIST · ${obj.ids.length} TRACKS`
    : `ALBUM · ${obj.ids.length} SONGS · ${obj.year}`

  return `<div class="view-scroll">
    <div class="detail-topbar">
      <button class="ico-btn" data-act="back" aria-label="Назад">${ic('chevron-left', 'lg')}</button>
      <button class="ico-btn" data-act="toggleAlbumFilter" aria-label="Поиск">${ic('search', 'sm')}</button>
    </div>
    ${
      state.albumFilterOpen
        ? `<div class="filter-row">
            <label class="search-box">${ic('search')}<input type="search" data-input="albumFilter" value="${state.albumFilter}" placeholder="Filter tracks…"></label>
          </div>`
        : ''
    }
    <div class="detail-hero">
      <div class="detail-hero-cover">
        ${isPl ? playlistCoverHtml(obj, true) : `<span class="art" style="${artPos(obj.art)}"></span>`}
      </div>
      <div class="detail-hero-info">
        <span class="detail-kicker">${kicker}</span>
        <h1>${obj.name}</h1>
        ${
          isPl
            ? `<span class="detail-sub-link" style="border:0">${obj.desc}</span>`
            : `<button class="detail-sub-link" data-act="openArtist" data-arg="${obj.artist}">${obj.artist}</button>`
        }
        <div class="detail-mini-actions">
          <button class="mini-act-btn" data-act="seedFrom" data-arg="${obj.id}" title="Flow отсюда" aria-label="Flow отсюда">${ic('radio', 'sm')}</button>
          ${
            isPl
              ? `<button class="mini-act-btn ${obj.customArt !== null ? 'is-active' : ''}" data-act="togglePlCover" data-arg="${obj.id}" title="${obj.customArt !== null ? 'Убрать картинку (2×2 треков)' : 'Указать свою картинку (Постер)'}" aria-label="Обложка плейлиста">${ic('image', 'sm')}</button>`
              : ''
          }
          <button class="mini-act-btn" data-act="toast" data-arg="Скачивание запущено" title="Скачать" aria-label="Скачать">${ic('download', 'sm')}</button>
          <button class="mini-act-btn ${state.pinned.has(obj.id) ? 'is-active' : ''}" data-act="pin" data-arg="${obj.id}" title="Закрепить" aria-label="Закрепить">${ic('pin', 'sm')}</button>
          <button class="mini-act-btn" data-act="sheet" data-arg="trackMenu" aria-label="Ещё">${ic('ellipsis', 'sm')}</button>
        </div>
      </div>
    </div>

    <div class="detail-cta-row">
      <button class="cta-btn primary" data-act="playCollection" data-arg="${kind}">
        ${ic('play', 'sm fill')}<span>Play</span>
      </button>
      <button class="cta-btn secondary" data-act="shuffleCollection" data-arg="${kind}">
        ${ic('shuffle', 'sm')}<span>Shuffle</span>
      </button>
    </div>

    <div>
      ${trackIds.map((id, i) => renderNumRow(TRACKS[id], i + 1, id === curId)).join('')}
    </div>
  </div>`
}

/* ===========================
   5. ARTIST (EDITORIAL)
   =========================== */
function renderArtistScreen() {
  const artist = getArtist(state.openArtistName)
  const curId = currentTrack().id

  return `<div class="view-scroll">
    <div class="detail-topbar">
      <button class="ico-btn" data-act="back" aria-label="Назад">${ic('chevron-left', 'lg')}</button>
      <button class="ico-btn" data-act="toast" data-arg="Правило артиста" aria-label="Правило артиста">${ic('shield', 'sm')}</button>
    </div>
    <div class="artist-hero-editorial">
      <div style="min-width:0;flex:1">
        <span class="detail-kicker">${artist.tag}</span>
        <h1>${artist.name}</h1>
        <small class="artist-hero-sub">${artist.tracks.length} tracks · ${artist.albums.length} ${artist.albums.length === 1 ? 'release' : 'releases'}</small>
      </div>
      <span class="art" style="${artPos(artist.art)}"></span>
    </div>

    <div class="artist-actions-bar">
      <button class="cta-btn primary" data-act="playArtist">${ic('play', 'sm fill')}<span>Play</span></button>
      <button class="cta-btn secondary" data-act="seedFrom" data-arg="${artist.name}">${ic('radio', 'sm')}<span>Flow</span></button>
      <button class="cta-btn secondary" data-act="shuffleArtist" aria-label="Shuffle">${ic('shuffle', 'sm')}</button>
    </div>

    <div class="section-kicker">Top tracks</div>
    <div>
      ${artist.tracks.map((id, i) => renderNumRow(TRACKS[id], i + 1, id === curId)).join('')}
    </div>

    <div class="section-kicker">Releases</div>
    <div class="albums-strip">
      ${artist.albums
        .map((aid) => {
          const al = getAlbum(aid)
          return `<button class="album-mini" data-act="openAlbum" data-arg="${al.id}">
            <span class="art" style="${artPos(al.art)}"></span>
            <b>${al.name}</b>
            <small>${al.year}</small>
          </button>`
        })
        .join('')}
    </div>
  </div>`
}

/* ===========================
   6. SEARCH
   =========================== */
function renderSearchScreen() {
  const q = state.searchQuery.trim().toLowerCase()
  const matches = TRACKS.filter((t) => !q || (t.title + ' ' + t.artist + ' ' + t.album).toLowerCase().includes(q))

  return `<div class="view-scroll">
    <div class="page-head">
      <h1>Search</h1>
    </div>
    <div class="filter-row" style="border-top:1px solid var(--line)">
      <label class="search-box">${ic('search')}<input type="search" data-input="searchQuery" value="${state.searchQuery}" placeholder="Track, artist or album…"></label>
    </div>
    <div class="u-tabs" style="border-top:0">
      <button data-act="searchTab" data-arg="library" aria-pressed="${state.searchTab === 'library'}">In Library</button>
      <button data-act="searchTab" data-arg="online" aria-pressed="${state.searchTab === 'online'}">Online Sources</button>
    </div>
    ${
      !q
        ? `<div class="section-kicker">Recent queries</div>
           <div class="chip-row">${state.recentSearches.map((s) => `<button class="chip" data-act="pickSearch" data-arg="${s}">${s}</button>`).join('')}</div>`
        : ''
    }
    <div class="section-kicker">${state.searchTab === 'online' ? 'SoundCloud · YT Music · Subsonic' : `${matches.length} tracks`}</div>
    <div>
      ${matches.slice(0, 7).map((t, i) => renderNumRow(t, i + 1, t.id === currentTrack().id)).join('')}
    </div>
  </div>`
}

/* ===========================
   IN-PHONE SHEETS
   =========================== */
function renderSheet(slot) {
  if (!slot.sheet) return ''
  let title = ''
  let body = ''

  if (slot.sheet === 'modes') {
    title = 'Flow Mode'
    body = MODES.map(
      (m, i) => `<button class="sheet-opt ${i === state.modeIdx ? 'is-selected' : ''}" data-act="setMode" data-arg="${i}">
        ${ic(m.icon)}
        <span class="sheet-opt-meta"><b>${m.name}</b><small>${m.desc}</small></span>
        ${i === state.modeIdx ? ic('check', 'sm') : ''}
      </button>`,
    ).join('')
  } else if (slot.sheet === 'seeds') {
    title = 'Seed Source'
    body = SEEDS.map(
      (s) => `<button class="sheet-opt ${!state.customSeed && s.id === state.seedId ? 'is-selected' : ''}" data-act="setSeed" data-arg="${s.id}">
        ${ic(s.icon)}
        <span class="sheet-opt-meta"><b>${s.name}</b><small>${s.sub}</small></span>
        ${!state.customSeed && s.id === state.seedId ? ic('check', 'sm') : ''}
      </button>`,
    ).join('')
  } else if (slot.sheet === 'queue') {
    title = `Queue · ${state.queue.length}`
    body = state.queue
      .map((entry, idx) => {
        const tr = TRACKS[entry.id]
        const cur = idx === state.qIndex
        return `<button class="sheet-opt ${cur ? 'is-selected' : ''}" data-act="jumpQ" data-arg="${idx}">
          <span class="art" style="width:34px;height:34px;${artPos(tr.art)}"></span>
          <span class="sheet-opt-meta"><b>${tr.title}</b><small>${tr.artist} · ${entry.from}</small></span>
          ${cur ? eqHtml(state.playing) : `<span class="q-row-dur">${fmt(tr.dur)}</span>`}
        </button>`
      })
      .join('')
  } else if (slot.sheet === 'trackMenu') {
    const t = currentTrack()
    const albumObj = ALBUMS.find((a) => a.name === t.album) || ALBUMS[0]
    title = t.title
    body = [
      ['like', `${t.id}`, 'heart', state.liked.has(t.id) ? 'Remove from Favorites' : 'Add to Favorites'],
      ['openArtist', t.artist, 'mic', `Go to artist · ${t.artist}`],
      ['openAlbum', albumObj.id, 'disc-3', `Go to album · ${t.album}`],
      ['toast', 'Added next in queue', 'list-end', 'Play next'],
      ['toast', 'Tuned away from this track', 'heart-off', 'Less like this'],
    ]
      .map(
        ([act, arg, iconName, label]) =>
          `<button class="sheet-opt" data-act="${act}" data-arg="${arg}">
            ${ic(iconName, 'sm')}<span class="sheet-opt-meta"><b>${label}</b></span>
          </button>`,
      )
      .join('')
  }

  return `<div class="sheet-backdrop" data-act="closeSheet">
    <div class="sheet-panel" data-stop="1">
      <div class="sheet-head">
        <strong>${title}</strong>
        <button class="ico-btn" data-act="closeSheet" aria-label="Закрыть">${ic('x', 'sm')}</button>
      </div>
      <div class="sheet-scroll">${body}</div>
    </div>
  </div>`
}

/* ===========================
   PHONE COMPOSITOR
   =========================== */
function renderPhone(slot) {
  const screen = slot.screen
  let content = ''
  let showDock = true
  let navTab = 'flow'

  if (screen === 'flow') {
    content = renderFlowScreen(slot)
    navTab = 'flow'
  } else if (screen === 'now') {
    content = renderNowScreen()
    showDock = false
  } else if (screen === 'library') {
    content = renderLibraryScreen()
    navTab = 'library'
  } else if (screen === 'playlist') {
    content = renderDetailScreen('playlist')
    navTab = 'library'
  } else if (screen === 'album') {
    content = renderDetailScreen('album')
    navTab = 'library'
  } else if (screen === 'artist') {
    content = renderArtistScreen()
    navTab = 'library'
  } else if (screen === 'search') {
    content = renderSearchScreen()
    navTab = 'search'
  }

  const showMini = showDock && screen !== 'flow'

  return `<div class="phone-slot" data-slot-id="${slot.id}">
    <div class="slot-meta">
      <strong>${slot.label}</strong>
      <span>${screen}</span>
    </div>
    <div class="phone" data-slot="${slot.id}">
      ${statusBarHtml()}
      <div class="phone-body">
        ${content}
      </div>
      ${showMini ? miniPlayerHtml() : ''}
      ${showDock ? bottomNavHtml(navTab) : '<div class="home-indicator"><i></i></div>'}
      ${renderSheet(slot)}
      ${state.toast ? `<div class="phone-toast">${state.toast}</div>` : ''}
    </div>
  </div>`
}

function renderAll(preserveFocus = false) {
  let focusInfo = null
  if (preserveFocus && document.activeElement?.dataset?.input) {
    focusInfo = {
      key: document.activeElement.dataset.input,
      slot: document.activeElement.closest('.phone')?.dataset?.slot,
      pos: document.activeElement.selectionStart,
    }
  }

  document.getElementById('stage').innerHTML = state.slots.map((slot) => renderPhone(slot)).join('')

  requestAnimationFrame(() => {
    document.querySelectorAll('.flow-queue-scroll').forEach((sc) => {
      const slot = findSlot(sc.dataset.queueScroll)
      const curRow = sc.querySelector('[data-current-row="1"]')
      if (curRow && slot && !slot.scrolledAway) {
        sc.scrollTop = Math.max(0, curRow.offsetTop - 28)
      }
      sc.onscroll = () => {
        if (!curRow || !slot) return
        const target = Math.max(0, curRow.offsetTop - 28)
        const away = Math.abs(sc.scrollTop - target) > 68
        if (away !== slot.scrolledAway) {
          slot.scrolledAway = away
          const head = sc.previousElementSibling
          if (head && head.classList.contains('flow-queue-head')) {
            head.lastElementChild.outerHTML = away
              ? `<button class="queue-jump-btn" data-act="toCurrent">To current</button>`
              : `<span>↑ history · ↓ next</span>`
          }
        }
      }
    })
  })

  if (focusInfo) {
    const sel = focusInfo.slot
      ? `.phone[data-slot="${focusInfo.slot}"] [data-input="${focusInfo.key}"]`
      : `[data-input="${focusInfo.key}"]`
    const el = document.querySelector(sel)
    if (el) {
      el.focus()
      try {
        el.setSelectionRange(focusInfo.pos, focusInfo.pos)
      } catch {}
    }
  }
}

function stepQueue(delta) {
  state.qIndex = (state.qIndex + delta + state.queue.length) % state.queue.length
  state.elapsed = 0
  state.playing = true
  renderAll()
}

function handleAction(act, arg, slot, phoneEl) {
  switch (act) {
    case 'nav':
      slot.prevScreen = slot.screen
      slot.screen = arg
      slot.sheet = null
      renderAll()
      break
    case 'openNow':
      slot.prevScreen = slot.screen
      slot.screen = 'now'
      slot.sheet = null
      renderAll()
      break
    case 'closeNow':
      slot.screen = slot.prevScreen && slot.prevScreen !== 'now' ? slot.prevScreen : 'flow'
      renderAll()
      break
    case 'back':
      slot.screen = 'library'
      renderAll()
      break
    case 'openPlaylist':
      state.openPlaylistId = arg
      slot.prevScreen = slot.screen
      slot.screen = 'playlist'
      slot.sheet = null
      renderAll()
      break
    case 'openAlbum':
      state.openAlbumId = arg
      slot.prevScreen = slot.screen
      slot.screen = 'album'
      slot.sheet = null
      renderAll()
      break
    case 'openArtist':
      state.openArtistName = arg
      slot.prevScreen = slot.screen
      slot.screen = 'artist'
      slot.sheet = null
      renderAll()
      break
    case 'toggle':
      state.playing = !state.playing
      renderAll()
      break
    case 'prev':
      stepQueue(-1)
      showToast(`◀ ${currentTrack().title}`)
      break
    case 'next':
      stepQueue(1)
      showToast(`▶ ${currentTrack().title}`)
      break
    case 'like': {
      const id = Number(arg)
      if (state.liked.has(id)) {
        state.liked.delete(id)
        showToast('Removed from Favorites')
      } else {
        state.liked.add(id)
        showToast('Added to Favorites')
      }
      renderAll()
      break
    }
    case 'pin':
      if (state.pinned.has(arg)) state.pinned.delete(arg)
      else state.pinned.add(arg)
      showToast(state.pinned.has(arg) ? 'Pinned' : 'Unpinned')
      renderAll()
      break
    case 'togglePlCover': {
      const pl = getPlaylist(arg)
      if (pl.customArt !== null && pl.customArt !== undefined) {
        pl.customArt = null
        showToast('No image → 2×2 track covers')
      } else {
        pl.customArt = pl.defaultCustomArt ?? pl.arts[0]
        showToast('Custom image → Poster')
      }
      renderAll()
      break
    }
    case 'contextLeft':
      if (state.context === 'flow') {
        state.boostOn = !state.boostOn
        showToast(state.boostOn ? '⚡ Boost active' : 'Boost off')
      } else {
        state.shuffleOn = !state.shuffleOn
        showToast(state.shuffleOn ? '🔀 Shuffle on' : 'Shuffle off')
      }
      renderAll()
      break
    case 'loop':
      state.loopOn = !state.loopOn
      showToast(state.loopOn ? '🔁 Repeat track: On' : 'Repeat off')
      renderAll()
      break
    case 'sheet':
      slot.sheet = arg
      renderAll()
      break
    case 'closeSheet':
      slot.sheet = null
      renderAll()
      break
    case 'setMode':
      state.modeIdx = Number(arg)
      state.context = 'flow'
      slot.sheet = null
      showToast(`Mode · ${currentMode().name}`)
      renderAll()
      break
    case 'setSeed':
      state.seedId = arg
      state.customSeed = null
      state.context = 'flow'
      slot.sheet = null
      showToast(`Seed · ${currentSeed().name}`)
      renderAll()
      break
    case 'seedFrom': {
      const preset = SEEDS.find((s) => s.id === arg)
      if (preset) {
        state.seedId = preset.id
        state.customSeed = null
      } else {
        const pl = PLAYLISTS.find((p) => p.id === arg)
        const al = ALBUMS.find((a) => a.id === arg)
        const label = pl ? pl.name : al ? al.name : arg
        const sub = pl ? `Playlist · ${pl.ids.length}` : al ? `Album · ${al.artist}` : 'Artist seed'
        state.customSeed = { id: arg, name: label, sub, icon: pl ? 'list-music' : al ? 'disc-3' : 'mic' }
      }
      state.context = 'flow'
      state.boostOn = false
      showToast(`Flow · ${currentSeed().name}`)
      renderAll()
      break
    }
    case 'jumpQ': {
      state.qIndex = Number(arg)
      const entry = state.queue[state.qIndex]
      const isFlowSrc = ['Flow', 'Discover', 'Forgotten', 'Explore', 'History'].includes(entry?.from)
      state.context = isFlowSrc ? 'flow' : 'release'
      if (!isFlowSrc && entry?.from) state.releaseLabel = entry.from
      state.elapsed = 0
      state.playing = true
      slot.sheet = null
      slot.scrolledAway = false
      renderAll()
      break
    }
    case 'toCurrent': {
      slot.scrolledAway = false
      const sc = phoneEl?.querySelector('.flow-queue-scroll')
      const curRow = sc?.querySelector('[data-current-row="1"]')
      if (sc && curRow) sc.scrollTo({ top: Math.max(0, curRow.offsetTop - 28), behavior: 'smooth' })
      break
    }
    case 'playTrackRelease': {
      const tid = Number(arg)
      const tr = TRACKS[tid]
      const qPos = state.queue.findIndex((x) => x.id === tid)
      if (qPos >= 0) state.qIndex = qPos
      else {
        state.queue.splice(state.qIndex + 1, 0, { id: tid, from: tr.album })
        state.qIndex++
      }
      state.context = 'release'
      state.releaseLabel = `Album · ${tr.album}`
      state.elapsed = 0
      state.playing = true
      renderAll()
      break
    }
    case 'playCollection': {
      const isPl = arg === 'playlist'
      const obj = isPl ? getPlaylist(state.openPlaylistId) : getAlbum(state.openAlbumId)
      state.queue = obj.ids.map((id) => ({ id, from: obj.name }))
      state.qIndex = 0
      state.elapsed = 0
      state.context = 'release'
      state.releaseLabel = `${isPl ? 'Playlist' : 'Album'} · ${obj.name}`
      state.shuffleOn = false
      state.playing = true
      showToast(`Play · ${obj.name}`)
      renderAll()
      break
    }
    case 'shuffleCollection': {
      const isPl = arg === 'playlist'
      const obj = isPl ? getPlaylist(state.openPlaylistId) : getAlbum(state.openAlbumId)
      const shuffled = [...obj.ids].sort(() => Math.random() - 0.5)
      state.queue = shuffled.map((id) => ({ id, from: obj.name }))
      state.qIndex = 0
      state.elapsed = 0
      state.context = 'release'
      state.releaseLabel = `${isPl ? 'Playlist' : 'Album'} · ${obj.name}`
      state.shuffleOn = true
      state.playing = true
      showToast(`Shuffle · ${obj.name}`)
      renderAll()
      break
    }
    case 'playArtist': {
      const ar = getArtist(state.openArtistName)
      state.queue = ar.tracks.map((id) => ({ id, from: ar.name }))
      state.qIndex = 0
      state.elapsed = 0
      state.context = 'release'
      state.releaseLabel = `Artist · ${ar.name}`
      state.shuffleOn = false
      state.playing = true
      showToast(`Play · ${ar.name}`)
      renderAll()
      break
    }
    case 'shuffleArtist': {
      const ar = getArtist(state.openArtistName)
      const shuffled = [...ar.tracks].sort(() => Math.random() - 0.5)
      state.queue = shuffled.map((id) => ({ id, from: ar.name }))
      state.qIndex = 0
      state.elapsed = 0
      state.context = 'release'
      state.releaseLabel = `Artist · ${ar.name}`
      state.shuffleOn = true
      state.playing = true
      showToast(`Shuffle · ${ar.name}`)
      renderAll()
      break
    }
    case 'libTab':
      state.libTab = arg
      renderAll()
      break
    case 'libLiked':
      state.libLikedOnly = !state.libLikedOnly
      renderAll()
      break
    case 'searchTab':
      state.searchTab = arg
      renderAll()
      break
    case 'pickSearch':
      state.searchQuery = arg
      renderAll()
      break
    case 'toggleAlbumFilter':
      state.albumFilterOpen = !state.albumFilterOpen
      renderAll()
      break
    case 'toast':
      slot.sheet = null
      showToast(arg)
      renderAll()
      break
  }
}

/* Global Event Delegation */
let drag = null
let suppressNextClick = false

document.addEventListener('click', (ev) => {
  const wave = ev.target.closest('[data-seek-wave]')
  if (wave) {
    const r = wave.getBoundingClientRect()
    const pct = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width))
    state.elapsed = Math.round(pct * currentTrack().dur)
    renderAll()
    return
  }

  if (ev.target.closest('[data-stop="1"]') && !ev.target.closest('[data-act]')) return

  const btn = ev.target.closest('[data-act]')
  if (!btn) return
  if (suppressNextClick) {
    suppressNextClick = false
    return
  }
  const phoneEl = btn.closest('.phone')
  const slot = (phoneEl && findSlot(phoneEl.dataset.slot)) || state.slots[0]
  handleAction(btn.dataset.act, btn.dataset.arg || '', slot, phoneEl)
})

document.addEventListener('input', (ev) => {
  const key = ev.target.dataset?.input
  if (!key) return
  state[key] = ev.target.value
  renderAll(true)
})

/* Pointer Swipe Gesture (Now Playing Cover, Mini-Player, Flow Cover) */
document.addEventListener('pointerdown', (ev) => {
  const target = ev.target.closest('[data-swipe-now], [data-swipe-mini], [data-swipe-cover]')
  if (!target) return
  if (ev.target.closest('.mini-actions')) return
  const mode = target.dataset.swipeNow ? 'now' : target.dataset.swipeMini ? 'mini' : 'cover'
  const mover =
    mode === 'now'
      ? target.querySelector('.now-cover-strip')
      : mode === 'mini'
        ? target.querySelector('.mini-slide')
        : target.querySelector('.flow-cover-track')
  if (!mover) return
  drag = { target, mover, mode, x0: ev.clientX, y0: ev.clientY, dx: 0, active: false }
})

document.addEventListener('pointermove', (ev) => {
  if (!drag) return
  const dx = ev.clientX - drag.x0
  const dy = ev.clientY - drag.y0
  if (!drag.active) {
    if (Math.abs(dx) < 8) return
    if (Math.abs(dy) > Math.abs(dx)) {
      drag = null
      return
    }
    drag.active = true
    drag.mover.classList.add('is-dragging')
  }
  drag.dx = dx
  if (drag.mode === 'now') {
    const w = drag.target.clientWidth || 300
    const shiftPct = (dx / (w * 3)) * 100
    drag.mover.style.transform = `translateX(calc(-33.3333% + ${shiftPct}%))`
  } else {
    drag.mover.style.transform = `translateX(${dx * 0.65}px)`
  }
})

document.addEventListener('pointerup', () => {
  if (!drag) return
  const d = drag
  drag = null
  d.mover.classList.remove('is-dragging')
  if (d.active) {
    suppressNextClick = true
    if (d.dx < -48) {
      stepQueue(1)
      showToast(`▶ ${currentTrack().title}`)
    } else if (d.dx > 48) {
      stepQueue(-1)
      showToast(`◀ ${currentTrack().title}`)
    } else {
      d.mover.style.transform = ''
    }
    setTimeout(() => { suppressNextClick = false }, 40)
  }
})

document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') {
    let closed = false
    for (const s of state.slots) {
      if (s.sheet) { s.sheet = null; closed = true }
    }
    if (closed) renderAll()
  }
})

/* Live Playback Clock */
setInterval(() => {
  if (!state.playing) return
  const t = currentTrack()
  state.elapsed += 1
  if (state.elapsed >= t.dur) {
    if (state.loopOn) state.elapsed = 0
    else { stepQueue(1); return }
  }
  const pct = t.dur ? Math.min(100, (state.elapsed / t.dur) * 100) : 0
  document.querySelectorAll('[data-elapsed="1"]').forEach((el) => (el.textContent = fmt(state.elapsed)))
  document.querySelectorAll('.mini-player').forEach((el) => el.style.setProperty('--p', `${pct}%`))
  document.querySelectorAll('.waveform').forEach((wf) => {
    const bars = wf.querySelectorAll('.wf-bar')
    bars.forEach((bar, i) => bar.classList.toggle('is-played', i / bars.length <= pct / 100))
  })
}, 1000)

renderAll()
