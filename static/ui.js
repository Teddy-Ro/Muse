import { createSources, sourceShortLabels } from './sources.js'
import { createPrefetcher } from './prefetch.js'
import { coverage, installSession, seek } from './playback.js'
import { createPopover } from './popover.js'

const $ = (s) => document.querySelector(s)
const $$ = (s) => [...document.querySelectorAll(s)]
const audio = $('#audio')
const sheet = $('#sheet')
const note = $('#note')
const ambientEl = $('#ambient')
const popover = createPopover($('#ctxMenu'))

const e = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  )
const icon = (name, cls = '') =>
  `<svg class="i ${name} ${cls}" aria-hidden="true"><use href="/static/icons.svg#${name}"/></svg>`
const btn = (act, ic, text = '', cls = '', id = '', title = '') =>
  `<button data-act="${act}" data-id="${e(id)}" class="${cls}" ${title ? 'title="' + e(title) + '" aria-label="' + e(title) + '"' : ''}>${ic ? icon(ic) : ''}${text}</button>`
const ib = (act, ic, title, id = '', cls = '') => btn(act, ic, '', 'icon-btn ' + cls, id, title)
const fmtTime = (s) =>
  !Number.isFinite(s) ? '0:00' : Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0')
const pad2 = (n) => String(n).padStart(2, '0')
const titleOf = (t) => t.artist + ' — ' + t.title
const coverStyle = (url) => (url ? `--cover-img:url('${e(url)}')` : '')
const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`
const sourceIcon = (k) =>
  k === 'liked'
    ? 'heart'
    : k === 'list' || k === 'playlist'
      ? 'list-music'
      : k === 'vibe' || k === 'preset'
        ? 'sparkles'
        : k === 'artist'
          ? 'mic'
          : k === 'album'
            ? 'disc-3'
            : k === 'track'
              ? 'music-2'
              : k === 'flow'
                ? 'radio'
                : k === 'search'
                  ? 'search'
                  : k === 'history'
                    ? 'history'
                    : k === 'manual'
                      ? 'list-end'
                      : 'layers'
const tagSource = (t, src) => ({
  ...t,
  queueSource: src || t.queueSource || { type: 'library', name: 'Library', id: null },
})
const sourceKey = (src) => (src ? `${src.type}:${src.id ?? src.name}` : 'library:Library')
const queueDividerLabel = (src) => {
  if (!src) return 'Queue'
  if (src.type === 'manual') return src.name || 'Added to queue'
  return `From: ${src.name}`
}

let brandMarkSeq = 0
function brandMark(withWord = false) {
  const mid = `mv-${++brandMarkSeq}`
  return `<span class="brand-mark" aria-label="Muse"><svg class="mark-svg" viewBox="0 0 64 64" fill="none" aria-hidden="true">
    <defs><mask id="${mid}" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64"><rect width="64" height="64" fill="#ffffff"/><circle cx="32" cy="32" r="3.1" fill="#000000"/></mask></defs>
    <g mask="url(#${mid})">
      <circle cx="32" cy="32" r="25.5" fill="#111110" stroke="#f4f3ef" stroke-width="2.2"/>
      <circle cx="32" cy="32" r="21.2" fill="none" stroke="#f4f3ef" stroke-opacity="0.14" stroke-width="1"/>
      <circle cx="32" cy="32" r="16.8" fill="none" stroke="#f4f3ef" stroke-opacity="0.14" stroke-width="1"/>
      <path fill="none" stroke="#f4f3ef" stroke-opacity="0.6" stroke-width="1.8" stroke-linecap="round" d="M15.95 20.76A19.6 19.6 0 0 1 30.29 12.47"/>
      <path fill="none" stroke="#f4f3ef" stroke-opacity="0.6" stroke-width="1.8" stroke-linecap="round" d="M48.05 43.24A19.6 19.6 0 0 1 33.71 51.53"/>
      <path fill="none" stroke="#f4f3ef" stroke-opacity="0.34" stroke-width="1.3" stroke-linecap="round" d="M20.85 21.96A15 15 0 0 1 28.37 17.45"/>
      <path fill="none" stroke="#f4f3ef" stroke-opacity="0.34" stroke-width="1.3" stroke-linecap="round" d="M43.15 42.04A15 15 0 0 1 35.63 46.55"/>
    </g>
    <circle cx="32" cy="32" r="10.2" fill="#e63946" mask="url(#${mid})"/>
  </svg>${withWord ? '<span class="brand-word">Muse</span>' : ''}</span>`
}

const navItems = [
  ['listen', 'audio-lines', 'Listen'],
  ['flow', 'compass', 'Flow'],
  ['map', 'orbit', 'Карта'],
  ['library', 'library', 'Library'],
  ['history', 'history', 'History'],
]

const VIBE_COLORS = [
  '#e63946',
  '#4ea8de',
  '#52c480',
  '#f4a261',
  '#a78bfa',
  '#2ec4b6',
  '#e9c46a',
  '#f472b6',
  '#60a5fa',
  '#fb7185',
  '#34d399',
  '#c084fc',
  '#fbbf24',
  '#38bdf8',
]
const vibeColor = (idx) => VIBE_COLORS[Math.abs(Number(idx) || 0) % VIBE_COLORS.length]

const modes = {
  mix: ['Flow', 'Favorites and fresh picks tuned to your taste', 'audio-lines'],
  new: ['Discover', 'Unfamiliar music close to your taste', 'compass'],
  forgotten: ['Forgotten', 'Older likes you have not heard in a while', 'history'],
  venture: ['Explore', 'Step beyond your usual artists, eras, and genres', 'orbit'],
}

const models = {
  taste: 'Personal taste',
  sound: 'Audio profile',
  related: 'ListenBrainz',
  lists: 'Playlists',
  session: 'Current session',
  mood: 'Filters & mood',
  social: 'Similar listeners',
}

const actions = {
  like: 'Like',
  unlike: 'Remove like',
  dislike: 'Dislike',
  more: 'More like this',
  less: 'Less like this',
  later: 'Not the mood',
  known: 'Already know',
  report: 'Suspected AI',
  unreport: 'Clear AI flag',
  restore: 'Restore to Flow',
  finish: 'Finished',
  skip: 'Skipped',
  repeat: 'Repeated',
}

const sources = {
  all: 'Entire library',
  liked: 'Favorites',
  recent: 'Recent',
  vibe: 'Мой вайб',
  preset: 'Настроение',
  album: 'Album',
  artist: 'Artist',
  track: 'Track',
  list: 'Playlist',
}

const scales = {
  novelty: 'Unfamiliar music',
  similarity: 'Sound similarity',
  explore: 'Exploration',
  recent: 'Recent influence',
  popularity: 'Popularity',
  energy: 'Energy',
  valence: 'Mood',
  familiar: 'Familiarity after play',
  ai: 'AI suspicion threshold',
  likeBoost: 'Like weight',
  skipPenalty: 'Skip penalty',
  dislikePenalty: 'Dislike penalty',
  repeatBoost: 'Repeat boost',
  sessionBoost: 'Session influence',
}

const VOCAL_OPTIONS = [
  ['', 'Any'],
  ['Мужской', 'Male'],
  ['Женский', 'Female'],
  ['Инструментал', 'Instrumental'],
]

let state
let c
let page = 'listen'
let libTab = 'playlists' // 'playlists' | 'albums' | 'artists' | 'tracks'
let libLikedOnly = true
let kind = 'liked'
let pid = ''
let activeAlbum = null // { name, artist, year, cover, count }
let activeArtist = null // { name, cover, count }
let query = ''
let searchQuery = ''
let searchTab = 'library' // 'library' | 'online'
let searchRows = []
let searchMore = false
let onlineRows = []
let onlineRendered = 0
let onlineError = ''
let onlineLoading = false
let albumCards = []
let artistCards = []
let historyRows = []
let historyMore = false
let historyFilter = 'all'
let settingsTab = 'general' // 'general' | 'analytics'
let analysisData = null
let sidePlTab = 'pinned' // 'pinned' | 'recent'
let playContext = { type: 'flow', name: 'Flow', id: null }

let current = null
let queue = []
let past = []
let context = []
let waveMode = false
let entries = []
let lookup = new Map()
let more = false
let gen = 0
let playGen = 0
let playLogged = false
let offset = 0
let timer
let trackTimer = 0
let saveDelay
let draft
let scrollObserver = null
let loadingMore = false
let searchSeq = 0
let justShuffled = false
let shuffleTimer = null
let liveVibe = null
let vibesList = []
let editingVibeId = null
let mapData = null
let mapSelected = null
let mapCleanup = null
let loadingCurrent = false
let customPresetVector = null
let customPresetLabel = ''
let mapNodes = []
let mapRegions = []
let mapRoute = []
let mapDrawing = false
let mapArtistLimit = 2
let mapSearchText = ''
let mapDesktopPlayer = true

const ROUTE_SVG = `<svg class="i route" viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="18" r="3"/><circle cx="19" cy="6" r="3"/><path d="M8 18h10a3 3 0 0 0 0-6H6a3 3 0 0 1 0-6h10"/></svg>`
const UNDO_SVG = `<svg class="i undo" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5v7h7M3 12l5-5a8 8 0 1 1 1 12"/></svg>`

const preparingIds = new Set()
const failedIds = new Set()
const streamingPolls = new Map()
const isMac = /mac/i.test(navigator.platform || navigator.userAgent || '')

const loadLS = (k, fallback) => {
  try {
    return JSON.parse(localStorage.getItem(k)) ?? fallback
  } catch {
    return fallback
  }
}
const saveLS = (k, v) => {
  try {
    localStorage.setItem(k, JSON.stringify(v))
  } catch {
    /* Storage unavailable. */
  }
}

let searchHistory = loadLS('f_search_hist', [])
let pinnedLists = new Set(loadLS('f_pinned_lists', []))
let recentLists = loadLS('f_recent_lists', [])
let recentListTimes = loadLS('f_recent_list_times', {})

function toast(msg) {
  clearTimeout(timer)
  ;(sheet.open ? sheet : document.body).append(note)
  note.hidden = false
  note.textContent = msg
  timer = setTimeout(() => (note.hidden = true), 3400)
}

function modal(title, html, footer = '') {
  popover.close()
  document.body.append(note)
  note.hidden = true
  sheet.innerHTML = `<div class="dhead"><h2 class="ellipsis">${e(title)}</h2>${ib('close', 'x', 'Close')}</div><div class="dbody">${html}</div>${footer ? '<div class="dfoot">' + footer + '</div>' : ''}`
  if (!sheet.open) sheet.showModal()
  sheet.scrollTop = 0
}

async function api(path, body) {
  const upload = body instanceof FormData
  const r = await fetch(
    '/api/' + path,
    body === undefined
      ? {}
      : {
          method: 'POST',
          keepalive: path === 'event',
          headers: { 'X-Wave': '1', ...(!upload ? { 'Content-Type': 'application/json' } : {}) },
          body: upload ? body : JSON.stringify(body),
        },
  )
  if (!r.headers.get('content-type')?.includes('application/json'))
    throw Error('Server did not respond · ' + r.status)
  const j = await r.json()
  if (!r.ok) {
    if (r.status === 401) login()
    throw Error(j.error || 'Server error')
  }
  return j
}

const run = (fn) =>
  Promise.resolve()
    .then(fn)
    .catch((err) => toast(err.message))

function login() {
  modal(
    'Sign in to Muse',
    `<div class="stack" style="align-items:center;padding:8px 0">${brandMark(true)}</div>
    <form id="login" class="stack"><label class="field">Password<input type="password" required id="pass" autocomplete="current-password"></label><button class="primary" style="width:100%">Sign in</button></form>`,
  )
  $('.dhead button').hidden = true
  $('#login').onsubmit = (evt) => {
    evt.preventDefault()
    run(async () => {
      await api('login', { password: $('#pass').value })
      sheet.close()
      await start()
    })
  }
}

const remember = (rows) => rows.forEach((t) => lookup.set(t.id, t))

function disconnectScroll() {
  if (scrollObserver) {
    scrollObserver.disconnect()
    scrollObserver = null
  }
  loadingMore = false
}

function sentinelHtml(hasMore) {
  return hasMore ? `<div class="scroll-sentinel" data-sentinel>${icon('loader', 'spin')}<span>Loading…</span></div>` : ''
}

function attachInfiniteScroll(onLoadMore) {
  disconnectScroll()
  const el = $('[data-sentinel]')
  if (!el) return
  el.innerHTML = ''
  scrollObserver = new IntersectionObserver(
    (items) => {
      if (!items.some((x) => x.isIntersecting) || loadingMore) return
      loadingMore = true
      el.innerHTML = `${icon('loader', 'spin')}<span>Loading…</span>`
      run(async () => {
        try {
          await onLoadMore()
        } finally {
          loadingMore = false
        }
      })
    },
    { rootMargin: '320px 0px' },
  )
  scrollObserver.observe(el)
}

function availState(t) {
  if (preparingIds.has(t.id) || t.storage === 'streaming') return 'loading'
  if (failedIds.has(t.id)) return 'failed'
  if (t.storage === 'file' || t.storage === 'cache') return 'device'
  if (t.storage === 'gdrive') return 'gdrive'
  if (t.storage === 'cloud' || t.storage === 'stream' || t.playable) return 'server'
  return 'missing'
}

function availIcon(t, clickable = true) {
  const st = availState(t)
  if (st === 'loading') {
    return `<span class="avail loading" title="Downloading…"><svg viewBox="0 0 16 16" fill="none" class="spin"><circle cx="8" cy="8" r="5.5" stroke="currentColor" stroke-width="1.5" stroke-dasharray="22 14" stroke-linecap="round"/></svg></span>`
  }
  if (st === 'device') {
    return `<span class="avail device" title="Cached on device"><svg viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="6" stroke="#f4f3ef" stroke-width="1.45"/><path d="M5.4 8.2L7.1 9.9L10.8 6.2" stroke="#f4f3ef" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`
  }
  if (st === 'gdrive') {
    return `<span class="avail gdrive" title="В архиве Google Drive">${icon('cloud')}</span>`
  }
  if (st === 'server') {
    return `<span class="avail server" title="Available on server"><svg viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="6" stroke="#f4f3ef" stroke-width="1.45"/></svg></span>`
  }
  if (st === 'failed') {
    const inner = `<svg viewBox="0 0 16 16" fill="none"><path d="M4.6 4.6L11.4 11.4M11.4 4.6L4.6 11.4" stroke="#b55b5b" stroke-width="1.6" stroke-linecap="round"/></svg>`
    return clickable
      ? `<button class="avail failed avail-btn" data-act="prepare" data-id="${t.id}" title="Download failed — retry" aria-label="Retry download">${inner}</button>`
      : `<span class="avail failed" title="Download failed">${inner}</span>`
  }
  const dlSvg = `<svg viewBox="0 0 16 16" fill="none"><path d="M8 2.8v7.6M5 7.6L8 10.6l3-3M3.2 13.2h9.6" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg>`
  return clickable
    ? `<button class="avail missing avail-btn" data-act="prepare" data-id="${t.id}" title="Download track" aria-label="Download track">${dlSvg}</button>`
    : `<span class="avail missing" title="Not downloaded">${dlSvg}</span>`
}

function coverEl(t, opts = {}) {
  const { interactive = false, currentTrackFlag = false } = opts
  const loading = preparingIds.has(t.id) || t.storage === 'streaming'
  const cls = ['cover', !t.cover ? 'no-cover' : ''].filter(Boolean).join(' ')
  const overlay = interactive
    ? `<span class="cover-overlay ${loading ? 'is-loading' : ''}">${icon(
        loading ? 'loader' : !t.playable ? 'music-2' : currentTrackFlag && !audio.paused ? 'audio-lines' : 'play',
        loading ? 'spin' : '',
      )}</span>`
    : ''
  return `<span class="${cls}" style="${coverStyle(t.cover)}">${!t.cover ? icon('music-2') : ''}${overlay}</span>`
}

function sourceName() {
  if (c.source === 'preset') {
    if (c.seed === 'custom' && customPresetLabel) return customPresetLabel
    const found = (state.clapPresets || []).find((p) => String(p.id) === String(c.seed))
    return found ? found.name : sources.preset
  }
  if (c.source === 'vibe') {
    const allVibes = vibesList.length ? vibesList : state.vibes || []
    const found = allVibes.find((v) => String(v.id) === String(c.seed))
    return found ? found.name : sources.vibe
  }
  if (c.source === 'album') {
    const raw = String(c.seed || '')
    return raw.includes('\n') ? raw.split('\n', 2)[1] : raw || sources.album
  }
  return (
    {
      list: state.lists.find((l) => l.id == c.seed)?.name,
      track: lookup.get(+c.seed)?.title,
      artist: c.seed,
    }[c.source] || sources[c.source]
  )
}

function renderLiveVibeChip() {
  if (!waveMode || !liveVibe?.active || !liveVibe?.label) return ''
  const text = liveVibe.label.startsWith('Вайб') ? liveVibe.label : `Вайб: ${liveVibe.label}`
  return `<div class="vibe-chip" title="Живой вайб сессии">
    <span class="vibe-chip-dot" aria-hidden="true"></span>
    <span class="vibe-chip-text ellipsis">${e(text)}</span>
    <button class="vibe-chip-reset" data-act="resetVibe" title="Сбросить вайб сессии" aria-label="Сбросить вайб сессии">${icon('x')}</button>
  </div>`
}

function syncListenQueueAndVibe() {
  if (page !== 'listen') return
  const slot = $('#liveVibeSlot')
  if (slot) slot.innerHTML = renderLiveVibeChip()
  const list = $('#queueScroll .track-list')
  if (list) {
    const pastSlice = past.slice(-20)
    const hasAny = pastSlice.length > 0 || Boolean(current) || queue.length > 0
    if (hasAny) list.innerHTML = renderQueueItemsHtml(pastSlice, current, queue)
  }
}

function syncAmbient() {
  if (page !== 'listen' && page !== 'map' && current?.cover) {
    ambientEl.className = 'ambient-blur'
    ambientEl.innerHTML = `<div class="ambient-blur-img" style="${coverStyle(current.cover)}"></div>`
  } else {
    ambientEl.className = 'ambient-blur is-empty'
    ambientEl.innerHTML = ''
  }
}

function renderSidebar() {
  const navHtml = navItems
    .map(
      ([k, ic, label]) =>
        `<button class="rail-btn ${page === k && !pid ? 'selected' : ''}" data-act="go" data-id="${k}" aria-label="${label}" title="${label}">${icon(ic)}<span>${label}</span></button>`,
    )
    .join('')

  const mobileSearch = `<button class="rail-btn mobile-only-nav ${page === 'search' ? 'selected' : ''}" data-act="go" data-id="search" aria-label="Search">${icon('search')}<span>Search</span></button>`

  const listsToShow =
    sidePlTab === 'pinned'
      ? state.lists.filter((l) => pinnedLists.has(l.id))
      : [...state.lists].sort((a, b) => {
          const ia = recentLists.indexOf(a.id)
          const ib = recentLists.indexOf(b.id)
          return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib)
        })

  const plHtml =
    `<button class="rail-btn ${page === 'library' && kind === 'liked' && !pid ? 'selected' : ''}" data-act="likes">${icon('heart')}<span>Favorites</span><span class="rail-count">${state.stats.likes}</span></button>` +
    (listsToShow.length
      ? listsToShow
          .map(
            (l) =>
              `<button class="rail-btn ${page === 'playlist' && pid == l.id ? 'selected' : ''}" data-act="list" data-id="${l.id}">${icon('list-music')}<span class="ellipsis">${e(l.name)}</span><span class="rail-count">${l.n}</span></button>`,
          )
          .join('')
      : sidePlTab === 'pinned'
        ? `<div class="rail-empty-note">Pin a playlist to keep it here</div>`
        : '')

  const mapSideMini =
    page === 'map' && current && !mapDesktopPlayer
      ? `<div class="rail-map-mini">
          <button class="rail-map-mini-song" data-act="mapExpandPlayer" title="Развернуть плеер">
            ${coverEl(current)}
            <span class="grow"><b class="ellipsis">${e(current.title)}</b><small class="ellipsis">${e(current.artist)}</small></span>
          </button>
          <button class="icon-btn solid" data-act="pause" aria-label="${!audio.paused ? 'Pause' : 'Play'}">${icon(preparingIds.has(current.id) || (loadingCurrent && audio.paused) ? 'loader' : audio.paused ? 'play' : 'pause', preparingIds.has(current.id) || (loadingCurrent && audio.paused) ? 'spin' : '')}</button>
        </div>`
      : ''

  $('#side').innerHTML = `<div class="rail-head">${brandMark(true)}<button class="icon-btn map-rail-dismiss" data-act="mapCloseDrawer" title="Закрыть">${icon('x')}</button></div>
    <button class="rail-search ${page === 'search' ? 'selected' : ''}" data-act="go" data-id="search" aria-label="Search">${icon('search')}<span>Search</span><kbd class="kbd">${isMac ? '⌘K' : 'Ctrl K'}</kbd></button>
    <nav class="rail-nav" aria-label="Main navigation">${navHtml}${mobileSearch}</nav>
    <div class="rail-playlists">
      <div class="rail-section-head">
        <div class="rail-pl-tabs">
          <button class="${sidePlTab === 'pinned' ? 'on' : ''}" data-act="sidePlTab" data-id="pinned">Pinned</button>
          <button class="${sidePlTab === 'recent' ? 'on' : ''}" data-act="sidePlTab" data-id="recent">Recent</button>
        </div>
        ${ib('newlist', 'plus', 'New playlist')}
      </div>
      ${plHtml}
    </div>
    ${mapSideMini}
    <div class="rail-bottom">
      <button class="rail-btn" data-act="import">${icon('plus')}<span>Add music</span></button>
      <button class="rail-btn ${page === 'settings' ? 'selected' : ''}" data-act="go" data-id="settings">${icon('settings')}<span>Settings</span></button>
    </div>`
}

function renderMobileHeader(overHero = false) {
  return `<div class="mobile-head ${overHero ? 'over-hero' : ''}">
    ${brandMark(true)}
    <div class="flex">
      <button class="icon-btn" data-act="go" data-id="search" aria-label="Search">${icon('search')}</button>
      <button class="icon-btn" data-act="go" data-id="settings" aria-label="Settings">${icon('settings')}</button>
    </div>
  </div>`
}

function renderTopbar(root, sub = '', rightHtml = '', rootAct = '') {
  const rootEl = rootAct
    ? `<button class="root crumb-link" data-act="go" data-id="${e(rootAct)}">${e(root)}</button>`
    : `<span class="root">${e(root)}</span>`
  return `${renderMobileHeader(false)}
    <div class="topbar">
      <div class="crumb">${rootEl}${sub ? `<span class="sep">/</span><strong class="ellipsis">${e(sub)}</strong>` : ''}</div>
      <div class="flex">${rightHtml}</div>
    </div>`
}

function renderRow(t, index, opts = {}) {
  const {
    showNum = true,
    showAlbum = true,
    isCurrent = t.id === current?.id,
    isPast = false,
    when = '',
    pickAct = 'pick',
    pickId = t.id,
  } = opts
  const loading = preparingIds.has(t.id) || t.storage === 'streaming'
  const dur = t.meta?.duration ? fmtTime(t.meta.duration) : ''
  const cls = ['row', 'track', isCurrent ? 'is-current current' : '', isPast ? 'is-past' : '']
    .filter(Boolean)
    .join(' ')

  return `<div class="${cls}" data-track="${t.id}" data-idx="${index}" data-show-num="${showNum ? 1 : 0}" data-show-album="${showAlbum ? 1 : 0}" data-is-past="${isPast ? 1 : 0}" data-when="${e(when)}" data-pick-act="${e(pickAct)}" data-pick-id="${e(pickId)}" ${isCurrent ? 'data-current="true"' : ''}>
    <button class="row-pick" data-act="${e(pickAct)}" data-id="${e(pickId)}">
      ${showNum ? `<span class="row-num">${pad2(index + 1)}</span>` : ''}
      ${coverEl(t, { interactive: true, currentTrackFlag: isCurrent })}
      <span class="row-meta">
        <span class="row-title-line">
          <b>${e(t.title)}</b>
          ${isCurrent && !audio.paused && !loading ? '<span class="eq"><i></i><i></i><i></i></span>' : ''}
        </span>
        <small>${e(t.artist)}${!t.playable && t.meta?.youtube && state.permissions.youtube ? ' · YouTube' : ''}</small>
      </span>
    </button>
    ${showAlbum ? `<span class="row-album">${e(t.meta?.album || '')}</span>` : ''}
    ${when ? `<span class="row-when">${e(when)}</span>` : ''}
    ${availIcon(t, true)}
    <time class="row-time badge">${dur}</time>
    <div class="row-acts">
      ${ib(t.liked ? 'unlike' : 'like', 'heart', t.liked ? 'Remove like' : 'Like', t.id, t.liked ? 'liked' : '')}
      ${ib('menu', 'ellipsis', 'More', t.id)}
    </div>
  </div>`
}

function rerenderRowEl(row) {
  const tid = Number(row.dataset.track)
  const t = current?.id === tid ? current : lookup.get(tid)
  if (!t) return
  row.outerHTML = renderRow(t, Number(row.dataset.idx || 0), {
    showNum: row.dataset.showNum !== '0',
    showAlbum: row.dataset.showAlbum !== '0',
    isPast: row.dataset.isPast === '1',
    when: row.dataset.when || '',
    pickAct: row.dataset.pickAct || 'pick',
    pickId: row.dataset.pickId || t.id,
    isCurrent: t.id === current?.id,
  })
}

function syncCurrentRows() {
  for (const row of $$('.row[data-track]')) {
    const isNow = Number(row.dataset.track) === current?.id
    const wasNow = row.classList.contains('is-current')
    if (isNow || wasNow) rerenderRowEl(row)
  }
}

function syncPlaybackUI() {
  syncAmbient()
  renderMiniPlayer()
  if (page === 'listen') renderListen()
  else if (page === 'map') {
    window.__museMapSync?.()
    if (!mapDesktopPlayer) renderSidebar()
  } else syncCurrentRows()
}

function positionQueueAtCurrent(smooth = false) {
  const scrollBox = $('#queueScroll')
  const curRow = scrollBox?.querySelector('[data-current="true"]')
  if (!scrollBox || !curRow) return
  scrollBox.scrollTo({ top: Math.max(0, curRow.offsetTop), behavior: smooth ? 'smooth' : 'instant' })
}

function bindQueueScroll() {
  const scrollBox = $('#queueScroll')
  if (!scrollBox) return
  scrollBox.addEventListener(
    'wheel',
    (ev) => {
      if (Math.abs(ev.deltaY) <= Math.abs(ev.deltaX) || ev.deltaY === 0) return
      const wrap = $('.queue-wrap')
      const hideOffset = wrap ? Math.max(0, wrap.offsetTop) : 0
      const curRow = scrollBox.querySelector('[data-current="true"]')
      const curTop = curRow ? curRow.offsetTop : 0
      if (ev.deltaY > 0) {
        if (scrollBox.scrollTop >= curTop - 2 && window.scrollY < hideOffset - 1) {
          ev.preventDefault()
          window.scrollBy(0, ev.deltaY)
        }
      } else if (scrollBox.scrollTop <= curTop + 2 && window.scrollY > 1) {
        ev.preventDefault()
        window.scrollBy(0, ev.deltaY)
      }
    },
    { passive: false },
  )
}

function renderQueueItemsHtml(pastItems, currentItem, upcomingItems) {
  const parts = []
  let idx = 0
  let prevKey = null
  const pushDivider = (src) => {
    const sKey = sourceKey(src)
    if (sKey !== prevKey) {
      parts.push(
        `<div class="queue-divider">${icon(sourceIcon(src?.type))}<span>${e(queueDividerLabel(src))}</span></div>`,
      )
      prevKey = sKey
    }
  }
  if (pastItems.length) {
    parts.push('<div class="queue-past-hint">Previous in session</div>')
    for (let i = 0; i < pastItems.length; i++) {
      pushDivider(pastItems[i].queueSource)
      parts.push(renderRow(pastItems[i], idx++, { isPast: true, isCurrent: false, pickAct: 'pickPast', pickId: i }))
    }
  }
  if (currentItem) {
    pushDivider(currentItem.queueSource)
    parts.push(renderRow(currentItem, idx++, { isCurrent: true, pickAct: 'pause', pickId: currentItem.id }))
  }
  for (let i = 0; i < upcomingItems.length; i++) {
    const tr = upcomingItems[i]
    pushDivider(tr.queueSource)
    const rowHtml = renderRow(tr, idx++, { isCurrent: false, pickAct: 'pick', pickId: tr.id })
    if (justShuffled) {
      parts.push(
        rowHtml.replace(
          'class="row track',
          `style="--stagger:${Math.min(i, 8) * 32}ms" class="row track shuffled`,
        ),
      )
    } else {
      parts.push(rowHtml)
    }
  }
  return parts.join('')
}

// --- Screen 1: Listen (Hero + Unified Queue Timeline) ---
function renderListen() {
  const t = current
  const isFlow = playContext.type === 'flow' || playContext.type === 'vibe'
  const ctxName = isFlow ? modes[c.mode][0] : playContext.name
  const isPrep = Boolean(t && (preparingIds.has(t.id) || (loadingCurrent && audio.paused)))
  const ctxTypeLabel = { album: 'Album', artist: 'Artist', playlist: 'Playlist', library: 'Library', search: 'Search' }
  const idleVibes = (vibesList.length ? vibesList : state.vibes || []).slice(0, 6)

  const heroHtml = t
    ? `<section class="hero-stage">
        ${renderMobileHeader(true)}
        <div class="hero-art">${
          t.cover
            ? `<div class="hero-img-blur" style="${coverStyle(t.cover)}"></div><div class="hero-img" style="${coverStyle(t.cover)}"></div>`
            : `<div class="hero-fallback">${brandMark()}</div>`
        }</div>
        <div class="hero-col">
          <div class="station-line">
            <button class="context-btn ${!audio.paused && !isPrep ? 'is-playing' : ''}" data-act="${isFlow ? 'modeModal' : 'go'}" data-id="${isFlow ? '' : 'library'}">
              <span>${e(ctxName)}</span>
              ${isFlow ? icon('chevron-down') : ''}
            </button>
            <span class="station-sep"></span>
            ${
              isFlow
                ? `<button class="source-chip" data-act="source">${e(sourceName())}</button>
                   <button class="tune-btn" data-act="tune" aria-label="Flow settings" title="Flow settings">${icon('sliders-horizontal')}</button>`
                : `<span class="kicker">${ctxTypeLabel[playContext.type] || 'Library'}</span>
                   <button class="source-chip" data-act="go" data-id="flow">To Flow</button>`
            }
          </div>
          <div id="liveVibeSlot" class="live-vibe-slot">${renderLiveVibeChip()}</div>
          <div class="hero-now" style="--length:${t.title.length}">
            <h1>${e(t.title)}</h1>
            <div class="hero-artist-row"><p>${e(t.artist)}</p></div>
          </div>
          <div class="seek" id="heroSeek" style="--p:${fraction() * 100}%">
            <div class="bar ${isPrep ? 'is-preparing' : ''}">
              <div class="ruler" id="waveRuler"></div>
              <div class="cursor"></div>
              <input id="seek" type="range" min="0" max="1" step="0.001" value="${fraction()}" aria-label="Seek" ${isPrep ? 'disabled' : ''}>
            </div>
            <div class="times">
              <time id="elapsed">${isPrep ? 'Loading…' : fmtTime(audio.currentTime)}</time>
              <time id="end">${fmtTime(audio.duration || t.meta?.duration || 0)}</time>
            </div>
          </div>
          <div class="hero-controls">
            ${availIcon(t, true)}
            <button class="subtle" data-act="less" data-id="${t.id}" aria-label="Less like this" title="Less like this">${icon('heart-off')}</button>
            <button class="solid" data-act="prev" aria-label="Previous">${icon('skip-back')}</button>
            <button class="solid main-play" data-act="pause" aria-label="${isPrep || !audio.paused ? 'Pause' : 'Play'}" title="${isPrep ? 'Отменить загрузку' : audio.paused ? 'Play' : 'Pause'}">${icon(isPrep ? 'loader' : audio.paused ? 'play' : 'pause', isPrep ? 'spin' : '')}</button>
            <button class="solid" data-act="next" aria-label="Next">${icon('skip-forward')}</button>
            <button class="${t.liked ? 'liked' : ''}" data-act="${t.liked ? 'unlike' : 'like'}" data-id="${t.id}" aria-label="${t.liked ? 'Remove like' : 'Like'}">${icon('heart')}</button>
            <button class="subtle" data-act="menu" data-id="${t.id}" aria-label="More" title="More">${icon('ellipsis')}</button>
          </div>
        </div>
      </section>`
    : `<section class="hero-stage">
        ${renderMobileHeader(true)}
        <div class="hero-art"><div class="hero-fallback">${brandMark()}</div></div>
        <div class="hero-col">
          <div class="station-line">
            <button class="context-btn" data-act="modeModal"><span>${e(modes[c.mode][0])}</span>${icon('chevron-down')}</button>
            <span class="station-sep"></span>
            <button class="source-chip" data-act="source">${e(sourceName())}</button>
            <button class="tune-btn" data-act="tune" aria-label="Flow settings">${icon('sliders-horizontal')}</button>
          </div>
          <div class="hero-now" style="--length:10">
            <h1>${e(modes[c.mode][0])}</h1>
            <div class="hero-artist-row"><p>${e(modes[c.mode][1])}</p></div>
          </div>
          <div class="wrap" style="margin-top:28px">
            <button class="btn primary" data-act="launch">${icon('play')}<span>Start Flow</span></button>
            <button class="btn" data-act="go" data-id="map">${icon('orbit')}<span>Карта</span></button>
            <button class="btn" data-act="import">${icon('plus')}<span>Add music</span></button>
          </div>
          ${
            idleVibes.length
              ? `<div class="idle-vibes-strip">
                  <span class="kicker">Мои вайбы</span>
                  <div class="wrap">${idleVibes
                    .map(
                      (v, idx) => `<button class="vibe-pill" data-act="launchVibe" data-id="${v.id}">
                        <i class="vibe-dot" style="background:${vibeColor(idx)}"></i>
                        <span>${e(v.name)}</span>
                        <span class="mono faint">${v.count || 0}</span>
                      </button>`,
                    )
                    .join('')}</div>
                </div>`
              : ''
          }
        </div>
      </section>`

  const pastSlice = past.slice(-20)
  const hasAny = pastSlice.length > 0 || Boolean(current) || queue.length > 0

  $('#view').innerHTML = `${heroHtml}
    <section class="queue-wrap" id="next">
      <div class="qhead">
        <h2>Queue</h2>
        <div class="qactions">
          ${queue.length > 1 ? `<button class="btn ghost ${justShuffled ? 'is-shuffling' : ''}" data-act="shuffleQueue" title="Shuffle queue">${icon('shuffle')}<span>Shuffle</span></button>` : ''}
          ${current ? `<button class="btn ghost" data-act="scrollCurrent">${icon('audio-lines')}<span>To current</span></button>` : ''}
        </div>
      </div>
      <div class="queue-scroll" id="queueScroll">
        <div class="track-list">
          ${
            hasAny
              ? renderQueueItemsHtml(pastSlice, current, queue)
              : `<div class="empty-clean"><span class="kicker">Queue</span><h3>Nothing playing yet</h3><p>Start Flow or choose a track from your library.</p><div class="wrap"><button class="btn primary" data-act="launch">Start Flow</button><button class="btn" data-act="go" data-id="library">Open Library</button></div></div>`
          }
        </div>
      </div>
    </section>`

  drawWaveform()
  const seekInp = $('#seek')
  if (seekInp) seekInp.oninput = (evt) => seek(audio, evt.target.value * audio.duration)
  bindQueueScroll()
  requestAnimationFrame(() => positionQueueAtCurrent(false))
}

function drawWaveform() {
  const ruler = $('#waveRuler')
  const bar = $('#heroSeek .bar')
  if (!ruler || !bar || !current) return
  const width = bar.clientWidth || 340
  const count = Math.max(40, Math.floor(width / 4.2))
  let seed = current.id * 97 + 71
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  let html = ''
  for (let i = 0; i < count; i++) {
    const x = i / count
    const env = (0.26 + 0.74 * Math.sin(x * 19 + 1) ** 2) * (0.52 + 0.48 * Math.cos(45 * x + 2) ** 2)
    const h = 10 + env * (22 + 64 * rand())
    html += `<i style="height:${h}%;top:${50 - h / 2}%"></i>`
  }
  ruler.innerHTML = html
}

// --- Screen 2: Flow (+ Мои вайбы) ---
async function ensureVibes(force = false) {
  if (!force && vibesList.length) return vibesList
  const r = await api(force ? 'vibes/rebuild' : 'vibes', force ? {} : undefined)
  vibesList = r.vibes || []
  if (state) state.vibes = vibesList
  return vibesList
}

function renderVibesCardsHtml(list) {
  if (!list.length) {
    return `<div class="empty-clean" style="padding:20px 12px">
      <p>Вайбы пока не собраны. Кластеризация сгруппирует ваши треки и плейлисты по настроению.</p>
      <button class="btn primary" data-act="rebuildVibes">${icon('sparkles')}<span>Собрать вайбы</span></button>
    </div>`
  }
  return `<div class="vibes-grid">
    ${list
      .map((v, idx) => {
        const active = c.source === 'vibe' && String(c.seed) === String(v.id)
        const color = vibeColor(idx)
        const tags = (v.tags || []).slice(0, 3)
        if (editingVibeId === v.id) {
          return `<div class="vibe-card is-editing" style="--vibe-color:${color}">
            <form class="vibe-rename-form" data-vibe-id="${v.id}">
              <input id="vibeRenameInput" type="text" maxlength="80" value="${e(v.name)}" placeholder="Название вайба" required>
              <div class="flex" style="margin-top:8px">
                <button class="btn primary" type="submit">Сохранить</button>
                <button class="btn ghost" type="button" data-act="cancelRenameVibe">Отмена</button>
              </div>
            </form>
          </div>`
        }
        return `<div class="vibe-card ${active ? 'on' : ''}" style="--vibe-color:${color}">
          <button class="vibe-card-main" data-act="launchVibe" data-id="${v.id}">
            <div class="vibe-card-top">
              <span class="vibe-dot" style="background:${color}"></span>
              <b class="ellipsis">${e(v.name)}</b>
            </div>
            <div class="vibe-card-meta">
              <span class="mono">${v.count || 0} треков</span>
              ${tags.length ? `<span class="ellipsis">${e(tags.join(' · '))}</span>` : ''}
            </div>
          </button>
          <button class="icon-btn vibe-edit-btn" data-act="startRenameVibe" data-id="${v.id}" title="Переименовать вайб" aria-label="Переименовать вайб">${icon('pencil')}</button>
        </div>`
      })
      .join('')}
  </div>`
}

function bindVibeRenameForm(container = document) {
  const form = container.querySelector('.vibe-rename-form')
  if (!form) return
  const inp = form.querySelector('input')
  if (inp) {
    inp.focus()
    inp.select()
  }
  form.onsubmit = (ev) => {
    ev.preventDefault()
    const cid = Number(form.dataset.vibeId)
    const name = (inp?.value || '').trim()
    if (!name) return toast('Введи название вайба')
    run(async () => {
      const r = await api('vibes/' + cid, { name })
      vibesList = r.vibes || vibesList.map((x) => (x.id === cid ? { ...x, name } : x))
      if (state) state.vibes = vibesList
      editingVibeId = null
      toast('Вайб переименован')
      if (sheet.open && $('#vibeModalList')) renderVibePickerModal()
      else if (page === 'flow') renderFlowPage()
      else if (page === 'listen') renderListen()
    })
  }
}

function renderClapPresetsHtml() {
  const presets = state.clapPresets || []
  const pillsHtml = presets.length
    ? `<div class="preset-pills">${presets
        .map((p, idx) => {
          const active = c.source === 'preset' && String(c.seed) === String(p.id)
          return `<button class="preset-pill ${active ? 'on' : ''}" data-act="launchPreset" data-id="${e(p.id)}" title="${e(p.prompt || p.name)}">
            <i class="vibe-dot" style="background:${vibeColor(idx)}"></i>
            <span>${e(p.name)}</span>
            ${p.has_vector ? '<span class="preset-clap-tag">CLAP</span>' : ''}
          </button>`
        })
        .join('')}</div>`
    : ''
  const promptHtml = state.localVibeUrl
    ? `<form class="vibe-prompt-form" data-vibe-prompt-form>
        <input type="search" maxlength="300" value="${e(customPresetLabel)}" placeholder="Опиши настроение… (напр. ночной мрачный синтвейв)" aria-label="Опиши настроение">
        <button class="btn primary" type="submit">${icon('sparkles')}<span>Поток</span></button>
      </form>`
    : ''
  return pillsHtml + promptHtml
}

function bindVibePromptForm(container = document) {
  const form = container?.querySelector('[data-vibe-prompt-form]')
  if (!form) return
  form.onsubmit = (ev) => {
    ev.preventDefault()
    const inp = form.querySelector('input')
    const btnEl = form.querySelector('button[type="submit"]')
    const text = (inp?.value || '').trim()
    if (!text) return toast('Опиши настроение текстом')
    run(async () => {
      if (btnEl) btnEl.disabled = true
      try {
        const res = await api('presets/encode', { text })
        customPresetVector = res.vector
        customPresetLabel = text
        c.source = 'preset'
        c.seed = 'custom'
        await save()
        sheet.close()
        await launch()
      } finally {
        if (btnEl && btnEl.isConnected) btnEl.disabled = false
      }
    })
  }
}

function renderFlowPage() {
  const [modeName, modeDesc] = modes[c.mode]
  const currentVibes = vibesList.length ? vibesList : state.vibes || []
  const hasPresets = Boolean((state.clapPresets || []).length || state.localVibeUrl)
  $('#view').innerHTML = `${renderTopbar('Flow', modeName, `<button class="btn ghost" data-act="go" data-id="map">${icon('orbit')}<span>Карта</span></button><button class="btn ghost" data-act="tune">${icon('sliders-horizontal')}<span>All settings</span></button>`)}
    <div class="page-body">
      <div class="flow-hero">
        <div>
          <span class="kicker dot">Endless stream</span>
          <h1>Tune Flow</h1>
          <p>${e(modeDesc)}. Source: <b style="color:var(--ink)">${e(sourceName())}</b>.</p>
          ${renderLiveVibeChip()}
        </div>
        <button class="flow-launch-btn" data-act="launch">
          ${icon('play')}
          <span>Start ${e(modeName)}</span>
        </button>
      </div>

      <div class="section-block">
        <div class="section-head"><strong>Flow mode</strong><span class="kicker">4 presets</span></div>
        <div class="flow-modes">
          ${Object.entries(modes)
            .map(
              ([k, [name, desc, ic]]) => `<button class="flow-mode-card ${c.mode === k ? 'on' : ''}" data-act="mode" data-id="${k}">
                <div class="mode-top">${icon(ic)}<span class="mode-dot"></span></div>
                <div><b>${e(name)}</b><small>${e(desc)}</small></div>
              </button>`,
            )
            .join('')}
        </div>
      </div>

      ${
        hasPresets
          ? `<div class="section-block">
              <div class="section-head">
                <div class="flex"><strong>Настроения</strong><span class="kicker">${(state.clapPresets || []).length} пресетов</span></div>
                <span class="kicker">${(state.clapPresets || []).some((p) => p.has_vector) ? 'CLAP active' : 'mood + tags'}</span>
              </div>
              <div id="clapPresetsStrip" class="stack" style="gap:12px">${renderClapPresetsHtml()}</div>
            </div>`
          : ''
      }

      <div class="section-block">
        <div class="section-head">
          <div class="flex"><strong>Мои вайбы</strong><span class="kicker">${currentVibes.length}</span></div>
          <div class="flex">
            <button class="btn ghost" data-act="go" data-id="map">${icon('orbit')}<span>2D Карта</span></button>
            <button class="btn ghost" data-act="rebuildVibes">${icon('refresh-cw')}<span>Пересобрать вайбы</span></button>
          </div>
        </div>
        <div id="vibesStrip">${renderVibesCardsHtml(currentVibes)}</div>
      </div>

      <div class="flow-grid">
        <div>
          <div class="flow-section-head"><strong>Seed source</strong><span class="kicker">${e(sourceName())}</span></div>
          <div class="source-list">
            ${Object.entries(sources)
              .map(
                ([k, name]) => `<button class="source-row ${c.source === k ? 'on' : ''}" data-act="setSource" data-id="${k}">
                  <span class="flex">${icon(sourceIcon(k))}<span>${e(name)}</span></span>
                  <span class="kicker">${c.source === k ? 'active' : ''}</span>
                </button>`,
              )
              .join('')}
          </div>
        </div>
        <div>
          <div class="flow-section-head"><strong>Quick tuning</strong><button class="btn ghost" data-act="tune">More</button></div>
          <div class="stack" style="gap:16px">
            ${['novelty', 'similarity', 'explore', 'recent']
              .map(
                (k) => `<label class="field">
                  <div class="spread"><span>${scales[k]}</span><span class="mono" id="fv-${k}">${Number(c[k]).toFixed(2)}</span></div>
                  <input type="range" min="0" max="1" step="0.01" value="${c[k]}" data-quick-cfg="${k}">
                </label>`,
              )
              .join('')}
          </div>
        </div>
      </div>
    </div>`

  bindVibeRenameForm($('#vibesStrip'))
  bindVibePromptForm($('#clapPresetsStrip'))
  $$('[data-quick-cfg]').forEach((inp) => {
    inp.oninput = () => {
      const k = inp.dataset.quickCfg
      c[k] = Number(inp.value)
      const lbl = $('#fv-' + k)
      if (lbl) lbl.textContent = c[k].toFixed(2)
    }
    inp.onchange = () => run(() => save())
  })
  if (!vibesList.length && state.stats.total > 0) {
    ensureVibes(false)
      .then((list) => {
        if (page === 'flow' && $('#vibesStrip')) {
          $('#vibesStrip').innerHTML = renderVibesCardsHtml(list)
          bindVibeRenameForm($('#vibesStrip'))
        }
      })
      .catch(() => {})
  }
}

// --- Screen 2b: Interactive Wave Recommendation Map (design/map/references) ---
function mapBubbleStyle(t, clusterId) {
  if (t.cover) return `background-image:url('${e(t.cover)}')`
  const col = vibeColor(clusterId ?? t.id)
  const col2 = vibeColor((clusterId ?? t.id) + 5)
  return `background:radial-gradient(circle at 32% 28%, ${col}55, ${col2}26 58%, #101013 100%)`
}

function mapMonogram(t) {
  const parts = String(t.artist || t.title || '?')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase()
  return (parts[0] || '?').slice(0, 2).toUpperCase()
}

async function renderMapPage() {
  if (mapCleanup) {
    mapCleanup()
    mapCleanup = null
  }
  const reqGen = ++gen
  const mobileMQ = window.matchMedia('(max-width:760px)')
  let zoom = 1
  let dx = 0
  let dy = 0
  let scale = 1
  let screenNodes = new Map()
  let drag = null
  let suppressClickUntil = 0
  let filterOpen = false
  let queueOpen = false
  let loadingMap = false
  let prevFreeIds = []

  const modeOrder = [
    ['mix', 'Flow', 'audio-lines', 'Знакомые и новые треки'],
    ['new', 'Discover', 'compass', 'Новые треки в вашем вкусе'],
    ['forgotten', 'Forgotten', 'history', 'Давно не слушали'],
    ['venture', 'Explore', 'orbit', 'Необычные исполнители и жанры'],
  ]

  $('#view').innerHTML = `<div class="wmap-root" id="wmapRoot">
    <div class="wmap-stage" id="wmapStage">
      <header class="wmap-header">
        <button class="wmap-menu-btn" id="wmapMenuBtn" title="Меню" aria-label="Меню">${icon('menu')}</button>
        <div class="wmap-waves" id="wmapWaves" role="group" aria-label="Режим волны">
          ${modeOrder
            .map(
              ([k, label, ic, tip]) =>
                `<button class="${c.mode === k ? 'chosen' : ''}" data-map-mode="${k}" title="${e(tip)}" aria-pressed="${c.mode === k}">${icon(ic)}<span>${label}</span></button>`,
            )
            .join('')}
        </div>
        <label class="wmap-search" id="wmapSearchBox">
          ${icon('search')}
          <input id="wmapSearchInput" type="search" value="${e(mapSearchText)}" placeholder="Поиск по карте" aria-label="Поиск по карте">
        </label>
        <button class="wmap-head-btn" id="wmapRefresh" title="Обновить свободные треки, сохранив маршрут">${icon('shuffle')}<span>Обновить карту</span></button>
        <button class="wmap-head-btn ${mapArtistLimit !== 2 || c.source === 'vibe' || c.source === 'preset' ? 'on' : ''}" id="wmapFilterBtn" title="Фильтры">${icon('sliders-horizontal')}<span>Фильтры</span></button>
      </header>

      <div id="wmapWorld" class="wmap-world"></div>
      <div id="wmapEmpty" class="wmap-empty" hidden>
        <p id="wmapEmptyText">Нет подходящих треков для карты</p>
        <button class="btn primary" id="wmapResetBtn">Сбросить фильтры</button>
      </div>
      <div id="wmapHint" class="wmap-hint" hidden></div>
      <div id="wmapVibeSlot" class="wmap-vibe-slot">${renderLiveVibeChip()}</div>

      <div class="wmap-tools">
        <div class="wmap-group">
          <button id="wmapDraw" class="wmap-draw ${mapDrawing ? 'on' : ''}">${ROUTE_SVG}<span>${mapDrawing ? 'Готово' : 'Маршрут'}</span></button>
          <button id="wmapUndo" title="Убрать последний трек" aria-label="Убрать последний трек">${UNDO_SVG}</button>
          <button id="wmapClear" title="Очистить маршрут" aria-label="Очистить маршрут">${icon('trash-2')}</button>
        </div>
        <div class="wmap-group">
          <button id="wmapMinus" title="Отдалить" aria-label="Отдалить">${icon('minus')}</button>
          <button id="wmapScale" class="wmap-scale" title="Сбросить масштаб">100%</button>
          <button id="wmapPlus" title="Приблизить" aria-label="Приблизить">${icon('plus')}</button>
          <button id="wmapFocus" class="wmap-focus" title="К текущему треку" aria-label="К текущему треку">${icon('scan')}</button>
        </div>
      </div>

      <aside id="wmapFilters" class="wmap-panel wmap-filters" hidden></aside>
      <aside id="wmapQueuePanel" class="wmap-panel wmap-queue" hidden></aside>
    </div>

    <footer id="wmapFooter" class="wmap-footer" ${!mobileMQ.matches && !mapDesktopPlayer ? 'hidden' : ''}></footer>
  </div>`

  const stage = $('#wmapStage')
  const world = $('#wmapWorld')
  const hint = $('#wmapHint')
  const emptyEl = $('#wmapEmpty')
  const filtersPanel = $('#wmapFilters')
  const queuePanel = $('#wmapQueuePanel')
  const footer = $('#wmapFooter')
  const searchInp = $('#wmapSearchInput')

  function nodeMap() {
    return new Map(mapNodes.map((n) => [n.id, n]))
  }

  function syncRouteFromQueue() {
    const byId = nodeMap()
    const valid = []
    const seen = new Set()
    if (current) seen.add(current.id)
    for (const q of queue) {
      if (q && byId.has(q.id) && !seen.has(q.id)) {
        seen.add(q.id)
        valid.push(q.id)
      }
    }
    mapRoute = valid
  }

  function syncRouteToQueue() {
    const byId = nodeMap()
    const flowCtx = { type: 'flow', name: 'Карта · ' + modes[c.mode][0], id: c.mode }
    const nextTracks = []
    for (const tid of mapRoute) {
      const tr = byId.get(tid)?.track || lookup.get(tid)
      if (tr) nextTracks.push(tagSource({ ...tr, queuedByUser: true }, flowCtx))
    }
    queue = nextTracks
    remember(queue)
    prefetchQueue()
  }

  function buildPinnedPayload() {
    const byId = nodeMap()
    const pinned = []
    const seen = new Set()
    if (current) {
      const existing = byId.get(current.id)
      pinned.push({
        id: current.id,
        x: existing ? existing.x : 700,
        y: existing ? existing.y : 340,
      })
      seen.add(current.id)
    }
    for (const tid of mapRoute) {
      if (seen.has(tid)) continue
      const existing = byId.get(tid)
      if (existing) {
        pinned.push({ id: tid, x: existing.x, y: existing.y })
        seen.add(tid)
      }
    }
    return pinned
  }

  function transform() {
    if (!stage || !world) return
    const w = stage.clientWidth || 1000
    const h = stage.clientHeight || 600
    scale = Math.min(w / 1400, Math.max(300, h - 132) / 680) * zoom
    if (mobileMQ.matches) {
      scale = Math.min(0.79, Math.max(0.47, (h - 104) / 900), w / 600) * zoom
    }
    world.style.transform = `translate(${dx}px,${dy}px) scale(${scale})`
    const scEl = $('#wmapScale')
    if (scEl) scEl.textContent = Math.round(zoom * 100) + '%'
  }

  function centerOn(id) {
    const pt = screenNodes.get(id) || [700, 340]
    dx = (700 - pt[0]) * scale
    dy = (340 - pt[1]) * scale
    transform()
  }

  function resetView() {
    zoom = 1
    dx = 0
    dy = 0
    transform()
    if (mobileMQ.matches && current && screenNodes.has(current.id)) centerOn(current.id)
  }

  function magnify(factor, ox = 0, oy = 0) {
    const old = zoom
    zoom = Math.max(0.55, Math.min(2.5, zoom * factor))
    dx = ox + ((dx - ox) * zoom) / old
    dy = oy + ((dy - oy) * zoom) / old
    transform()
  }

  function renderFilterPanel() {
    if (!filtersPanel) return
    const allVibes = vibesList.length ? vibesList : state.vibes || []
    const presets = state.clapPresets || []
    const curVal =
      c.source === 'vibe'
        ? `vibe:${c.seed}`
        : c.source === 'preset' && c.seed !== 'custom'
          ? `preset:${c.seed}`
          : 'all'
    filtersPanel.innerHTML = `<h3>Фильтры<button id="wmapCloseFilters" class="icon-btn" title="Закрыть">${icon('x')}</button></h3>
      <label class="wmap-filter-label"><span>Треков одного артиста</span><b id="wmapArtistAmt">${mapArtistLimit}</b></label>
      <input id="wmapDensity" type="range" min="1" max="5" step="1" value="${mapArtistLimit}">
      <div class="wmap-ends"><span>1</span><span>5</span></div>
      <label class="field" style="margin-top:14px">Источник / Настроение
        <select id="wmapSourceSel" class="compact-select">
          <option value="all" ${curVal === 'all' ? 'selected' : ''}>Вся волна</option>
          ${
            allVibes.length
              ? `<optgroup label="Мои вайбы">${allVibes
                  .map(
                    (v) =>
                      `<option value="vibe:${v.id}" ${curVal === `vibe:${v.id}` ? 'selected' : ''}>${e(v.name)} (${v.count || 0})</option>`,
                  )
                  .join('')}</optgroup>`
              : ''
          }
          ${
            presets.length
              ? `<optgroup label="Настроения (CLAP)">${presets
                  .map(
                    (p) =>
                      `<option value="preset:${e(p.id)}" ${curVal === `preset:${p.id}` ? 'selected' : ''}>${e(p.name)}</option>`,
                  )
                  .join('')}</optgroup>`
              : ''
          }
        </select>
      </label>
      <div class="wrap" style="margin-top:16px">
        <button class="btn" id="wmapRestoreFilters" style="width:100%">Сбросить</button>
      </div>`

    const closeBtn = $('#wmapCloseFilters')
    if (closeBtn) closeBtn.onclick = () => closePanels()
    const slider = $('#wmapDensity')
    if (slider) {
      slider.oninput = () => {
        mapArtistLimit = Number(slider.value)
        const amt = $('#wmapArtistAmt')
        if (amt) amt.textContent = String(mapArtistLimit)
      }
      slider.onchange = () => run(() => fetchWaveMap())
    }
    const sel = $('#wmapSourceSel')
    if (sel) {
      sel.onchange = () =>
        run(async () => {
          const val = sel.value
          if (val === 'all') {
            c.source = 'all'
            c.seed = ''
          } else if (val.startsWith('vibe:')) {
            c.source = 'vibe'
            c.seed = val.slice(5)
          } else if (val.startsWith('preset:')) {
            c.source = 'preset'
            c.seed = val.slice(7)
          }
          await save()
          await fetchWaveMap()
        })
    }
    const restoreBtn = $('#wmapRestoreFilters')
    if (restoreBtn) {
      restoreBtn.onclick = () =>
        run(async () => {
          mapArtistLimit = 2
          mapSearchText = ''
          if (searchInp) searchInp.value = ''
          c.source = 'all'
          c.seed = ''
          await save()
          closePanels()
          await fetchWaveMap()
        })
    }
  }

  function renderQueuePanel() {
    if (!queuePanel) return
    const byId = nodeMap()
    const items = queue.map((t) => byId.get(t.id)?.track || t)
    queuePanel.innerHTML = `<h3>Очередь · ${items.length}<button id="wmapCloseQueue" class="icon-btn" title="Закрыть">${icon('x')}</button></h3>
      ${
        items.length
          ? `<div class="wmap-qlist">${items
              .map(
                (tr, i) => `<div class="wmap-qrow" data-qidx="${i}">
                  <button class="wmap-qpick" data-qplay="${tr.id}">
                    <span class="wmap-qnum">${i + 1}</span>
                    ${coverEl(tr)}
                    <span class="wmap-qmeta"><b class="ellipsis">${e(tr.title)}</b><small class="ellipsis">${e(tr.artist)}</small></span>
                  </button>
                  <button class="icon-btn wmap-qdel" data-qdel="${i}" title="Убрать из маршрута">${icon('x')}</button>
                </div>`,
              )
              .join('')}</div>`
          : `<p class="muted" style="margin:6px 0 4px">Зажмите кружок и проведите по другим трекам, чтобы нарисовать маршрут.</p>`
      }`
    const closeBtn = $('#wmapCloseQueue')
    if (closeBtn) closeBtn.onclick = () => closePanels()
    queuePanel.onclick = (ev) => {
      const del = ev.target.closest('[data-qdel]')
      if (del) {
        const idx = Number(del.dataset.qdel)
        const removed = queue[idx]
        if (removed) {
          queue.splice(idx, 1)
          mapRoute = mapRoute.filter((id) => id !== removed.id)
          renderWorld()
          renderFooter()
          renderQueuePanel()
        }
        return
      }
      const pick = ev.target.closest('[data-qplay]')
      if (pick) {
        const tid = Number(pick.dataset.qplay)
        closePanels()
        playNodeById(tid)
      }
    }
  }

  function closePanels() {
    filterOpen = false
    queueOpen = false
    if (filtersPanel) filtersPanel.hidden = true
    if (queuePanel) queuePanel.hidden = true
  }

  function renderFooter() {
    if (!footer) return
    const showFooter = mobileMQ.matches || mapDesktopPlayer
    footer.hidden = !showFooter
    const t = current || mapNodes[0]?.track || null
    const isPrep = Boolean(t && t.id === current?.id && (preparingIds.has(t.id) || (loadingCurrent && audio.paused)))
    const isPlayingNow = Boolean(t && t.id === current?.id && !audio.paused && !isPrep)
    const frac = t && t.id === current?.id ? fraction() : 0
    const dur = t && t.id === current?.id ? audio.duration || t.meta?.duration || 0 : t?.meta?.duration || 0

    footer.innerHTML = t
      ? `<button class="wmap-song" id="wmapFooterSong" title="Показать на карте">
          ${coverEl(t)}
          <span class="wmap-song-meta"><b class="ellipsis">${e(t.title)}</b><small class="ellipsis">${e(t.artist)}</small></span>
        </button>
        <div class="wmap-controls">
          ${availIcon(t, true)}
          <button class="icon-btn ${t.disliked ? 'on' : ''}" data-act="${t.disliked ? 'restore' : 'dislike'}" data-id="${t.id}" title="Не нравится" aria-label="Не нравится">${icon('heart-off')}</button>
          <button class="icon-btn solid" data-act="prev" title="Назад" aria-label="Назад" ${!past.length && audio.currentTime <= 4 ? 'disabled' : ''}>${icon('skip-back')}</button>
          <button class="wmap-play-btn solid" data-act="${current ? 'pause' : 'mapPlayFirst'}" title="${isPrep ? 'Отменить загрузку' : isPlayingNow ? 'Пауза' : 'Играть'}" aria-label="${isPrep || isPlayingNow ? 'Пауза' : 'Играть'}">${icon(isPrep ? 'loader' : isPlayingNow ? 'pause' : 'play', isPrep ? 'spin' : '')}</button>
          <button class="icon-btn solid" data-act="next" title="Дальше" aria-label="Дальше">${icon('skip-forward')}</button>
          <button class="icon-btn ${t.liked ? 'liked on' : ''}" data-act="${t.liked ? 'unlike' : 'like'}" data-id="${t.id}" title="${t.liked ? 'Убрать лайк' : 'Нравится'}" aria-label="${t.liked ? 'Убрать лайк' : 'Нравится'}">${icon('heart')}</button>
          <button class="icon-btn" data-act="menu" data-id="${t.id}" title="Ещё" aria-label="Ещё">${icon('ellipsis')}</button>
        </div>
        <div class="wmap-timeline">
          <time id="mapElapsed">${isPrep ? '…' : fmtTime(t.id === current?.id ? audio.currentTime : 0)}</time>
          <input type="range" id="mapSeek" min="0" max="1" step="0.001" value="${frac}" style="--pos:${frac * 100}%" aria-label="Позиция" ${!current || isPrep ? 'disabled' : ''}>
          <time id="mapEnd">${fmtTime(dur)}</time>
        </div>
        <div class="wmap-end">
          <button class="wmap-list-btn" id="wmapQueueBtn" title="Очередь">${icon('list-music')}<span>Очередь</span><b>${queue.length}</b></button>
          <button class="icon-btn wmap-collapse-btn" id="wmapCollapseBtn" title="Свернуть плеер">${icon('chevron-down')}</button>
        </div>`
      : `<div class="wmap-song-empty muted">Нажмите на любой трек на карте, чтобы начать воспроизведение</div>
        <div class="wmap-end"><button class="wmap-list-btn" id="wmapQueueBtn">${icon('list-music')}<span>Очередь</span><b>${queue.length}</b></button></div>`

    const songBtn = $('#wmapFooterSong')
    if (songBtn && t) songBtn.onclick = () => centerOn(t.id)
    const seekEl = $('#mapSeek')
    if (seekEl) {
      seekEl.oninput = (ev) => {
        if (current && Number.isFinite(audio.duration)) seek(audio, Number(ev.target.value) * audio.duration)
      }
    }
    const qBtn = $('#wmapQueueBtn')
    if (qBtn) {
      qBtn.onclick = () => {
        const was = queueOpen
        closePanels()
        queueOpen = !was
        if (queuePanel) {
          queuePanel.hidden = !queueOpen
          if (queueOpen) renderQueuePanel()
        }
      }
    }
    const colBtn = $('#wmapCollapseBtn')
    if (colBtn) {
      colBtn.onclick = () => {
        mapDesktopPlayer = false
        renderFooter()
        renderSidebar()
        transform()
      }
    }
  }

  function playNodeById(tid) {
    const byId = nodeMap()
    const node = byId.get(tid)
    const tr = node?.track || lookup.get(tid)
    if (!tr) return
    if (!tr.playable && !state.canDownload) {
      return toast('Нет аудио для трека — включите источники в настройках')
    }
    const flowCtx = { type: 'flow', name: 'Карта · ' + modes[c.mode][0], id: c.mode }
    const idxInRoute = mapRoute.indexOf(tid)
    if (idxInRoute >= 0) mapRoute.splice(idxInRoute, 1)
    waveMode = true
    playContext = flowCtx
    syncRouteToQueue()
    play(tagSource(tr, flowCtx), false)
    renderWorld()
    renderFooter()
    const activeEl = world?.querySelector('.map-bubble.active')
    if (activeEl && stage) {
      const r = activeEl.getBoundingClientRect()
      const b = stage.getBoundingClientRect()
      if (
        r.left < b.left + 20 ||
        r.right > b.right - 20 ||
        r.top < b.top + 20 ||
        r.bottom > b.bottom - (mobileMQ.matches ? 128 : 60)
      ) {
        centerOn(tid)
      }
    }
  }

  function renderWorld() {
    if (!world || !stage) return
    if (hint) hint.hidden = true
    const q = mapSearchText.trim().toLowerCase()
    const stretch = mobileMQ.matches
      ? 1
      : Math.min(1.55, Math.max(1, ((stage.clientHeight - 132) * 1400) / (680 * Math.max(320, stage.clientWidth))))
    const mapY = (y) => 340 + (y - 340) * stretch

    screenNodes = new Map()
    let matchCount = 0
    const matchedIds = new Set()
    for (const n of mapNodes) {
      const tr = n.track
      const matches = !q || `${tr.artist} ${tr.title}`.toLowerCase().includes(q)
      if (matches) {
        matchCount++
        matchedIds.add(n.id)
      }
      const sx = mobileMQ.matches ? 360 + n.y : n.x
      const sy = mobileMQ.matches ? 1040 - n.x : mapY(n.y)
      screenNodes.set(n.id, [sx, sy])
    }

    if (emptyEl) {
      emptyEl.hidden = mapNodes.length > 0 && (!q || matchCount > 0)
      const txt = $('#wmapEmptyText')
      if (txt) {
        txt.textContent = loadingMap
          ? 'Загружаем карту рекомендаций…'
          : q
            ? 'По запросу на карте ничего не найдено'
            : 'Нет треков для отображения на карте'
      }
    }

    // Curved red directional arrows along current -> mapRoute[0] -> mapRoute[1] -> ...
    let linesHtml = ''
    let prevId = current?.id ?? null
    for (const tid of mapRoute) {
      if (prevId != null && screenNodes.has(prevId) && screenNodes.has(tid)) {
        const [x, y] = screenNodes.get(prevId)
        const [u, v] = screenNodes.get(tid)
        const cx = (x + u) / 2 + (v - y) * 0.17
        const cy = (y + v) / 2 - (u - x) * 0.17
        const angle = (Math.atan2(v - y, u - x) * 180) / Math.PI
        linesHtml += `<path d="M${x.toFixed(1)} ${y.toFixed(1)} Q${cx.toFixed(1)} ${cy.toFixed(1)} ${u.toFixed(1)} ${v.toFixed(1)}" stroke="#ff5862" stroke-width="3" fill="none"/><path transform="translate(${((x + 2 * cx + u) / 4).toFixed(1)} ${((y + 2 * cy + v) / 4).toFixed(1)}) rotate(${angle.toFixed(1)})" d="M-4 -5L2 0L-4 5" stroke="#ff5862" stroke-width="3" fill="none"/>`
      }
      prevId = tid
    }

    const regionsHtml = mapRegions
      .map((rg) => {
        const rx = mobileMQ.matches ? 360 + rg.y : rg.x
        const ry = mobileMQ.matches ? 1040 - rg.x : mapY(rg.y)
        return `<span class="map-genre" style="left:${rx.toFixed(1)}px;top:${ry.toFixed(1)}px">${e(rg.name)}</span>`
      })
      .join('')

    world.innerHTML = `<svg class="map-lines">${linesHtml}<path id="wmapTail" stroke="#ff5862" stroke-width="3" stroke-dasharray="6 7" fill="none"/></svg>${regionsHtml}`

    const curPlaying = Boolean(current && !audio.paused && !preparingIds.has(current.id) && !(loadingCurrent && audio.paused))
    const curPrep = Boolean(current && (preparingIds.has(current.id) || (loadingCurrent && audio.paused)))

    for (const n of mapNodes) {
      const tr = n.track
      const [x, y] = screenNodes.get(n.id)
      const isActive = current?.id === n.id
      const routeNum = mapRoute.indexOf(n.id) + 1
      const dimmed = Boolean(q && !matchedIds.has(n.id) && !isActive && !routeNum)
      const fullName = `${tr.artist} — ${tr.title}`

      const el = document.createElement('button')
      el.type = 'button'
      el.dataset.id = String(n.id)
      el.className = ['map-bubble', isActive ? 'active' : routeNum ? 'queued' : '', dimmed ? 'is-dimmed' : '']
        .filter(Boolean)
        .join(' ')
      el.style.cssText = `left:${x.toFixed(1)}px;top:${y.toFixed(1)}px;${mapBubbleStyle(tr, n.cluster_id)}`
      el.setAttribute('aria-label', fullName)

      let inner = tr.cover ? '' : `<span class="map-monogram">${e(mapMonogram(tr))}</span>`
      if (isActive) {
        inner += `<div class="map-bars">${curPrep ? icon('loader', 'spin') : curPlaying ? '<span></span><span></span><span></span>' : icon('play')}</div>
          <div class="map-caption"><span>${e(tr.title)}<small>${e(tr.artist)}</small></span></div>`
      }
      if (routeNum) inner += `<b>${routeNum}</b>`
      el.innerHTML = inner

      el.onpointerenter = (ev) => {
        if (ev.pointerType === 'touch' || isActive || drag || !hint) return
        const r = el.getBoundingClientRect()
        const sb = stage.getBoundingClientRect()
        hint.textContent = fullName
        hint.hidden = false
        const half = hint.offsetWidth / 2 + 8
        hint.style.left = Math.max(half, Math.min(stage.clientWidth - half, r.left - sb.left + r.width / 2)) + 'px'
        hint.style.top = Math.max(54, r.top - sb.top - 14) + 'px'
      }
      el.onpointerleave = () => {
        if (hint) hint.hidden = true
      }
      el.onclick = (ev) => {
        ev.stopPropagation()
        if (Date.now() < suppressClickUntil) return
        if (mapDrawing) {
          if (isActive) return toast('Маршрут начинается с текущего трека')
          if (routeNum) mapRoute.splice(routeNum - 1, 1)
          else mapRoute.push(n.id)
          syncRouteToQueue()
          renderWorld()
          renderFooter()
          if (queueOpen) renderQueuePanel()
          return
        }
        if (isActive) pause()
        else playNodeById(n.id)
      }
      world.append(el)
    }

    const undoBtn = $('#wmapUndo')
    const clearBtn = $('#wmapClear')
    if (undoBtn) undoBtn.disabled = !mapRoute.length
    if (clearBtn) clearBtn.disabled = !mapRoute.length
    const fBtn = $('#wmapFilterBtn')
    if (fBtn) fBtn.classList.toggle('on', mapArtistLimit !== 2 || c.source === 'vibe' || c.source === 'preset')
    const vibeSlot = $('#wmapVibeSlot')
    if (vibeSlot) vibeSlot.innerHTML = renderLiveVibeChip()
    $$('#wmapWaves [data-map-mode]').forEach((b) => {
      const chosen = b.dataset.mapMode === c.mode
      b.classList.toggle('chosen', chosen)
      b.setAttribute('aria-pressed', String(chosen))
    })
  }

  async function fetchWaveMap({ mode = null, avoidPrev = false, initial = false } = {}) {
    if (mode) {
      Object.assign(c, state.modes[mode], { mode })
      await save()
    }
    const myGen = reqGen
    loadingMap = true
    const refBtn = $('#wmapRefresh')
    if (refBtn) refBtn.disabled = true
    const pinned = buildPinnedPayload()
    const pinnedSet = new Set(pinned.map((p) => p.id))
    const excludeIds = new Set(past.slice(-60).map((t) => t.id))
    if (avoidPrev) {
      for (const fid of prevFreeIds) {
        if (!pinnedSet.has(fid)) excludeIds.add(fid)
      }
    }
    try {
      const res = await api('map/wave', {
        cfg: c,
        audio: Boolean(state.stats.playable || state.canDownload),
        onDemand: Boolean(state.canDownload),
        currentId: current?.id ?? null,
        pinned,
        exclude: [...excludeIds],
        tail: recentIds(),
        context,
        artistLimit: mapArtistLimit,
        limit: 34,
        ...(c.source === 'preset' && Array.isArray(customPresetVector) ? { presetVector: customPresetVector } : {}),
      })
      if (myGen !== gen || page !== 'map') return
      mapNodes = res.nodes || []
      mapRegions = res.regions || []
      if (res.vibe) liveVibe = res.vibe
      remember(mapNodes.map((n) => n.track))
      prevFreeIds = mapNodes.filter((n) => !n.pinned).map((n) => n.id)
      // Preserve route order for any IDs still on the map
      const validIds = new Set(mapNodes.map((n) => n.id))
      mapRoute = mapRoute.filter((id) => validIds.has(id) && id !== current?.id)
      if (initial && !mapRoute.length) syncRouteFromQueue()
      renderWorld()
      renderFooter()
      if (queueOpen) renderQueuePanel()
      if (initial) resetView()
      else transform()
    } finally {
      loadingMap = false
      if (refBtn && refBtn.isConnected) refBtn.disabled = false
    }
  }

  // --- Pointer Events: Pan, Wheel Zoom, Press-and-Drag Route Chain + Backtrack ---
  function toWorldPoint(ev) {
    const box = world.getBoundingClientRect()
    return [(ev.clientX - box.left) / (scale || 1), (ev.clientY - box.top) / (scale || 1)]
  }

  function traceSegment(to) {
    const [a, b] = drag.last
    const vx = to[0] - a
    const vy = to[1] - b
    const denom = vx * vx + vy * vy || 1
    const hits = []
    for (const [id, [x, y]] of screenNodes) {
      const t = Math.max(0, Math.min(1, ((x - a) * vx + (y - b) * vy) / denom))
      if (Math.hypot(x - a - t * vx, y - b - t * vy) <= 44) hits.push([t, id])
    }
    hits.sort((p, q) => p[0] - q[0])
    let changed = false
    for (const [, id] of hits) {
      const end = mapRoute.at(-1) ?? current?.id
      const previous = mapRoute.at(-2) ?? current?.id
      if (mapRoute.length && drag.lastHit === end && id === previous) {
        mapRoute.pop()
        changed = true
      } else if (id !== current?.id && !mapRoute.includes(id)) {
        mapRoute.push(id)
        changed = true
      }
      drag.lastHit = id
    }
    if (changed) {
      syncRouteToQueue()
      renderWorld()
      renderFooter()
      if (queueOpen) renderQueuePanel()
    }
    const tailEl = $('#wmapTail')
    const anchorPt = screenNodes.get(mapRoute.at(-1) ?? current?.id)
    if (tailEl && anchorPt) {
      tailEl.setAttribute('d', `M${anchorPt[0].toFixed(1)} ${anchorPt[1].toFixed(1)} L${to[0].toFixed(1)} ${to[1].toFixed(1)}`)
    }
    drag.last = to
  }

  const onPointerDown = (ev) => {
    if (drag || ev.button !== 0) return
    if (ev.target.closest('header,aside,.wmap-tools,.wmap-empty,.wmap-vibe-slot')) return
    const bubble = ev.target.closest('.map-bubble')
    drag = {
      id: ev.pointerId,
      x: ev.clientX,
      y: ev.clientY,
      dx,
      dy,
      last: toWorldPoint(ev),
      lastHit: bubble ? Number(bubble.dataset.id) : null,
      startBubble: bubble ? Number(bubble.dataset.id) : null,
      trace: mapDrawing || Boolean(bubble),
      moved: false,
    }
  }

  const onPointerMove = (ev) => {
    if (!drag || ev.pointerId !== drag.id) return
    const mx = ev.clientX - drag.x
    const my = ev.clientY - drag.y
    if (!drag.moved) {
      if (Math.hypot(mx, my) < 6) return
      stage.setPointerCapture?.(ev.pointerId)
      drag.moved = true
      stage.classList.toggle('is-tracing', drag.trace)
      if (hint) hint.hidden = true
      if (drag.trace && drag.startBubble != null && drag.startBubble !== current?.id && !mapRoute.includes(drag.startBubble)) {
        mapRoute.push(drag.startBubble)
        syncRouteToQueue()
        renderWorld()
        renderFooter()
      }
    }
    if (drag.trace) traceSegment(toWorldPoint(ev))
    else {
      dx = drag.dx + mx
      dy = drag.dy + my
      transform()
    }
  }

  const onPointerEnd = (ev) => {
    if (!drag || drag.id !== ev.pointerId) return
    if (ev.type === 'lostpointercapture' && ev.target !== stage) return
    if (drag.moved) {
      suppressClickUntil = Date.now() + 260
      if (ev.type === 'pointerup' && drag.trace) traceSegment(toWorldPoint(ev))
    }
    drag = null
    stage.classList.remove('is-tracing')
    $('#wmapTail')?.removeAttribute('d')
  }

  const onWheel = (ev) => {
    if (ev.target.closest('aside')) return
    ev.preventDefault()
    const sb = stage.getBoundingClientRect()
    magnify(Math.exp(-ev.deltaY * 0.001), ev.clientX - sb.left - stage.clientWidth / 2, ev.clientY - sb.top - stage.clientHeight / 2)
  }

  const onContextMenu = (ev) => {
    if (ev.target.closest('.map-bubble')) ev.preventDefault()
  }

  const onDocPointerDown = (ev) => {
    if (!ev.target.closest('#wmapFilters,#wmapQueuePanel,#wmapFilterBtn,#wmapQueueBtn')) {
      closePanels()
    }
  }

  const onResize = () => {
    renderWorld()
    renderFooter()
    transform()
  }

  const onMobileChange = () => {
    renderWorld()
    renderFooter()
    resetView()
  }

  stage.addEventListener('pointerdown', onPointerDown)
  stage.addEventListener('pointermove', onPointerMove)
  stage.addEventListener('pointerup', onPointerEnd)
  stage.addEventListener('pointercancel', onPointerEnd)
  stage.addEventListener('lostpointercapture', onPointerEnd)
  stage.addEventListener('wheel', onWheel, { passive: false })
  stage.addEventListener('contextmenu', onContextMenu)
  document.addEventListener('pointerdown', onDocPointerDown)
  window.addEventListener('resize', onResize)
  mobileMQ.addEventListener('change', onMobileChange)

  // Wire header & tool buttons
  $$('#wmapWaves [data-map-mode]').forEach((b) => {
    b.onclick = () =>
      run(async () => {
        await fetchWaveMap({ mode: b.dataset.mapMode, avoidPrev: true })
      })
  })
  const refBtn = $('#wmapRefresh')
  if (refBtn) {
    refBtn.onclick = () =>
      run(async () => {
        await fetchWaveMap({ avoidPrev: true })
        toast('Карта обновлена · маршрут сохранён')
      })
  }
  const fBtn = $('#wmapFilterBtn')
  if (fBtn) {
    fBtn.onclick = () => {
      const was = filterOpen
      closePanels()
      filterOpen = !was
      if (filtersPanel) {
        filtersPanel.hidden = !filterOpen
        if (filterOpen) renderFilterPanel()
      }
    }
  }
  const drawBtn = $('#wmapDraw')
  if (drawBtn) {
    drawBtn.onclick = () => {
      mapDrawing = !mapDrawing
      stage.classList.toggle('is-drawing', mapDrawing)
      drawBtn.classList.toggle('on', mapDrawing)
      const sp = drawBtn.querySelector('span')
      if (sp) sp.textContent = mapDrawing ? 'Готово' : 'Маршрут'
      if (mapDrawing) toast('Нажимайте или ведите по кружкам, чтобы собрать маршрут')
    }
  }
  const undoBtn = $('#wmapUndo')
  if (undoBtn) {
    undoBtn.onclick = () => {
      if (!mapRoute.length) return
      mapRoute.pop()
      syncRouteToQueue()
      renderWorld()
      renderFooter()
      if (queueOpen) renderQueuePanel()
    }
  }
  const clearBtn = $('#wmapClear')
  if (clearBtn) {
    clearBtn.onclick = () => {
      if (!mapRoute.length) return
      mapRoute = []
      syncRouteToQueue()
      renderWorld()
      renderFooter()
      if (queueOpen) renderQueuePanel()
    }
  }
  const minusBtn = $('#wmapMinus')
  const plusBtn = $('#wmapPlus')
  const scaleBtn = $('#wmapScale')
  const focusBtn = $('#wmapFocus')
  if (minusBtn) minusBtn.onclick = () => magnify(1 / 1.2)
  if (plusBtn) plusBtn.onclick = () => magnify(1.2)
  if (scaleBtn) scaleBtn.onclick = () => resetView()
  if (focusBtn) focusBtn.onclick = () => (current ? centerOn(current.id) : resetView())

  const resetEmptyBtn = $('#wmapResetBtn')
  if (resetEmptyBtn) {
    resetEmptyBtn.onclick = () =>
      run(async () => {
        mapSearchText = ''
        if (searchInp) searchInp.value = ''
        mapArtistLimit = 2
        c.source = 'all'
        c.seed = ''
        await save()
        await fetchWaveMap()
      })
  }
  if (searchInp) {
    searchInp.oninput = () => {
      mapSearchText = searchInp.value
      renderWorld()
      const q = mapSearchText.trim().toLowerCase()
      if (q) {
        const match = mapNodes.find((n) => `${n.track.artist} ${n.track.title}`.toLowerCase().includes(q))
        if (match) centerOn(match.id)
      }
    }
    searchInp.onkeydown = (ev) => {
      if (ev.key === 'Enter' && mapSearchText.trim()) {
        const q = mapSearchText.trim().toLowerCase()
        const match = mapNodes.find((n) => `${n.track.artist} ${n.track.title}`.toLowerCase().includes(q))
        if (match) playNodeById(match.id)
      }
    }
  }
  const menuBtn = $('#wmapMenuBtn')
  if (menuBtn) {
    menuBtn.onclick = () => {
      const side = $('#side')
      if (!side) return
      side.classList.add('map-drawer-open')
      let veil = $('#mapDrawerVeil')
      if (!veil) {
        veil = document.createElement('button')
        veil.id = 'mapDrawerVeil'
        veil.className = 'map-drawer-veil'
        veil.setAttribute('aria-label', 'Закрыть меню')
        veil.onclick = () => {
          side.classList.remove('map-drawer-open')
          veil.remove()
        }
        document.body.append(veil)
      }
    }
  }

  window.__museMapSync = () => {
    syncRouteFromQueue()
    renderWorld()
    renderFooter()
    if (queueOpen) renderQueuePanel()
  }
  window.__museMapExpandPlayer = () => {
    mapDesktopPlayer = true
    renderFooter()
    renderSidebar()
    transform()
  }
  window.__museMapPlayFirst = () => {
    if (mapNodes.length) playNodeById(mapNodes[0].id)
  }

  mapCleanup = () => {
    stage.removeEventListener('pointerdown', onPointerDown)
    stage.removeEventListener('pointermove', onPointerMove)
    stage.removeEventListener('pointerup', onPointerEnd)
    stage.removeEventListener('pointercancel', onPointerEnd)
    stage.removeEventListener('lostpointercapture', onPointerEnd)
    stage.removeEventListener('wheel', onWheel)
    stage.removeEventListener('contextmenu', onContextMenu)
    document.removeEventListener('pointerdown', onDocPointerDown)
    window.removeEventListener('resize', onResize)
    mobileMQ.removeEventListener('change', onMobileChange)
    $('#side')?.classList.remove('map-drawer-open')
    $('#mapDrawerVeil')?.remove()
    delete window.__museMapSync
    delete window.__museMapExpandPlayer
    delete window.__museMapPlayFirst
  }

  if (mapDrawing) stage.classList.add('is-drawing')
  await fetchWaveMap({ initial: true })
}

// --- Screen 3: Library (Playlists first by recent activity; Liked-only default on Albums/Artists/Tracks) ---
async function renderLibrary() {
  const tabs = { playlists: 'Playlists', albums: 'Albums', artists: 'Artists', tracks: 'Tracks' }
  const trackFilters = {
    liked: 'Liked',
    '': 'All',
    audio: 'With audio',
    recent: 'Recent',
    missing: 'Missing',
    rejected: 'Hidden',
    reports: 'AI',
  }

  $('#view').innerHTML = `${renderTopbar(
    'Library',
    tabs[libTab],
    `<button class="btn ghost" data-act="sourceSearch">${icon('search')}<span>Online</span></button><button class="btn primary" data-act="import">${icon('plus')}<span>Add</span></button>`,
    'library',
  )}
  <div class="page-body">
    <div class="spread" style="flex-wrap:wrap">
      <div class="utabs" role="tablist">
        ${Object.entries(tabs)
          .map(([k, label]) => `<button class="${libTab === k ? 'on' : ''}" data-act="libTab" data-id="${k}">${label}</button>`)
          .join('')}
      </div>
      <div class="flex" style="flex-wrap:wrap">
        ${
          libTab === 'albums' || libTab === 'artists'
            ? `<button class="btn filter-toggle ${libLikedOnly ? 'is-on' : ''}" data-act="toggleLikedOnly" aria-pressed="${libLikedOnly}">${icon('heart')}<span>Liked</span></button>`
            : ''
        }
        <label class="prompt-search">
          <span class="p">›</span>
          <input id="query" type="search" value="${e(query)}" placeholder="Filter library">
        </label>
      </div>
    </div>

    ${
      libTab === 'tracks'
        ? `<div class="spread" style="flex-wrap:wrap">
            <div class="filter-strip">
              ${Object.entries(trackFilters)
                .map(([k, label]) => `<button class="${kind === k ? 'on' : ''}" data-act="filter" data-id="${k}">${label}</button>`)
                .join('')}
            </div>
            <div class="wrap">
              ${kind === 'missing' ? `<button class="btn" data-act="sourceBatch">Find audio</button>${query ? '' : '<button class="btn ghost" data-act="sourceAll">For entire library</button>'}` : ''}
              <button class="btn ghost" data-act="sourceStatus">Search queue</button>
            </div>
          </div>`
        : ''
    }
    <div id="results"></div>
  </div>`

  $('#query').oninput = (evt) => {
    query = evt.target.value
    clearTimeout(saveDelay)
    saveDelay = setTimeout(() => run(() => loadLibrary(false)), 200)
  }
  await loadLibrary(false)
}

function renderAlbumCards(list, startIdx = 0) {
  return list
    .map(
      (a, idx) => `<button class="tile-card" data-act="openAlbum" data-id="${startIdx + idx}">
        <div class="tile-art">
          ${a.cover ? `<div class="tile-art-single" style="${coverStyle(a.cover)}"></div>` : `<div class="editorial-cover-fallback">${brandMark()}</div>`}
          <span class="tile-play-badge">${icon('play')}</span>
        </div>
        <div class="tile-meta"><b>${e(a.name)}</b><small>${e(a.artist)}${a.year ? ' · ' + e(a.year) : ''} · ${a.count}</small></div>
      </button>`,
    )
    .join('')
}

function renderArtistRows(list, startIdx = 0) {
  return list
    .map(
      (a, idx) => `<div class="artist-row" data-artist-idx="${startIdx + idx}">
        <button class="artist-pick" data-act="openArtist" data-id="${startIdx + idx}">
          <div class="artist-avatar ${a.cover ? '' : 'no-cover'}" style="${coverStyle(a.cover)}">${a.cover ? '' : icon('mic')}</div>
          <div class="grow"><b>${e(a.name)}</b><small>${plural(a.count, 'track')}</small></div>
        </button>
        <button class="btn ghost" data-act="fromartist" data-id="${e(a.name)}">Flow</button>
      </div>`,
    )
    .join('')
}

async function loadLibrary(append = false) {
  const target = $('#results')
  if (!target || page !== 'library') return

  if (libTab === 'playlists') {
    disconnectScroll()
    const q = query.trim().toLowerCase()
    const lists = [...state.lists]
      .filter((l) => !q || l.name.toLowerCase().includes(q))
      .sort((a, b) => {
        const ta = Math.max(a.activity || 0, recentListTimes[a.id] || 0)
        const tb = Math.max(b.activity || 0, recentListTimes[b.id] || 0)
        if (tb !== ta) return tb - ta
        return b.id - a.id
      })
    target.innerHTML = `<div class="tile-grid">
      ${lists
        .map(
          (l) => `<button class="tile-card" data-act="list" data-id="${l.id}">
            <div class="tile-art">
              <div class="editorial-cover-fallback">${brandMark()}</div>
              ${pinnedLists.has(l.id) ? `<span class="tile-pin-dot">${icon('pin')}</span>` : ''}
              <span class="tile-play-badge">${icon('play')}</span>
            </div>
            <div class="tile-meta"><b>${e(l.name)}</b><small>${plural(l.n, 'track')}</small></div>
          </button>`,
        )
        .join('')}
      <button class="tile-card" data-act="likes">
        <div class="tile-art"><div class="editorial-cover-fallback">${icon('heart')}</div><span class="tile-play-badge">${icon('play')}</span></div>
        <div class="tile-meta"><b>Favorites</b><small>${plural(state.stats.likes, 'track')}</small></div>
      </button>
      <button class="tile-card" data-act="newlist">
        <div class="tile-art"><div class="editorial-cover-fallback">${icon('plus')}</div></div>
        <div class="tile-meta"><b>New playlist</b><small>Create</small></div>
      </button>
    </div>`
    return
  }

  const reqGen = append ? gen : ++gen
  const nextOffset = append ? offset : 0
  if (!append) disconnectScroll()

  if (libTab === 'albums') {
    const params = { q: query, offset: nextOffset, limit: 50, ...(libLikedOnly ? { liked: '1' } : {}) }
    const r = await api('albums?' + new URLSearchParams(params))
    if (reqGen !== gen || page !== 'library' || libTab !== 'albums') return
    if (append) albumCards.push(...r.rows)
    else albumCards = r.rows
    offset = nextOffset + r.rows.length
    more = r.more
    if (!append) {
      target.innerHTML = albumCards.length
        ? `<div class="tile-grid" id="albumGrid">${renderAlbumCards(albumCards)}</div>${sentinelHtml(more)}`
        : libLikedOnly
          ? `<div class="empty-clean"><h3>No liked albums yet</h3><p>Like tracks to see their albums here, or turn off the Liked filter.</p><button class="btn primary" data-act="toggleLikedOnly">Show all albums</button></div>`
          : `<div class="empty-clean"><h3>No albums found</h3><p>Add tracks with album metadata or adjust your filter.</p><button class="btn primary" data-act="import">Add music</button></div>`
    } else {
      const grid = $('#albumGrid')
      if (grid) {
        grid.insertAdjacentHTML('beforeend', renderAlbumCards(r.rows, albumCards.length - r.rows.length))
      }
      if (!more) $('[data-sentinel]')?.remove()
    }
    if (more) attachInfiniteScroll(() => loadLibrary(true))
    else disconnectScroll()
    return
  }

  if (libTab === 'artists') {
    const params = { q: query, offset: nextOffset, limit: 50, ...(libLikedOnly ? { liked: '1' } : {}) }
    const r = await api('artists?' + new URLSearchParams(params))
    if (reqGen !== gen || page !== 'library' || libTab !== 'artists') return
    if (append) artistCards.push(...r.rows)
    else artistCards = r.rows
    offset = nextOffset + r.rows.length
    more = r.more
    if (!append) {
      target.innerHTML = artistCards.length
        ? `<div class="artist-list" id="artistList">${renderArtistRows(artistCards)}</div>${sentinelHtml(more)}`
        : libLikedOnly
          ? `<div class="empty-clean"><h3>No liked artists yet</h3><p>Like tracks to see their artists here, or turn off the Liked filter.</p><button class="btn primary" data-act="toggleLikedOnly">Show all artists</button></div>`
          : `<div class="empty-clean"><h3>No artists found</h3><p>Adjust your filter or add music.</p></div>`
    } else {
      const listEl = $('#artistList')
      if (listEl) {
        listEl.insertAdjacentHTML('beforeend', renderArtistRows(r.rows, artistCards.length - r.rows.length))
      }
      if (!more) $('[data-sentinel]')?.remove()
    }
    if (more) attachInfiniteScroll(() => loadLibrary(true))
    else disconnectScroll()
    return
  }

  const r = await api('tracks?' + new URLSearchParams({ kind, q: query, list: '', offset: nextOffset, limit: 50 }))
  if (reqGen !== gen || page !== 'library' || libTab !== 'tracks') return
  remember(r.rows)
  if (append) entries.push(...r.rows)
  else entries = r.rows
  offset = nextOffset + r.rows.length
  more = r.more
  if (!append) {
    target.innerHTML =
      (entries.length
        ? `<div class="track-list" id="trackFeed">${entries.map((t, i) => renderRow(t, i)).join('')}</div>`
        : kind === 'liked'
          ? `<div class="empty-clean"><h3>No liked tracks yet</h3><p>Like tracks to build your favorites, or turn off the Liked filter.</p><button class="btn primary" data-act="filter" data-id="">Show all tracks</button></div>`
          : `<div class="empty-clean"><h3>Nothing here yet</h3><p>Try another query or add music.</p><button class="btn" data-act="import">Add music</button></div>`) +
      sentinelHtml(more)
  } else {
    const feed = $('#trackFeed')
    const startIdx = entries.length - r.rows.length
    if (feed) feed.insertAdjacentHTML('beforeend', r.rows.map((t, i) => renderRow(t, startIdx + i)).join(''))
    if (!more) $('[data-sentinel]')?.remove()
  }
  if (more) attachInfiniteScroll(() => loadLibrary(true))
  else disconnectScroll()
}

// --- Screen 4: Detail Pages (Playlist, Album, Artist) with Infinite Scroll ---
async function renderDetailTracksPage(opts) {
  const { pageName, rootLabel, title, sub, cover, roundCover = false, queryParams, actionsHtml, emptyText, showAlbum = true } = opts
  const reqGen = ++gen
  disconnectScroll()
  offset = 0
  entries = []
  more = false

  const r = await api('tracks?' + new URLSearchParams({ ...queryParams, offset: 0, limit: 50 }))
  if (reqGen !== gen || page !== pageName) return
  remember(r.rows)
  entries = r.rows
  offset = r.rows.length
  more = r.more
  const heroCover = cover || entries.find((x) => x.cover)?.cover || null

  $('#view').innerHTML = `${renderTopbar(
    'Library',
    title,
    `<button class="btn ghost" data-act="go" data-id="library">Back to Library</button>`,
    'library',
  )}
  <div class="page-body">
    <div class="editorial-hero">
      <div class="editorial-hero-meta">
        <span class="kicker dot">${e(rootLabel)}</span>
        <h1>${e(title)}</h1>
        <p>${e(sub)}</p>
        <div class="editorial-hero-actions">${actionsHtml}</div>
      </div>
      <div class="editorial-hero-art ${roundCover ? 'is-round' : ''}">
        ${heroCover ? `<div class="editorial-cover-single" style="${coverStyle(heroCover)}"></div>` : `<div class="editorial-cover-fallback">${roundCover ? icon('mic') : brandMark()}</div>`}
      </div>
    </div>

    <div class="track-list" id="results">
      ${entries.length ? entries.map((t, i) => renderRow(t, i, { showAlbum })).join('') : `<div class="empty-clean"><h3>${e(emptyText)}</h3></div>`}
    </div>
    ${sentinelHtml(more)}
  </div>`

  if (more) {
    attachInfiniteScroll(async () => {
      const next = await api('tracks?' + new URLSearchParams({ ...queryParams, offset, limit: 50 }))
      if (reqGen !== gen || page !== pageName) return
      remember(next.rows)
      const startIdx = entries.length
      entries.push(...next.rows)
      offset += next.rows.length
      more = next.more
      const feed = $('#results')
      if (feed) feed.insertAdjacentHTML('beforeend', next.rows.map((t, i) => renderRow(t, startIdx + i, { showAlbum })).join(''))
      if (!more) {
        $('[data-sentinel]')?.remove()
        disconnectScroll()
      }
    })
  }
}

async function renderPlaylistPage() {
  const pl = state.lists.find((l) => l.id == pid)
  if (!pl) return go('library')
  const isPinned = pinnedLists.has(pl.id)
  await renderDetailTracksPage({
    pageName: 'playlist',
    rootLabel: 'Playlist',
    title: pl.name,
    sub: plural(pl.n, 'track'),
    queryParams: { list: pid },
    emptyText: 'This playlist is empty',
    actionsHtml: `<button class="play-circle" data-act="playCollection" aria-label="Play all" title="Play all">${icon('play')}</button>
      ${state.canDownload ? `<button class="btn ghost" data-act="downloadPlaylist" data-id="${pid}">${icon('download')}<span>Download all</span></button>` : ''}
      <button class="btn ${isPinned ? 'accent' : ''}" data-act="togglePin" data-id="${pid}">${icon('pin')}<span>${isPinned ? 'Pinned' : 'Pin'}</span></button>
      <button class="btn ghost" data-act="fromlist" data-id="${pid}">${icon('radio')}<span>Flow from playlist</span></button>
      <button class="icon-btn" data-act="deleteList" data-id="${pid}" title="Delete playlist" aria-label="Delete playlist">${icon('trash-2')}</button>`,
  })
}

async function renderAlbumPage() {
  if (!activeAlbum) return go('library')
  const sub = `${activeAlbum.artist}${activeAlbum.year ? ' · ' + activeAlbum.year : ''}${activeAlbum.count ? ' · ' + plural(activeAlbum.count, 'track') : ''}`
  await renderDetailTracksPage({
    pageName: 'album',
    rootLabel: 'Album',
    title: activeAlbum.name,
    sub,
    cover: activeAlbum.cover,
    showAlbum: false,
    queryParams: { album: activeAlbum.name, artist: activeAlbum.artist },
    emptyText: 'No tracks found for this album',
    actionsHtml: `<button class="play-circle" data-act="playCollection" aria-label="Play album" title="Play album">${icon('play')}</button>
      <button class="btn ghost" data-act="fromalbum" data-id="${e(activeAlbum.artist + '\n' + activeAlbum.name)}">${icon('disc-3')}<span>Flow from album</span></button>
      <button class="btn ghost" data-act="fromartist" data-id="${e(activeAlbum.artist)}">${icon('radio')}<span>Flow by artist</span></button>`,
  })
}

async function renderArtistPage() {
  if (!activeArtist) return go('library')
  await renderDetailTracksPage({
    pageName: 'artist',
    rootLabel: 'Artist',
    title: activeArtist.name,
    sub: activeArtist.count ? plural(activeArtist.count, 'track') : 'All library tracks',
    cover: activeArtist.cover,
    roundCover: true,
    queryParams: { artist: activeArtist.name },
    emptyText: 'No tracks found for this artist',
    actionsHtml: `<button class="play-circle" data-act="playCollection" aria-label="Play all" title="Play all">${icon('play')}</button>
      <button class="btn ghost" data-act="fromartist" data-id="${e(activeArtist.name)}">${icon('radio')}<span>Flow by artist</span></button>
      <button class="btn ghost" data-act="artistRule" data-id="${e(activeArtist.name)}">${icon('shield')}<span>Rule</span></button>`,
  })
}

// --- Screen 5: Search (In Library + Global Online Search + Ctrl/Cmd+K) ---
async function renderSearch() {
  disconnectScroll()
  $('#view').innerHTML = `${renderTopbar('Search', searchTab === 'online' ? 'Online' : 'In Library')}
    <div class="page-body">
      <div class="big-search">
        ${icon('search')}
        <input id="pageSearch" type="search" value="${e(searchQuery)}" placeholder="Track, artist, or album…" aria-label="Search">
        ${searchQuery ? ib('clearSearch', 'x', 'Clear') : ''}
      </div>
      <div class="utabs" role="tablist">
        <button class="${searchTab === 'library' ? 'on' : ''}" data-act="searchTab" data-id="library">In Library</button>
        <button class="${searchTab === 'online' ? 'on' : ''}" data-act="searchTab" data-id="online">Online</button>
      </div>
      <div id="searchBody" class="stack"></div>
    </div>`

  const inp = $('#pageSearch')
  inp.focus()
  inp.setSelectionRange(inp.value.length, inp.value.length)
  inp.oninput = (ev) => {
    searchQuery = ev.target.value
    clearTimeout(saveDelay)
    saveDelay = setTimeout(() => run(() => loadSearchResults(false)), searchTab === 'online' ? 350 : 180)
  }
  inp.onkeydown = (ev) => {
    if (ev.key === 'Enter' && searchQuery.trim()) {
      const term = searchQuery.trim()
      searchHistory = [term, ...searchHistory.filter((x) => x.toLowerCase() !== term.toLowerCase())].slice(0, 10)
      saveLS('f_search_hist', searchHistory)
      run(() => loadSearchResults(false))
    }
  }
  await loadSearchResults(false)
}

function renderOnlineRow(song, idx) {
  const srcLabel = sourceShortLabels[song.source] || song.source || 'Online'
  const dur = song.duration ? fmtTime(song.duration) : ''
  const coverHtml = song.cover_url
    ? `<span class="cover" style="${coverStyle(song.cover_url)}"></span>`
    : `<span class="cover no-cover">${icon('music-2')}</span>`
  return `<div class="row online-row">
    <button class="row-pick" data-act="playOnline" data-id="${idx}">
      ${coverHtml}
      <span class="row-meta">
        <span class="row-title-line"><b>${e(song.title)}</b></span>
        <small>${e(song.artist)}${song.album ? ' · ' + e(song.album) : ''}</small>
      </span>
    </button>
    <span class="source-tag">${e(srcLabel)}</span>
    ${song.inLibrary ? '<span class="in-lib-badge">In library</span>' : ''}
    ${dur ? `<time class="row-time badge">${dur}</time>` : ''}
    <div class="online-acts">
      ${ib('likeOnline', 'heart', song.liked ? 'Remove like' : 'Like', idx, song.liked ? 'liked' : '')}
      <button class="btn tinted" data-act="addOnline" data-id="${idx}" ${song.inLibrary ? 'disabled' : ''}>${song.inLibrary ? 'Saved' : 'Add'}</button>
      ${ib('menuOnline', 'ellipsis', 'More', idx)}
    </div>
  </div>`
}

async function loadSearchResults(append = false) {
  const box = $('#searchBody')
  if (!box || page !== 'search') return
  const q = searchQuery.trim()
  if (!q) {
    disconnectScroll()
    box.innerHTML = `<div class="section-block">
      <div class="section-head"><strong>Recent searches</strong>${searchHistory.length ? `<button class="btn ghost" data-act="clearSearchHist">Clear</button>` : '<span class="kicker">0</span>'}</div>
      ${
        searchHistory.length
          ? `<div class="hist-list">${searchHistory
              .map(
                (term, idx) =>
                  `<div class="hist-item"><button class="hist-pick" data-act="applySearch" data-id="${e(term)}">${icon('history')}<span>${e(term)}</span></button>${ib('delSearchHist', 'x', 'Remove', String(idx))}</div>`,
              )
              .join('')}</div>`
          : `<div class="empty-clean"><p>No recent searches yet.</p></div>`
      }
    </div>`
    return
  }

  if (searchTab === 'online') {
    const enabledSources = state.sources.filter((name) => state.permissions[name])
    if (!enabledSources.length) {
      disconnectScroll()
      box.innerHTML = `<div class="empty-clean"><h3>No online sources enabled</h3><p>Enable at least one music source in Settings to search online.</p><button class="btn primary" data-act="go" data-id="settings">Open Settings</button></div>`
      return
    }
    if (!append) {
      const seq = ++searchSeq
      disconnectScroll()
      onlineLoading = true
      onlineError = ''
      onlineRows = []
      onlineRendered = 0
      box.innerHTML = `<div class="scroll-sentinel">${icon('loader', 'spin')}<span>Searching online…</span></div>`
      try {
        const res = await api('sources/search', { source: 'all', query: q })
        if (seq !== searchSeq || page !== 'search' || searchTab !== 'online') return
        onlineRows = res.rows || []
      } catch (err) {
        if (seq !== searchSeq || page !== 'search' || searchTab !== 'online') return
        onlineError = err.message
      } finally {
        if (seq === searchSeq) onlineLoading = false
      }
      if (onlineError) {
        box.innerHTML = `<div class="empty-clean"><h3>Search failed</h3><p>${e(onlineError)}</p></div>`
        return
      }
      if (!onlineRows.length) {
        box.innerHTML = `<div class="empty-clean"><h3>No matches online</h3><p>Try a different query or enable more sources in Settings.</p></div>`
        return
      }
      const chunk = onlineRows.slice(0, 12)
      onlineRendered = chunk.length
      box.innerHTML = `<div class="track-list" id="onlineFeed">${chunk.map((s, i) => renderOnlineRow(s, i)).join('')}</div>${sentinelHtml(onlineRendered < onlineRows.length)}`
    } else {
      const feed = $('#onlineFeed')
      const chunk = onlineRows.slice(onlineRendered, onlineRendered + 12)
      if (feed) feed.insertAdjacentHTML('beforeend', chunk.map((s, i) => renderOnlineRow(s, onlineRendered + i)).join(''))
      onlineRendered += chunk.length
      if (onlineRendered >= onlineRows.length) $('[data-sentinel]')?.remove()
    }
    if (onlineRendered < onlineRows.length) attachInfiniteScroll(() => loadSearchResults(true))
    else disconnectScroll()
    return
  }

  const seq = append ? searchSeq : ++searchSeq
  const nextOffset = append ? searchRows.length : 0
  if (!append) disconnectScroll()
  const r = await api('tracks?' + new URLSearchParams({ q, offset: nextOffset, limit: 50 }))
  if (seq !== searchSeq || page !== 'search' || searchTab !== 'library') return
  remember(r.rows)
  if (append) searchRows.push(...r.rows)
  else searchRows = r.rows
  entries = searchRows
  searchMore = r.more

  if (!append) {
    box.innerHTML = searchRows.length
      ? `<div class="track-list" id="searchFeed">${searchRows.map((t, i) => renderRow(t, i)).join('')}</div>${sentinelHtml(searchMore)}`
      : `<div class="empty-clean"><h3>No matches in library</h3><p>Try searching across your enabled online sources.</p><button class="btn primary" data-act="searchTab" data-id="online">Search Online</button></div>`
  } else {
    const feed = $('#searchFeed')
    const startIdx = searchRows.length - r.rows.length
    if (feed) feed.insertAdjacentHTML('beforeend', r.rows.map((t, i) => renderRow(t, startIdx + i)).join(''))
    if (!searchMore) $('[data-sentinel]')?.remove()
  }
  if (searchMore) attachInfiniteScroll(() => loadSearchResults(true))
  else disconnectScroll()
}

// --- Screen 6: History (GET /api/history with infinite scroll) ---
function dayLabel(ts) {
  const d = new Date(ts * 1000)
  const now = new Date()
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const startYesterday = startToday - 86400000
  if (d.getTime() >= startToday) return 'Today'
  if (d.getTime() >= startYesterday) return 'Yesterday'
  return d.toLocaleDateString('en-US', { day: 'numeric', month: 'long' })
}

function buildHistoryGroupsHtml() {
  const filtered = historyRows.filter((item) => {
    if (historyFilter === 'all') return true
    if (historyFilter === 'like') return item.track.liked
    if (historyFilter === 'finish') return item.action === 'finish' || item.action === 'repeat'
    if (historyFilter === 'skip') return item.action === 'skip'
    return true
  })
  const groups = new Map()
  for (const item of filtered) {
    const label = dayLabel(item.at)
    if (!groups.has(label)) groups.set(label, [])
    groups.get(label).push(item)
  }
  if (!groups.size) {
    return `<div class="empty-clean"><h3>No listening history yet</h3><p>Tracks you play will show up here.</p></div>`
  }
  return [...groups.entries()]
    .map(([day, items]) => {
      let prevKey = null
      const rowsHtml = []
      for (let i = 0; i < items.length; i++) {
        const x = items[i]
        if (x.source) {
          const sKey = sourceKey(x.source)
          if (sKey !== prevKey) {
            rowsHtml.push(
              `<div class="queue-divider">${icon(sourceIcon(x.source.type))}<span>${e(queueDividerLabel(x.source))}</span></div>`,
            )
            prevKey = sKey
          }
        } else {
          prevKey = null
        }
        rowsHtml.push(
          renderRow(x.track, i, {
            showNum: false,
            when: new Date(x.at * 1000).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }),
          }),
        )
      }
      return `<div class="section-block">
        <div class="section-head"><strong>${e(day)}</strong><span class="kicker">${items.length}</span></div>
        <div class="track-list">${rowsHtml.join('')}</div>
      </div>`
    })
    .join('')
}

async function renderHistory(append = false) {
  const reqGen = append ? gen : ++gen
  if (!append) {
    disconnectScroll()
    const r = await api('history?offset=0&limit=50')
    if (reqGen !== gen || page !== 'history') return
    historyRows = r.rows
    historyMore = r.more
    remember(historyRows.map((x) => x.track))
    entries = historyRows.map((x) => x.track)
  }
  const filters = { all: 'All', finish: 'Finished', like: 'Liked', skip: 'Skipped' }

  if (!append || !$('#historyGroups')) {
    $('#view').innerHTML = `${renderTopbar('History', filters[historyFilter], `<button class="btn ghost" data-act="go" data-id="listen">${icon('audio-lines')}<span>To player</span></button>`)}
      <div class="page-body">
        <div class="filter-strip">
          ${Object.entries(filters)
            .map(([k, label]) => `<button class="${historyFilter === k ? 'on' : ''}" data-act="histFilter" data-id="${k}">${label}</button>`)
            .join('')}
        </div>
        <div id="historyGroups" class="stack" style="gap:28px">${buildHistoryGroupsHtml()}</div>
        ${sentinelHtml(historyMore)}
      </div>`
  } else {
    $('#historyGroups').innerHTML = buildHistoryGroupsHtml()
    if (!historyMore) $('[data-sentinel]')?.remove()
  }

  if (historyMore) {
    attachInfiniteScroll(async () => {
      const r = await api(`history?offset=${historyRows.length}&limit=50`)
      if (reqGen !== gen || page !== 'history') return
      historyRows.push(...r.rows)
      historyMore = r.more
      remember(r.rows.map((x) => x.track))
      entries = historyRows.map((x) => x.track)
      $('#historyGroups').innerHTML = buildHistoryGroupsHtml()
      if (!historyMore) {
        $('[data-sentinel]')?.remove()
        disconnectScroll()
      }
    })
  } else {
    disconnectScroll()
  }
}

// --- Screen 7: Settings (General + External Sources + Analytics) ---
const sourceTools = createSources({
  api,
  state: () => state,
  modal,
  sheet,
  toast,
  run,
  btn,
  e,
  time: fmtTime,
  update,
  completed: async () => {
    state = await api('state')
    renderSidebar()
    if (page === 'library') await loadLibrary(false)
    else if (page === 'listen') renderListen()
    else if (page === 'settings') await renderSettings()
  },
})

function toggle(k, label, value = draft?.[k]) {
  return `<label class="flat-row" style="cursor:pointer"><span>${label}</span><input type="checkbox" class="switch" data-key="${k}" ${value ? 'checked' : ''}></label>`
}

async function renderSettings() {
  if (settingsTab === 'analytics' && !analysisData) {
    analysisData = await api('analysis')
    if (page !== 'settings') return
  }

  const tabs = { general: 'General', analytics: 'Analytics' }
  const body =
    settingsTab === 'analytics' && analysisData
      ? `<div class="stack" style="gap:24px">
          <div class="metrics-row">
            <div><span class="kicker">Total tracks</span><strong>${state.stats.total}</strong></div>
            <div><span class="kicker">Playable</span><strong>${state.stats.playable}</strong></div>
            <div><span class="kicker">Favorites</span><strong>${state.stats.likes}</strong></div>
            <div><span class="kicker">Plays</span><strong>${state.stats.plays}</strong></div>
          </div>
          <div class="grid-2">
            <div>
              <div class="section-head"><strong>Signal weights</strong><span class="kicker">${c.auto ? 'auto' : 'manual'}</span></div>
              ${Object.entries(models)
                .map(([k, name]) => {
                  const m = analysisData.models[k]
                  const v = (c.auto ? state.learned : c.weights)[k]
                  return `<div class="signal-row">
                    <span>${name}</span>
                    <div class="signal-meter"><i style="width:${Math.min(100, v * 100)}%"></i></div>
                    <span class="mono muted" style="text-align:right">${m.count} · ${m.count ? (m.error / m.count).toFixed(2) : '—'} <b style="color:var(--ink)">${v.toFixed(2)}</b></span>
                  </div>`
                })
                .join('')}
            </div>
            <div>
              <div class="section-head"><strong>Top genres (7 days)</strong><span class="kicker">now / prev</span></div>
              <div class="flat-list">
                ${analysisData.genres.map((x) => `<div class="flat-row"><span>${e(x.genre)}</span><span class="mono">${x.current} / ${x.previous}</span></div>`).join('') || '<div class="flat-row muted">No genre listening data yet.</div>'}
              </div>
            </div>
          </div>
          <details>
            <summary>Training history</summary>
            <div class="flat-list">
              <div class="flat-row"><span>Reset to default weights</span><button class="btn" data-act="rollback" data-id="0">Default weights</button></div>
              ${analysisData.versions
                .map(
                  (x) =>
                    `<div class="flat-row"><span>#${x.id} · ${actions[x.reason] || e(x.reason)}<small>${new Date(x.at * 1000).toLocaleString('en-US')}</small></span><button class="btn ghost" data-act="rollback" data-id="${x.id}">Restore</button></div>`,
                )
                .join('')}
            </div>
          </details>
        </div>`
      : `<div class="stack" style="gap:24px">
          <div class="flat-list">
            <div class="flat-row"><div><div>Flow settings</div><small>Sound profile, familiarity, AI filter, weights, and presets</small></div><button class="btn" data-act="tune">Configure</button></div>
          </div>
          ${sourceTools.settings(toggle)}
          <div class="box stack">
            <div class="spread"><h2>Метаданные и обогащение</h2><button class="btn ghost" data-act="runEnrich">${icon('sparkles')}<span>Запустить обогащение</span></button></div>
            <p>Фоновое обогащение тегами, связями и кандидатами для рекомендаций.</p>
            ${toggle('enrichment', 'Разрешить фоновое обогащение метаданных', !!state.permissions.enrichment)}
            ${
              state.enrich
                ? `<div class="metrics-row enrich-metrics">
                    <div><span class="kicker">Библиотека</span><strong>${state.enrich.library ?? state.stats.total}</strong></div>
                    <div><span class="kicker">С тегами</span><strong>${state.enrich.with_tags ?? 0}</strong></div>
                    <div><span class="kicker">Со связями</span><strong>${state.enrich.with_links ?? 0}</strong></div>
                    <div><span class="kicker">Кандидаты</span><strong>${state.enrich.candidates ?? 0}</strong></div>
                  </div>`
                : ''
            }
          </div>
          <div class="box stack">
            <div class="spread">
              <h2>Google Drive архив и Pre-fetch</h2>
              <span class="gdrive-status-pill ${state.gdrive?.configured ? 'is-on' : ''}">${state.gdrive?.configured ? e(state.gdrive.remote || 'Подключён') : state.gdrive?.rclone_available ? 'Не настроен (GDRIVE_REMOTE)' : 'rclone не найден'}</span>
            </div>
            <p>Холодный архив треков в Google Drive (через rclone) и обмен фичами с GPU/CPU-воркером.</p>
            ${toggle('prefetch_pool', 'Ночной pre-fetch кандидатов в пул', !!state.permissions.prefetch_pool)}
            ${
              state.gdrive
                ? `<div class="metrics-row enrich-metrics">
                    <div><span class="kicker">В архиве</span><strong>${state.gdrive.archived_tracks ?? 0}</strong></div>
                    <div><span class="kicker">Ждут анализа</span><strong>${state.gdrive.pending_audio_features ?? 0}</strong></div>
                    <div><span class="kicker">Pre-fetch сегодня</span><strong>${state.gdrive.daily_prefetched ?? 0} / ${state.gdrive.daily_limit ?? 500}</strong></div>
                    <div><span class="kicker">В кеше</span><strong>${state.gdrive.local_cache_tracks ?? 0}</strong></div>
                  </div>`
                : ''
            }
            ${state.gdrive?.last_sync ? `<small>Последняя синхронизация: ${new Date(state.gdrive.last_sync * 1000).toLocaleString('ru-RU')}</small>` : ''}
            <div class="wrap">
              <button class="btn" data-act="gdriveSync">${icon('refresh-cw')}<span>Синхронизировать фичи / манифест</span></button>
              <button class="btn ghost" data-act="gdrivePrefetch">${icon('download')}<span>Докачать 10 треков в пул</span></button>
            </div>
          </div>
          <div class="box stack">
            <div class="spread"><h2>Artists</h2><button class="btn ghost" data-act="rules">Add rule</button></div>
            <p>Block removes an artist from Flow. Allowlist disables the AI filter for them.</p>
            <div class="flat-list">
              ${Object.entries(state.rules)
                .map(([k, v]) => `<div class="flat-row"><span><b>${e(k)}</b> <small>${v === 'block' ? 'Blocked' : 'Allowlisted'}</small></span>${ib('unrule', 'x', 'Remove rule', k)}</div>`)
                .join('') || '<div class="flat-row muted">No rules yet</div>'}
            </div>
          </div>
          <div class="box stack">
            <h2>Storage</h2>
            <p>Audio is available for ${state.stats.playable} of ${state.stats.total} tracks. Cache limit: ${state.cache} MB.</p>
            <label class="flat-row"><span>Prefetch upcoming tracks</span><select class="compact-select" id="prefetch">${Array.from({ length: state.maxPrefetch + 1 }, (_, n) => `<option value="${n}" ${state.prefetch === n ? 'selected' : ''}>${n || 'Off'}</option>`).join('')}</select></label>
            <div class="wrap"><button class="btn" data-act="import">Import</button>${state.password ? '<button class="btn danger" data-act="logout">Sign out</button>' : ''}</div>
          </div>
        </div>`

  $('#view').innerHTML = `${renderTopbar('Settings', tabs[settingsTab])}
    <div class="page-body">
      <div class="utabs" role="tablist">
        ${Object.entries(tabs)
          .map(([k, label]) => `<button class="${settingsTab === k ? 'on' : ''}" data-act="settingsTab" data-id="${k}">${label}</button>`)
          .join('')}
      </div>
      ${body}
    </div>`

  const depth = $('#prefetch')
  if (depth) {
    depth.onchange = () =>
      run(async () => {
        depth.disabled = true
        try {
          state = await api('settings', { prefetch: Number(depth.value) })
          prefetchQueue()
          toast('Prefetch setting saved')
        } finally {
          depth.value = state.prefetch
          depth.disabled = false
        }
      })
  }
  $$('#view [data-key]').forEach((el) => {
    el.onchange = () =>
      run(async () => {
        const controls = $$('#view [data-key]')
        controls.forEach((input) => (input.disabled = true))
        try {
          state = await api('settings', {
            permissions: { ...state.permissions, [el.dataset.key]: el.checked },
          })
          toast('Permissions saved')
        } finally {
          controls.forEach((input) => {
            input.checked = !!state.permissions[input.dataset.key]
            input.disabled = false
          })
        }
      })
  })
}

async function go(p) {
  popover.close()
  disconnectScroll()
  if (mapCleanup && p !== 'map') {
    mapCleanup()
    mapCleanup = null
  }
  page = p
  document.body.classList.toggle('page-map', p === 'map')
  $('#side')?.classList.remove('map-drawer-open')
  $('#mapDrawerVeil')?.remove()
  sheet.close()
  window.scrollTo(0, 0)
  if (p !== 'album') activeAlbum = null
  if (p !== 'artist') activeArtist = null
  if (p !== 'library' && p !== 'playlist') pid = ''
  renderSidebar()
  syncAmbient()
  renderMiniPlayer()
  if (p === 'listen') renderListen()
  if (p === 'flow') renderFlowPage()
  if (p === 'map') await renderMapPage()
  if (p === 'library') await renderLibrary()
  if (p === 'playlist') await renderPlaylistPage()
  if (p === 'album') await renderAlbumPage()
  if (p === 'artist') await renderArtistPage()
  if (p === 'search') await renderSearch()
  if (p === 'history') await renderHistory(false)
  if (p === 'settings') await renderSettings()
}

// --- Mini-Player & Progress ---
function fraction() {
  return audio.duration ? Math.min(1, audio.currentTime / audio.duration) : 0
}

function renderMiniPlayer() {
  const el = $('#player')
  if (!current || page === 'listen' || page === 'map') {
    el.hidden = true
    return
  }
  const t = current
  const loading = Boolean(preparingIds.has(t.id) || (loadingCurrent && audio.paused))
  el.hidden = false
  el.style.setProperty('--p', fraction() * 100 + '%')
  el.innerHTML = `<div class="mini-progress"><i></i></div>
    ${coverEl(t)}
    <button class="mini-track-btn" data-act="go" data-id="listen" aria-label="Open player">
      <b class="ellipsis">${e(t.title)}</b>
      <small class="ellipsis">${loading ? 'Loading track…' : e(t.artist)}</small>
    </button>
    ${ib(t.liked ? 'unlike' : 'like', 'heart', t.liked ? 'Remove like' : 'Like', t.id, 'hide-mobile ' + (t.liked ? 'liked' : ''))}
    <button class="mini-play solid" data-act="pause" aria-label="${loading || !audio.paused ? 'Pause' : 'Play'}" title="${loading ? 'Отменить загрузку' : audio.paused ? 'Play' : 'Pause'}">${icon(loading ? 'loader' : audio.paused ? 'play' : 'pause', loading ? 'spin' : '')}</button>
    ${ib('next', 'skip-forward', 'Next')}`
}

function progress() {
  const frac = fraction()
  const p = frac * 100 + '%'
  if ($('#heroSeek')) $('#heroSeek').style.setProperty('--p', p)
  const isPrep = Boolean(current && (preparingIds.has(current.id) || (loadingCurrent && audio.paused)))
  if ($('#elapsed') && current && !isPrep) $('#elapsed').textContent = fmtTime(audio.currentTime)
  if ($('#end') && Number.isFinite(audio.duration)) $('#end').textContent = fmtTime(audio.duration)
  if ($('#seek')) $('#seek').value = frac
  if ($('#mapSeek') && current) {
    $('#mapSeek').value = frac
    $('#mapSeek').style.setProperty('--pos', p)
  }
  if ($('#mapElapsed') && current && !isPrep) $('#mapElapsed').textContent = fmtTime(audio.currentTime)
  if ($('#mapEnd') && Number.isFinite(audio.duration)) $('#mapEnd').textContent = fmtTime(audio.duration)
  if (!$('#player').hidden) $('#player').style.setProperty('--p', p)
}

// --- Playback, On-Demand Streaming, Prefetch, Wave & Feedback ---
let revision = 0
let cycle = []
let finished = false
let seekCount = 0
let restoredRanges = []
let pendingRefill = null
let awaitingNext = false
let transientFailures = 0
let offlineResume = null
let lastWrite = Promise.resolve()

const recentIds = () => [...past.slice(-99), current].filter(Boolean).map((t) => t.id)

function updateTrackIcons(id) {
  const t = current?.id === id ? current : lookup.get(id)
  if (!t) return
  if (current?.id === id) {
    renderMiniPlayer()
    if (page === 'listen') renderListen()
  }
  for (const row of $$('[data-track="' + id + '"]')) rerenderRowEl(row)
}

const prefetchQueue = createPrefetcher({
  api,
  audio,
  state: () => state,
  queue: () => queue,
  current: () => current,
  onStart: (id) => {
    preparingIds.add(id)
    updateTrackIcons(id)
  },
  onDone: (id, cached) => {
    preparingIds.delete(id)
    if (cached) {
      api('track/' + id)
        .then(update)
        .catch(() => updateTrackIcons(id))
    } else {
      updateTrackIcons(id)
    }
  },
})

function update(t) {
  for (const x of [current, lookup.get(t.id), ...entries, ...queue, ...past, ...searchRows]) {
    if (x?.id === t.id) Object.assign(x, t)
  }
  for (const item of historyRows) {
    if (item.track?.id === t.id) Object.assign(item.track, t)
  }
  lookup.set(t.id, lookup.get(t.id) || t)
  if (current?.id === t.id) {
    syncPlaybackUI()
  } else {
    for (const row of $$('[data-track="' + t.id + '"]')) rerenderRowEl(row)
  }
}

async function safePlay() {
  try {
    await audio.play()
  } catch (err) {
    if (err?.name === 'AbortError' || err?.name === 'NotSupportedError') return
    if (err?.name === 'NotAllowedError') toast('Press play in the player')
    else throw err
  }
}

function pollStreamingTrack(trackId) {
  if (streamingPolls.has(trackId)) return
  let attempts = 0
  const tick = async () => {
    attempts++
    try {
      const fresh = await api('track/' + trackId)
      update(fresh)
      if (fresh.storage !== 'streaming' || attempts >= 60) {
        streamingPolls.delete(trackId)
        return
      }
      streamingPolls.set(trackId, setTimeout(tick, 1500))
    } catch {
      streamingPolls.delete(trackId)
    }
  }
  streamingPolls.set(trackId, setTimeout(tick, 1500))
}

async function prepareTrack(t, playAfter = false, expectedGen = playGen) {
  if (!state.canDownload) {
    if (playAfter && expectedGen === playGen) loadingCurrent = false
    if (!t.playable) return sourceTools.enqueue([t])
    return false
  }
  failedIds.delete(t.id)
  preparingIds.add(t.id)
  update(t)
  try {
    const res = await api('prepare/' + t.id, { protect: queue.slice(0, 10).map((x) => x.id) })
    preparingIds.delete(t.id)
    if (res.track) {
      remember([res.track])
      update(res.track)
      t = lookup.get(t.id) || res.track
    }
    if (res.streaming) pollStreamingTrack(t.id)
    if (playAfter && expectedGen !== playGen) {
      syncPlaybackUI()
      return false
    }
    if (!res.ready && !t.playable) {
      if (playAfter && expectedGen === playGen) loadingCurrent = false
      failedIds.add(t.id)
      update(t)
      if (!playAfter || expectedGen === playGen) toast('Failed to download · ' + t.title)
      return false
    }
    if (playAfter && expectedGen === playGen) startAudio(t, null, expectedGen)
    return true
  } catch (err) {
    preparingIds.delete(t.id)
    if (playAfter && expectedGen === playGen) loadingCurrent = false
    if (playAfter && expectedGen !== playGen) {
      syncPlaybackUI()
      return false
    }
    failedIds.add(t.id)
    update(t)
    if (!playAfter || expectedGen === playGen) toast(err.message)
    return false
  }
}

function startAudio(t, restore = null, expectedGen = playGen) {
  if (expectedGen !== playGen) {
    loadingCurrent = false
    return
  }
  loadingCurrent = restore === null
  audio.src = '/api/play/' + t.id
  audio.onloadedmetadata = () => {
    if (expectedGen !== playGen) return
    if (restore !== null && Number.isFinite(audio.duration)) {
      audio.currentTime = Math.min(restore, Math.max(0, audio.duration - 0.5))
      progress()
    }
  }
  if (restore === null) {
    safePlay()
      .catch((err) => {
        if (expectedGen === playGen) {
          loadingCurrent = false
          syncPlaybackUI()
          toast(err.message)
        }
      })
  }
  if ('mediaSession' in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: t.title,
      artist: t.artist,
      album: t.meta?.album || 'Muse',
      artwork: t.cover ? [{ src: t.cover }] : [],
    })
  }
  document.title = `Muse · ${t.title} — ${t.artist}`
  syncPlaybackUI()
  prefetchQueue()
}

function play(t, back = false, restore = null, ranges = []) {
  if (!t) return
  const myGen = ++playGen
  if (current && !back && current.id !== t.id) past.push(current)
  if (past.length > 150) past.shift()
  awaitingNext = false
  transientFailures = 0
  offlineResume = null
  restoredRanges = ranges || []
  current = t
  finished = false
  playLogged = restore !== null
  seekCount = 0
  trackTimer = 0
  cycle.push(t.id)
  if (cycle.length > 1500) cycle.shift()
  remember([t])

  if (!t.playable && state.canDownload && restore === null) {
    loadingCurrent = true
    audio.pause()
    syncPlaybackUI()
    run(() => prepareTrack(t, true, myGen))
  } else {
    startAudio(t, restore, myGen)
  }
  if (restore === null && waveMode && queue.length < 4 && !pendingRefill) run(() => refill())
}

function previous() {
  if (audio.currentTime > 4 || !past.length) {
    audio.currentTime = 0
    return
  }
  if (current) queue.unshift({ ...current, queuedByUser: true })
  play(past.pop(), true)
}

function feedback(t, act, heard = coverage(audio, restoredRanges)) {
  let queueFeatures
  if (act === 'progress' && t === current) {
    queueFeatures = {}
    for (const item of [t, ...queue.slice(0, 30)]) {
      if (item?.why?.features && Object.keys(item.why.features).length) {
        queueFeatures[item.id] = item.why.features
      }
    }
  }
  const payload = {
    ...(act === 'progress' && t === current
      ? {
          position: audio.currentTime,
          ranges: heard.ranges,
          queue: queue.slice(0, 30).map((x) => x.id),
          wave: waveMode,
          queueFeatures,
        }
      : {}),
    id: t.id,
    action: act,
    fraction: heard.fraction,
    seeks: seekCount,
    features: t.why?.features || {},
    source: t.queueSource || playContext,
  }
  const pending = lastWrite.then(() => api('event', payload))
  lastWrite = pending.catch(() => {})
  return pending.then((result) => {
    state.learned = result.learned
    if (act !== 'progress' && act !== 'play') update(result.track)
  })
}

function checkpoint() {
  if (!current || finished || audio.ended || audio.error || !audio.currentTime || !navigator.onLine) return
  trackTimer = Date.now()
  feedback(current, 'progress').catch(() => {})
}

function advance(skip = true) {
  if (!current) return
  if (skip && !finished) {
    const heard = coverage(audio, restoredRanges)
    const early = heard.fraction < 0.35
    const recorded = feedback(current, early ? 'skip' : 'leave', heard)
    if (early) {
      context.push([current.id, -(c.skipPenalty ?? 0.35)])
      context = context.slice(-10)
    }
    const active = waveMode
    run(async () => {
      await recorded
      if (!active || !waveMode) return
      if (early) await rebalanceQueue()
      else if (queue.length < 4 && !pendingRefill) await refill()
    })
  } else if (waveMode && queue.length < 4 && !pendingRefill) {
    run(() => refill())
  }
  if (queue.length) play(queue.shift())
  else {
    finished = true
    loadingCurrent = false
    audio.pause()
    if (waveMode && pendingRefill) awaitingNext = true
    else toast('End of queue')
  }
}

function pause() {
  const isPrep = Boolean(current && (preparingIds.has(current.id) || (loadingCurrent && audio.paused)))
  if (isPrep) {
    playGen++
    loadingCurrent = false
    if (current) preparingIds.delete(current.id)
    audio.pause()
    syncPlaybackUI()
    return
  }
  if (!audio.paused) {
    playGen++
    loadingCurrent = false
    audio.pause()
    syncPlaybackUI()
    return
  }
  if (offlineResume) {
    retryOffline()
    return
  }
  if (current && !current.playable && state.canDownload) {
    const myGen = ++playGen
    loadingCurrent = true
    syncPlaybackUI()
    run(() => prepareTrack(current, true, myGen))
    return
  }
  if (current && (!audio.src || !audio.src.endsWith('/api/play/' + current.id))) {
    const myGen = ++playGen
    startAudio(current, null, myGen)
    return
  }
  if (finished) {
    awaitingNext = false
    seek(audio, 0)
    finished = false
    restoredRanges = []
  }
  run(() => safePlay())
}

function stopWave() {
  waveMode = false
  liveVibe = null
  awaitingNext = false
  pendingRefill = null
  revision++
}

function currentFlowContext() {
  if (c.source === 'vibe' || c.source === 'preset') {
    return { type: 'vibe', name: sourceName(), id: c.seed }
  }
  return { type: 'flow', name: modes[c.mode][0], id: c.mode }
}

async function requestWave(playAudio, exclude = [], tail = []) {
  return api('wave', {
    cfg: c,
    audio: playAudio,
    onDemand: Boolean(playAudio && state.canDownload),
    exclude,
    tail,
    context,
    ...(c.source === 'preset' && Array.isArray(customPresetVector) ? { presetVector: customPresetVector } : {}),
  })
}

function rebalanceQueue({ resetOffset = false } = {}) {
  if (!waveMode) return Promise.resolve()
  const rev = ++revision
  const flowCtx = currentFlowContext()
  const off = resetOffset ? 0 : Math.max(0, Math.min(5, Number(c.rebalanceOffset ?? 0)))
  const pending = api('wave/rebalance', {
    cfg: c,
    audio: true,
    onDemand: Boolean(state.canDownload),
    exclude: cycle.slice(-1500),
    tail: recentIds(),
    context,
    queue: queue.map((t) => t.id),
    offset: off,
    ...(c.source === 'preset' && Array.isArray(customPresetVector) ? { presetVector: customPresetVector } : {}),
  })
    .then((r) => {
      if (rev !== revision || !waveMode) return
      liveVibe = r.vibe || null
      const locked = queue.slice(0, off)
      const lockedIds = new Set(locked.map((t) => t.id))
      if (current) lockedIds.add(current.id)
      const pinnedAfter = queue.slice(off).filter((t) => t.queuedByUser && !lockedIds.has(t.id))
      for (const p of pinnedAfter) lockedIds.add(p.id)
      const incoming = (r.rows || [])
        .filter((t) => !lockedIds.has(t.id))
        .map((t) => tagSource(t, flowCtx))
      queue = [...locked, ...pinnedAfter, ...incoming]
      remember(queue)
      syncListenQueueAndVibe()
      prefetchQueue()
    })
    .catch(() => {})
    .finally(() => {
      if (pendingRefill !== pending) return
      pendingRefill = null
      if (awaitingNext && waveMode && rev === revision) {
        awaitingNext = false
        if (queue.length) play(queue.shift())
        else toast('No more matching tracks')
      }
    })
  pendingRefill = pending
  return pending
}

function refill(reset = false) {
  if (!waveMode) return
  const rev = ++revision
  if (reset) cycle = recentIds()
  const flowCtx = currentFlowContext()
  const pending = requestWave(true, cycle.slice(-1500), recentIds())
    .then((r) => {
      if (rev !== revision || !waveMode) return
      if (r.vibe) liveVibe = r.vibe
      const pinned = queue.filter((t) => t.queuedByUser)
      const keepCount = reset ? 0 : Math.max(state.prefetch || 5, 5)
      const kept = reset ? [] : queue.filter((t) => !t.queuedByUser).slice(0, keepCount)
      const omitted = new Set([...cycle, ...pinned.map((t) => t.id), ...kept.map((t) => t.id)])
      const incoming = r.rows.filter((t) => !omitted.has(t.id)).map((t) => tagSource(t, flowCtx))
      queue = [...kept, ...incoming, ...pinned]
      remember(queue)
      if (page === 'listen') syncListenQueueAndVibe()
    })
    .finally(() => {
      if (pendingRefill !== pending) return
      pendingRefill = null
      if (awaitingNext && waveMode && rev === revision) {
        awaitingNext = false
        if (queue.length) play(queue.shift())
        else toast('No more matching tracks')
      }
    })
  pendingRefill = pending
  return pending
}

async function launch() {
  if (!state.stats.playable && !state.canDownload) await refresh()
  if (!state.stats.playable && !state.canDownload) return importDialog()
  stopWave()
  context = []
  cycle = []
  liveVibe = null
  waveMode = true
  const flowCtx = currentFlowContext()
  playContext = flowCtx
  const rev = ++revision
  const r = await requestWave(true).catch((err) => {
    if (rev === revision) stopWave()
    throw err
  })
  if (rev !== revision) return
  liveVibe = r.vibe || null
  if (!r.rows.length) {
    waveMode = false
    modal(
      'No matching audio',
      `<p>Missing files: ${r.stats.missing || 0}. Filtered by familiarity: ${r.stats.familiar || 0}.</p>
      <div class="wrap"><button class="btn primary" data-act="tune">Adjust settings</button><button class="btn" data-act="import">Upload audio</button></div>`,
    )
    return
  }
  remember(r.rows)
  queue = r.rows.map((t) => tagSource(t, flowCtx))
  play(queue.shift(), false)
  await go('listen')
}

function retryOffline() {
  if (!offlineResume || !navigator.onLine) return
  const { position, ranges } = offlineResume
  offlineResume = null
  restoredRanges = ranges
  audio.onloadedmetadata = () => seek(audio, position)
  audio.load()
  run(() => safePlay())
}

audio.onseeking = () => {
  seekCount++
}
audio.onplaying = () => {
  loadingCurrent = false
  transientFailures = 0
  if (current && !playLogged) {
    playLogged = true
    feedback(current, 'play', { fraction: 0, ranges: [] }).catch(() => {})
  }
  syncPlaybackUI()
  prefetchQueue()
}
audio.onpause = () => {
  loadingCurrent = false
  syncPlaybackUI()
  checkpoint()
}
audio.ontimeupdate = () => {
  progress()
  if (!audio.paused && (!trackTimer || Date.now() - trackTimer > 20000)) checkpoint()
}
audio.onended = () => {
  const endedTrack = current
  const heard = coverage(audio, restoredRanges)
  const act = heard.fraction < 0.95 ? 'leave' : endedTrack.plays ? 'repeat' : 'finish'
  const shouldRebalance = waveMode && (queue.length > 0 || !pendingRefill) && (act === 'finish' || act === 'repeat')
  finished = true
  loadingCurrent = false
  const recorded = feedback(endedTrack, act, heard).catch(() => {})
  if (shouldRebalance) {
    context.push([endedTrack.id, act === 'repeat' ? (c.repeatBoost ?? 0.65) : 0.45])
    context = context.slice(-10)
    const active = waveMode
    run(async () => {
      await recorded
      if (active && waveMode) await rebalanceQueue()
    })
  }
  advance(false)
}
audio.onerror = () => {
  loadingCurrent = false
  if (!current || !audio.error) return
  if (!navigator.onLine || audio.error.code === MediaError.MEDIA_ERR_NETWORK) {
    offlineResume = { position: audio.currentTime, ranges: coverage(audio, restoredRanges).ranges }
    if (navigator.onLine && ++transientFailures <= 2) {
      const pending = offlineResume
      setTimeout(() => {
        if (pending === offlineResume) retryOffline()
      }, 1000 * transientFailures)
    } else toast('Connection lost. Queue saved.')
    renderMiniPlayer()
    return
  }
  const name = current.title
  failedIds.add(current.id)
  advance(false)
  toast('Audio unavailable · ' + name)
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) checkpoint()
})
window.addEventListener('pagehide', checkpoint)
window.addEventListener('online', retryOffline)
window.addEventListener('resize', drawWaveform)
document.addEventListener('keydown', (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'k') {
    if ($('#login')) return
    ev.preventDefault()
    run(async () => {
      if (page === 'search') {
        const inp = $('#pageSearch')
        if (inp) {
          inp.focus()
          inp.select()
          return
        }
      }
      await go('search')
    })
  }
})
installSession(audio, previous, () => advance(), pause)

// --- Popover Context Menus ---
function openModeModal(anchor) {
  popover.open(
    `<div class="ctx-label">Flow mode</div>` +
      Object.entries(modes)
        .map(
          ([k, [name, desc, ic]]) =>
            `<button class="ctx-item ${c.mode === k ? 'on' : ''}" data-act="mode" data-id="${k}">${icon(ic)}<span class="grow"><b>${e(name)}</b><small>${e(desc)}</small></span>${c.mode === k ? `<span class="ctx-end">${icon('check')}</span>` : ''}</button>`,
        )
        .join(''),
    anchor,
  )
}

function editSource(anchor) {
  popover.open(
    `<div class="ctx-label">Flow source</div>` +
      Object.entries(sources)
        .map(
          ([k, v]) =>
            `<button class="ctx-item ${k === c.source ? 'on' : ''}" data-act="setSource" data-id="${k}">${icon(sourceIcon(k))}<span class="grow">${e(v)}</span>${k === c.source ? `<span class="ctx-end">${icon('check')}</span>` : ''}</button>`,
        )
        .join(''),
    anchor,
  )
}

function openOnlineMenu(idx, anchor) {
  const song = onlineRows[idx]
  if (!song) return
  const srcLabel = sourceShortLabels[song.source] || song.source || 'Online'
  const coverHtml = song.cover_url
    ? `<span class="cover" style="${coverStyle(song.cover_url)}"></span>`
    : `<span class="cover no-cover">${icon('music-2')}</span>`
  popover.open(
    `<div class="ctx-head">${coverHtml}<div class="grow"><b>${e(song.title)}</b><small>${e(song.artist)}</small></div><span class="source-tag">${e(srcLabel)}</span></div>
    <button class="ctx-item" data-act="playOnline" data-id="${idx}">${icon('play')}<span>Play</span></button>
    <button class="ctx-item" data-act="playNextOnline" data-id="${idx}">${icon('skip-forward')}<span>Play next</span></button>
    <button class="ctx-item" data-act="enqueueOnline" data-id="${idx}">${icon('list-end')}<span>Add to queue</span></button>
    <div class="ctx-sep"></div>
    <button class="ctx-item" data-act="addOnlineToPlaylist" data-id="${idx}">${icon('list-plus')}<span>Add to playlist</span></button>
    <button class="ctx-item" data-act="likeOnline" data-id="${idx}">${icon('heart')}<span>${song.liked ? 'Remove like' : 'Like'}</span></button>
    ${!song.inLibrary ? `<button class="ctx-item" data-act="addOnline" data-id="${idx}">${icon('plus')}<span>Add to library</span></button>` : ''}`,
    anchor,
  )
}

function openAddOnlineToMenu(idx, anchor) {
  popover.open(
    `<div class="ctx-label">Add to playlist</div>` +
      (state.lists.length
        ? state.lists
            .map(
              (l) =>
                `<button class="ctx-item" data-act="putOnlineIn" data-id="${l.id}:${idx}">${icon('list-music')}<span class="ellipsis grow">${e(l.name)}</span></button>`,
            )
            .join('')
        : '<div class="ctx-label" style="text-transform:none;letter-spacing:0">No playlists yet</div>') +
      `<div class="ctx-sep"></div><button class="ctx-item" data-act="newOnlineList" data-id="${idx}">${icon('plus')}<span>New playlist</span></button>`,
    anchor,
  )
}

function openAddToMenu(trackId, anchor) {
  popover.open(
    `<div class="ctx-label">Add to playlist</div>` +
      (state.lists.length
        ? state.lists
            .map(
              (l) =>
                `<button class="ctx-item" data-act="putIn" data-id="${l.id}:${e(trackId)}">${icon('list-music')}<span class="ellipsis grow">${e(l.name)}</span></button>`,
            )
            .join('')
        : '<div class="ctx-label" style="text-transform:none;letter-spacing:0">No playlists yet</div>') +
      `<div class="ctx-sep"></div><button class="ctx-item" data-act="newlist" data-id="${e(trackId)}">${icon('plus')}<span>New playlist</span></button>`,
    anchor,
  )
}

function menu(t, anchor) {
  if (!t) return
  const item = (act, ic, label = actions[act], cls = '') =>
    `<button class="ctx-item ${cls}" data-act="${act}" data-id="${t.id}">${icon(ic)}<span>${e(label)}</span></button>`

  const canRemoveFromList = page === 'playlist' && Boolean(pid)
  popover.open(
    `<div class="ctx-head">${coverEl(t)}<div class="grow"><b>${e(t.title)}</b><small>${e(t.artist)}</small></div>${availIcon(t, false)}</div>
    ${t.playable ? item('pick', 'play', 'Play') + item('playNext', 'skip-forward', 'Play next') + item('enqueue', 'list-end', 'Add to queue') : item('prepare', 'download', 'Download track') + item('attach', 'upload', 'Attach audio file')}
    ${item('replaceVersion', 'refresh-cw', 'Заменить аудио-версию')}
    ${!t.playable ? item('sourceOne', 'search', 'Find audio automatically') : ''}
    <div class="ctx-sep"></div>
    ${item('addTo', 'list-plus', 'Add to playlist')}
    ${canRemoveFromList ? item('removeFrom', 'list-minus', 'Remove from playlist') : ''}
    ${item('fromtrack', 'radio', 'Flow from track')}
    <button class="ctx-item" data-act="fromartist" data-id="${e(t.artist)}">${icon('mic')}<span>Flow by artist</span></button>
    ${item('why', 'info', 'Why this track?')}
    ${item('similar', 'compass', 'Find similar · ListenBrainz')}
    ${state.permissions.youtube && t.meta?.youtube ? item('video', 'play', 'Watch on YouTube') : ''}
    <div class="ctx-sep"></div>
    ${item(t.liked ? 'unlike' : 'like', 'heart')}
    ${item(t.disliked ? 'restore' : 'dislike', 'heart-off')}
    ${item('more', 'plus')}
    ${item('less', 'minus')}
    ${item('later', 'moon')}
    ${item('known', 'check')}
    ${item(t.reported ? 'unreport' : 'report', 'bot')}
    <div class="ctx-sep"></div>
    ${item('rules', 'shield', 'Artist rule')}
    ${item('edit', 'pencil', 'Edit attributes')}`,
    anchor,
  )
}

function openReplaceVersionModal(t) {
  if (!t) return
  const enabledSources = state.sources.filter((name) => state.permissions[name])
  if (!enabledSources.length) {
    modal(
      'Заменить аудио-версию',
      '<p>Включите хотя бы один музыкальный источник в настройках, чтобы выбрать другую версию трека.</p>' +
        btn('go', 'settings-2', 'Открыть настройки', 'primary', 'settings'),
    )
    return
  }
  const initialQuery = `${t.artist} ${t.title}`.trim()
  modal(
    'Заменить аудио-версию',
    `<div class="replace-target">
      <b>${e(t.artist)} — ${e(t.title)}</b>
      <small>Название, артист, лайки, плейлисты и история прослушиваний останутся без изменений.</small>
    </div>
    <form id="replaceForm" class="stack">
      <label class="field">Источник<select class="compact-select" name="source"><option value="all">Все включённые источники</option>${enabledSources
        .map((key) => `<option value="${key}">${e(sourceShortLabels[key] || key)}</option>`)
        .join('')}</select></label>
      <label class="field">Поисковый запрос<input required name="query" type="search" maxlength="600" value="${e(initialQuery)}" placeholder="Артист, трек или ремикс"></label>
      <button class="primary" type="submit">Найти версии</button>
    </form>
    <div id="replaceResults" class="stack"></div>`,
  )
  const form = sheet.querySelector('#replaceForm')
  const results = sheet.querySelector('#replaceResults')

  async function doSearch() {
    const submit = form.querySelector('button[type="submit"]')
    if (submit) submit.disabled = true
    results.innerHTML = `<div class="scroll-sentinel">${icon('loader', 'spin')}<span>Ищем версии…</span></div>`
    try {
      const payload = Object.fromEntries(new FormData(form))
      const { rows } = await api('sources/search', payload)
      results.innerHTML =
        rows
          .map(
            (song, idx) => `<div class="spread replace-row">
              <div class="grow">
                <b>${e(song.title)}</b><br>
                <small>${e(song.artist)}${song.album ? ' · ' + e(song.album) : ''}${song.duration ? ' · ' + fmtTime(song.duration) : ''} · ${e(sourceShortLabels[song.source] || song.source || '')}</small>
              </div>
              <button class="tinted" data-replace-idx="${idx}">Выбрать</button>
            </div>`,
          )
          .join('') || '<p>Ничего не найдено. Попробуйте изменить запрос или источник.</p>'
      results.onclick = (ev) => {
        const pickBtn = ev.target.closest('[data-replace-idx]')
        if (!pickBtn || pickBtn.disabled) return
        const chosen = rows[Number(pickBtn.dataset.replaceIdx)]
        if (!chosen) return
        pickBtn.disabled = true
        run(async () => {
          try {
            const res = await api('sources/replace', { id: t.id, token: chosen.token })
            if (current?.id === t.id) {
              playGen++
              loadingCurrent = false
              preparingIds.delete(t.id)
              audio.pause()
              audio.removeAttribute('src')
              audio.load()
            }
            if (res.track) {
              remember([res.track])
              update(res.track)
            }
            sourceTools.watch()
            sheet.close()
            toast('Новая аудио-версия поставлена в очередь')
          } catch (err) {
            pickBtn.disabled = false
            throw err
          }
        })
      }
    } catch (err) {
      results.innerHTML = `<p>${e(err.message)}</p>`
    } finally {
      if (submit) submit.disabled = false
    }
  }

  form.onsubmit = (ev) => {
    ev.preventDefault()
    run(doSearch)
  }
  run(doSearch)
}

function renderVibePickerModal() {
  const list = vibesList.length ? vibesList : state.vibes || []
  sheet.classList.add('picker-modal')
  modal(
    'Мои вайбы',
    `<div class="spread" style="margin-bottom:4px">
      <span class="muted">Автоматические кластеры вашего вкуса</span>
      <button class="btn ghost" data-act="rebuildVibes">${icon('refresh-cw')}<span>Пересобрать</span></button>
    </div>
    <div id="vibeModalList">${renderVibesCardsHtml(list)}</div>`,
  )
  bindVibeRenameForm($('#vibeModalList'))
}

function renderPresetPickerModal() {
  sheet.classList.add('picker-modal')
  modal(
    'Настроения',
    `<div class="stack" style="gap:14px">
      <span class="muted">Выберите настроение для мгновенного запуска Потока</span>
      <div id="presetModalBody" class="stack" style="gap:12px">${renderClapPresetsHtml()}</div>
    </div>`,
  )
  bindVibePromptForm($('#presetModalBody'))
}

async function setSource(src, seed = '') {
  if (src === 'preset' && !seed) {
    renderPresetPickerModal()
    return
  }
  if (src === 'vibe' && !seed) {
    renderVibePickerModal()
    if (!vibesList.length) {
      await ensureVibes(false)
      if (sheet.open && $('#vibeModalList')) renderVibePickerModal()
    }
    return
  }
  if (src === 'list' && !seed) {
    sheet.classList.add('picker-modal')
    modal(
      'Choose playlist',
      `<label class="seed-search">${icon('search')}<input id="choose" type="search" placeholder="Filter playlists…"></label>
      <div class="seed-grid" id="choices"></div>`,
    )
    const draw = () => {
      const box = $('#choices')
      if (!box) return
      const q = ($('#choose')?.value || '').trim().toLowerCase()
      const favMatch = !q || 'favorites'.includes(q)
      const listMatches = state.lists.filter((l) => !q || l.name.toLowerCase().includes(q))
      const favCard = favMatch
        ? `<button class="seed-card ${c.source === 'liked' ? 'on' : ''}" data-act="setSource" data-id="liked">
            <span class="cover no-cover">${icon('heart')}</span>
            <span class="seed-card-meta"><b>Favorites</b><small>${plural(state.stats.likes, 'track')}</small></span>
            ${c.source === 'liked' ? `<span class="seed-check">${icon('check')}</span>` : ''}
          </button>`
        : ''
      const plCards = listMatches
        .map(
          (l) => `<button class="seed-card ${c.source === 'list' && c.seed == l.id ? 'on' : ''}" data-act="fromlist" data-id="${l.id}">
            <span class="cover no-cover">${icon('list-music')}</span>
            <span class="seed-card-meta"><b>${e(l.name)}</b><small>${plural(l.n, 'track')}</small></span>
            ${c.source === 'list' && c.seed == l.id ? `<span class="seed-check">${icon('check')}</span>` : ''}
          </button>`,
        )
        .join('')
      box.innerHTML =
        favCard + plCards ||
        `<div class="empty-clean" style="grid-column:1/-1;padding:16px 4px"><p>No matching playlists.</p>${btn('newlist', 'plus', 'Create playlist', 'btn')}</div>`
    }
    $('#choose').oninput = draw
    draw()
    return
  }

  if (['album', 'artist', 'track'].includes(src) && !seed) {
    const titles = { album: 'Choose album', artist: 'Choose artist', track: 'Choose track' }
    const placeholders = { album: 'Search albums or artists…', artist: 'Search artists…', track: 'Search tracks…' }
    sheet.classList.add('picker-modal')
    modal(
      titles[src],
      `<label class="seed-search">${icon('search')}<input id="choose" type="search" placeholder="${placeholders[src]}"></label>
      <div class="${src === 'album' ? 'seed-grid' : 'seed-list'}" id="choices"></div>`,
    )
    async function search() {
      const box = $('#choices')
      if (!box) return
      const q = $('#choose')?.value || ''
      if (src === 'album') {
        const { rows: r } = await api('albums?' + new URLSearchParams({ q, limit: 60 }))
        if (!$('#choices')) return
        box.innerHTML = r.length
          ? r
              .map((a) => {
                const val = a.artist + '\n' + a.name
                const active = c.source === 'album' && c.seed === val
                return `<button class="seed-card ${active ? 'on' : ''}" data-act="fromalbum" data-id="${e(val)}">
                  <span class="cover ${a.cover ? '' : 'no-cover'}" style="${coverStyle(a.cover)}">${a.cover ? '' : icon('disc-3')}</span>
                  <span class="seed-card-meta"><b>${e(a.name)}</b><small>${e(a.artist)}${a.year ? ' · ' + a.year : ''} · ${a.count}</small></span>
                  ${active ? `<span class="seed-check">${icon('check')}</span>` : ''}
                </button>`
              })
              .join('')
          : '<div class="empty-clean" style="grid-column:1/-1;padding:16px 4px"><p>No albums found.</p></div>'
        return
      }
      if (src === 'artist') {
        const { rows: r } = await api('artists?' + new URLSearchParams({ q, limit: 60 }))
        if (!$('#choices')) return
        box.innerHTML = r.length
          ? r
              .map((a) => {
                const active = c.source === 'artist' && c.seed === a.name
                return `<button class="seed-row ${active ? 'on' : ''}" data-act="fromartist" data-id="${e(a.name)}">
                  <span class="cover is-round ${a.cover ? '' : 'no-cover'}" style="${coverStyle(a.cover)}">${a.cover ? '' : icon('mic')}</span>
                  <span class="seed-row-meta"><b>${e(a.name)}</b><small>${plural(a.count, 'track')}</small></span>
                  ${active ? `<span class="seed-check">${icon('check')}</span>` : ''}
                </button>`
              })
              .join('')
          : '<div class="empty-clean" style="padding:16px 4px"><p>No artists found.</p></div>'
        return
      }
      const { rows: r } = await api('tracks?' + new URLSearchParams({ q, limit: 40 }))
      remember(r)
      if (!$('#choices')) return
      box.innerHTML = r.length
        ? r
            .map((t) => {
              const active = c.source === 'track' && String(c.seed) === String(t.id)
              return `<button class="seed-row ${active ? 'on' : ''}" data-act="fromtrack" data-id="${t.id}">
                <span class="cover ${t.cover ? '' : 'no-cover'}" style="${coverStyle(t.cover)}">${t.cover ? '' : icon('music-2')}</span>
                <span class="seed-row-meta"><b>${e(t.title)}</b><small>${e(t.artist)}${t.meta?.album ? ' · ' + e(t.meta.album) : ''}</small></span>
                ${t.meta?.duration ? `<span class="mono faint" style="font-size:11.5px">${fmtTime(t.meta.duration)}</span>` : ''}
                ${active ? `<span class="seed-check">${icon('check')}</span>` : ''}
              </button>`
            })
            .join('')
        : '<div class="empty-clean" style="padding:16px 4px"><p>No tracks found.</p></div>'
    }
    $('#choose').oninput = () => {
      clearTimeout(saveDelay)
      saveDelay = setTimeout(() => run(search), 200)
    }
    await search()
    return
  }

  if (src !== 'preset') {
    customPresetVector = null
    customPresetLabel = ''
  }
  c.source = src
  c.seed = String(seed)
  await save()
  if (waveMode) await refill(true)
  sheet.classList.remove('picker-modal')
  sheet.close()
  await go(page === 'flow' ? 'flow' : 'listen')
}

async function save() {
  state = await api('settings', { cfg: c })
  c = state.cfg
}

function importDialog(t) {
  modal(
    t ? 'Attach audio' : 'Add music',
    `<div class="stack"><h3>${t ? e(titleOf(t)) : 'Audio files'}</h3><p>MP3, FLAC, M4A, WAV, OGG, Opus · up to 150 MB per file.</p>
    <input id="files" type="file" accept="audio/*,.flac,.opus,.m4a" ${t ? '' : 'multiple'}>
    <div>${btn('upload', 'upload', 'Upload', 'primary', t?.id || '')}</div><progress id="uploadBar" hidden></progress></div>
    ${
      t
        ? ''
        : `<details ${state.stats.total ? '' : 'open'}><summary>Track list</summary><div class="stack">
      <p>TXT, CSV, JSON, M3U with EXTINF. ${state.permissions.automatic ? 'Auto-search is on.' : 'Auto-search is off.'}</p>
      <input type="file" id="textfile" accept=".txt,.csv,.json,.m3u,.m3u8">
      <textarea id="titles" placeholder="Bonobo — Kerala"></textarea>
      <input id="plname" placeholder="Playlist name (optional)">
      <div>${btn('text', 'list-plus', 'Import', 'btn')}</div></div></details>
      <details><summary>Features file (JSONL)</summary><div class="stack">
      <input type="file" id="features" accept=".jsonl">
      <div>${btn('features', 'upload', 'Import features', 'btn')}</div></div></details>
      <div class="wrap">${btn('demo', 'sparkles', 'Muse sample', 'btn')}${state.cloud ? btn('scan', 'cloud', 'Scan folder', 'btn') : ''}${btn('sourceSearch', 'search', 'Search by title', 'btn')}${btn('external', 'globe', 'External sources', 'btn')}</div>`
    }`,
  )
  if (!t && $('#textfile')) {
    $('#textfile').onchange = async (evt) => {
      const f = evt.target.files[0]
      if (f) {
        $('#titles').value = await f.text()
        $('#plname').value = f.name.replace(/\.[^.]+$/, '')
      }
    }
  }
}

async function external() {
  const seeds = state.permissions.listenbrainz ? (await api('seeds', { cfg: c })).seeds : []
  modal(
    'External sources',
    `<h3>ListenBrainz</h3><p>Find similar recordings based on selected tracks.</p>
    ${seeds.length ? seeds.map((s) => `<label class="flex"><input type="checkbox" name="discover" value="${s.id}" checked><span class="ellipsis">${e(titleOf(s))}</span></label>`).join('') + '<div>' + btn('batch', 'compass', 'Find similar', 'primary') + '</div><p id="batchProgress"></p>' : btn('go', 'library', 'Open Library', 'btn', 'library')}
    <h3>Jamendo</h3><p>Streams from independent artists. ${state.jamendo ? '' : 'Requires JAMENDO_CLIENT_ID.'}</p>
    ${state.jamendo && state.permissions.jamendo ? '<input id="jam" placeholder="e.g., synth rock"><div>' + btn('jam', 'search', 'Search & add', 'btn') + '</div>' : ''}
    <div>${btn('go', 'settings', 'Source permissions', 'btn ghost', 'settings')}</div>`,
  )
}

function rangeRow(k, isModel = false) {
  const val = isModel ? (draft.auto ? state.learned : draft.weights)[k] : draft[k]
  const optional = ['popularity', 'energy', 'valence'].includes(k)
  return `<label class="field"><div class="spread"><span>${isModel ? models[k] : scales[k]}</span><div class="flex">
    ${optional ? `<button type="button" class="btn ghost" data-act="autoValue" data-id="${k}">Auto</button>` : ''}
    <b class="mono hot" id="v-${k}">${val === null ? '—' : Number(val).toFixed(2)}</b></div></div>
    <input type="range" min="0" max="1" step="0.01" data-key="${k}" value="${val ?? 0.5}"></label>`
}

function tune() {
  const presetNames = Object.keys(state.presets)
  const numRow = (k, label) =>
    `<label class="flat-row"><span>${label}</span><input type="number" min="0" max="9999" step="1" data-key="${k}" value="${draft[k]}"></label>`
  const txtRow = (k, label) =>
    `<label class="field">${label}<input data-key="${k}" value="${e(draft[k])}" placeholder="Comma-separated"></label>`

  modal(
    'Flow settings',
    `<div class="spread"><b>${modes[draft.mode][0]}</b><button class="btn ghost" data-act="reset">Reset</button></div>
    ${presetNames.length ? '<div class="wrap">' + presetNames.map((p) => btn('preset', 'bookmark', e(p), 'btn', p)).join('') + '</div>' : ''}
    ${['novelty', 'similarity', 'explore', 'recent'].map((k) => rangeRow(k)).join('')}
    ${numRow('spacing', 'Artist spacing (tracks)')}
    <label class="flat-row"><span>Перестраивать очередь с трека № <small style="display:block">0 — перестроить сразу со следующего</small></span><input type="number" min="0" max="5" step="1" data-key="rebalanceOffset" value="${draft.rebalanceOffset ?? 0}"></label>
    <details><summary>Sound & mood</summary><div class="stack">${rangeRow('energy')}${rangeRow('valence')}${rangeRow('popularity')}${toggle('strict', 'Known values only')}<label class="field">Vocals<select data-key="vocals">${VOCAL_OPTIONS.map(([val, label]) => `<option value="${val}" ${draft.vocals === val ? 'selected' : ''}>${label}</option>`).join('')}</select></label></div></details>
    <details><summary>Years, genres & languages</summary><div class="stack">${numRow('start', 'Year from')}${numRow('end', 'Year to')}${txtRow('genres', 'Genres')}${txtRow('noGenres', 'Exclude genres')}${txtRow('languages', 'Languages')}${txtRow('noLanguages', 'Exclude languages')}</div></details>
    <details><summary>Familiarity & repeats</summary><div class="stack">${rangeRow('familiar')}${toggle('knownLists', 'Treat playlists as familiar')}${toggle('dedup', 'Group duplicates & remasters')}${toggle('splitVersions', 'Separate remixes & versions')}${numRow('cooldown', 'Skip cooldown (days)')}${numRow('forgotten', 'Forgotten after (days)')}</div></details>
    <details><summary>AI filter</summary><div class="stack">${rangeRow('ai')}<p>Hide tracks scoring at or above this threshold.</p></div></details>
    <details><summary>Models & learning</summary><div class="stack">${toggle('auto', 'Automatic weights')}${toggle('feedback', 'Learn from feedback')}${Object.keys(models).map((k) => rangeRow(k, true)).join('')}</div></details>
    <details><summary>Feedback strength</summary><div class="stack">${['likeBoost', 'skipPenalty', 'dislikePenalty', 'repeatBoost', 'sessionBoost'].map((k) => rangeRow(k)).join('')}</div></details>
    <details><summary>Presets</summary><div class="stack"><input id="presetName" placeholder="Preset name"><div>${btn('savePreset', 'bookmark', 'Save preset', 'btn')}</div>${presetNames.map((k) => `<div class="flat-row"><span>${e(k)}</span>${ib('dropPreset', 'trash-2', 'Delete', k)}</div>`).join('')}</div></details>`,
    `<button class="btn ghost" data-act="close">Cancel</button><button class="primary" data-act="apply">Apply</button>`,
  )

  $$('dialog [data-key]').forEach((x) => {
    x.oninput = () => {
      const k = x.dataset.key
      let v = x.type === 'checkbox' ? x.checked : ['range', 'number'].includes(x.type) ? Number(x.value) : x.value
      if (k === 'rebalanceOffset') v = Math.max(0, Math.min(5, Math.round(Number(v) || 0)))
      if (k in models) {
        if (draft.auto) draft.weights = { ...state.learned }
        draft.weights[k] = v
        draft.auto = false
        $('[data-key=auto]').checked = false
      } else if (k === 'auto') {
        draft.auto = v
        const active = v ? state.learned : draft.weights
        for (const key of Object.keys(models)) {
          sheet.querySelector('[data-key="' + key + '"]').value = active[key]
          $('#v-' + key).textContent = active[key].toFixed(2)
        }
      } else draft[k] = v
      if (x.type === 'range') $('#v-' + k).textContent = v.toFixed(2)
    }
  })
}

function why(t) {
  const w = t.why
  const whyLabels = { ...models, graph: 'Граф связей', cluster: 'Вайб-кластер' }
  const hasFull = w && typeof w.score === 'number' && typeof w.affinity === 'number' && w.weights
  modal(
    'Why this track?',
    `<h3>${e(titleOf(t))}</h3>${
      hasFull
        ? `<p>${w.fresh ? 'Unfamiliar' : 'Familiar'} · score <b class="mono">${w.score.toFixed(3)}</b> (before exploration: ${w.affinity.toFixed(3)}).</p>
           <div class="flat-list">${Object.entries(w.features).map(([k, v]) => `<div class="flat-row"><span>${whyLabels[k] || e(k)}</span><b class="mono">${Number(v).toFixed(2)} × ${Number(w.weights[k] ?? 0).toFixed(2)}</b></div>`).join('') || '<p>Cold start.</p>'}</div>`
        : w?.features && Object.keys(w.features).length
          ? `<p>Восстановленные сигналы сессии (онлайн-обучение активно).</p>
             <div class="flat-list">${Object.entries(w.features).map(([k, v]) => `<div class="flat-row"><span>${whyLabels[k] || e(k)}</span><b class="mono">${Number(v).toFixed(2)}</b></div>`).join('')}</div>`
          : '<p>Selected manually.</p>'
    }<p>Origin · ${e(t.origin)}<br>AI score · ${t.reported ? '1.00 (your flag)' : t.meta?.ai != null ? t.meta.ai : 'not rated'}</p>`,
  )
}

function edit(t) {
  const fields = {
    genre: 'Genre',
    language: 'Language',
    year: 'Year',
    energy: 'Energy',
    valence: 'Mood',
    popularity: 'Popularity',
    ai: 'AI suspicion',
    aiReason: 'Reason',
    youtube: 'YouTube ID',
  }
  modal(
    'Track attributes',
    `<p>${e(titleOf(t))}</p><form id="attrs" class="stack">
    ${Object.entries(fields).map(([k, v]) => `<label class="field">${v}<input name="${k}" ${['energy', 'valence', 'ai', 'popularity'].includes(k) ? 'type="number" min="0" max="1" step="0.01"' : ''} value="${e(t.meta?.[k])}"></label>`).join('')}
    <label class="field">Vocals<select name="vocals">${VOCAL_OPTIONS.map(([val, label]) => `<option value="${val}" ${t.meta?.vocals === val ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
    <button class="primary">Save</button></form>`,
  )
  $('#attrs').onsubmit = (evt) => {
    evt.preventDefault()
    run(async () => {
      const u = await api('attributes', { id: t.id, meta: Object.fromEntries(new FormData(evt.target)) })
      update(u)
      sheet.close()
      toast('Attributes updated')
    })
  }
}

async function added(n) {
  sheet.close()
  await refresh()
  libTab = 'tracks'
  kind = ''
  pid = ''
  query = ''
  await go('library')
  toast(`Processed ${plural(n, 'track')}`)
}

async function upload(id) {
  const files = [...$('#files').files]
  const bar = $('#uploadBar')
  if (!files.length) return toast('Select an audio file')
  bar.hidden = false
  bar.max = files.length
  bar.value = 0
  let failed = 0
  let reason = ''
  for (const f of files) {
    const data = new FormData()
    data.append('file', f)
    if (id) data.append('id', id)
    try {
      const t = await api('upload', data)
      remember([t])
    } catch (err) {
      failed++
      reason = err.message
    }
    bar.value++
  }
  await added(files.length - failed)
  if (failed) toast(`Failed to upload: ${failed}. ${reason}`)
}

async function react(t, act) {
  const skip = ['less', 'later', 'dislike', 'report'].includes(act)
  const steer = ['like', 'more', 'less', 'later', 'dislike'].includes(act)
  if (steer) {
    const weight =
      act === 'like'
        ? (c.likeBoost ?? 0.85)
        : act === 'dislike'
          ? -(c.dislikePenalty ?? 0.85)
          : skip
            ? -1
            : 1
    context.push([t.id, weight])
    context = context.slice(-10)
  }
  await feedback(t, act)
  if (skip) {
    queue = queue.filter((x) => x.id !== t.id)
    cycle.push(t.id)
  }
  if (skip && t.id === current?.id) advance(false)
  if (waveMode) {
    if (steer) await rebalanceQueue()
    else await refill()
  }
  toast(actions[act])
  if (page === 'listen') syncListenQueueAndVibe()
}

async function refresh() {
  state = await api('state')
  if (Array.isArray(state.vibes) && state.vibes.length) vibesList = state.vibes
  if (state.pending) sourceTools.watch()
  renderSidebar()
}

async function start() {
  await refresh()
  c = state.cfg
  if (c.source === 'track') {
    const t = await api('track/' + Number(c.seed)).catch(() => null)
    if (t) remember([t])
  }
  if (state.resume) {
    const saved = await api('resume')
    if (saved.rows.length) {
      remember(saved.rows)
      const resumeSrc = saved.wave
        ? { type: 'flow', name: modes[c.mode][0], id: null }
        : { type: 'library', name: 'Library', id: null }
      queue = saved.rows.map((t) => tagSource(t, resumeSrc))
      waveMode = saved.wave
      playContext = resumeSrc
      play(queue.shift(), true, saved.position, saved.ranges)
    }
  }
  await go('listen')
}

async function playOnlineHit(idx) {
  const song = onlineRows[idx]
  if (!song) return
  const myGen = ++playGen
  toast('Starting stream…')
  try {
    const res = await api('sources/play', { token: song.token })
    if (myGen !== playGen) return
    if (res.track) {
      remember([res.track])
      song.inLibrary = res.track.id
      const addBtn = $(`[data-act="addOnline"][data-id="${idx}"]`)
      if (addBtn) {
        addBtn.disabled = true
        addBtn.textContent = 'Saved'
      }
    }
    if (res.streaming) pollStreamingTrack(res.id)
    if (!res.ready && !res.track?.playable) {
      toast('Stream unavailable')
      return
    }
    stopWave()
    const searchCtx = { type: 'search', name: 'Search', id: null }
    playContext = searchCtx
    const rawTrack = res.track || lookup.get(res.id)
    const trackObj = tagSource(rawTrack, searchCtx)
    if (current && current.id !== trackObj.id) past.push(current)
    current = trackObj
    finished = false
    playLogged = false
    seekCount = 0
    trackTimer = 0
    restoredRanges = []
    startAudio(trackObj, null, myGen)
    renderMiniPlayer()
  } catch (err) {
    if (myGen === playGen) toast(err.message)
  }
}

async function ensureOnlineInLibrary(idx) {
  const song = onlineRows[idx]
  if (!song) return null
  if (!song.inLibrary) {
    const res = await api('sources/add', { token: song.token })
    song.inLibrary = res.id
    const addBtn = $(`.online-row [data-act="addOnline"][data-id="${idx}"]`)
    if (addBtn) {
      addBtn.disabled = true
      addBtn.textContent = res.queued ? 'Queued' : 'Saved'
    }
    if (res.queued) sourceTools.watch()
  }
  return song.inLibrary
}

async function addOnlineHit(idx, button) {
  const song = onlineRows[idx]
  if (!song || song.inLibrary) return
  const rowBtn = $(`.online-row [data-act="addOnline"][data-id="${idx}"]`) || button
  if (rowBtn) rowBtn.disabled = true
  try {
    const { id, queued } = await api('sources/add', { token: song.token })
    song.inLibrary = id
    if (rowBtn) {
      rowBtn.disabled = true
      rowBtn.textContent = queued ? 'Queued' : 'Saved'
    }
    sourceTools.watch()
  } catch (err) {
    if (rowBtn) rowBtn.disabled = false
    toast(err.message)
  }
}

async function likeOnlineHit(idx, button) {
  const song = onlineRows[idx]
  if (!song) return
  const wasLiked = Boolean(song.liked)
  const rowBtn = $(`.online-row [data-act="likeOnline"][data-id="${idx}"]`) || button
  if (rowBtn) rowBtn.disabled = true
  try {
    const res = await api('sources/like', { token: song.token, unlike: wasLiked })
    song.inLibrary = res.id
    song.liked = !wasLiked
    if (res.track) {
      remember([res.track])
      update(res.track)
    }
    if (rowBtn) {
      rowBtn.classList.toggle('liked', song.liked)
      rowBtn.title = song.liked ? 'Remove like' : 'Like'
      rowBtn.setAttribute('aria-label', rowBtn.title)
    }
    const addBtn = $(`.online-row [data-act="addOnline"][data-id="${idx}"]`)
    if (addBtn && !wasLiked) {
      addBtn.disabled = true
      addBtn.textContent = res.queued ? 'Queued' : 'Saved'
    }
    if (res.queued) sourceTools.watch()
    await refresh()
    toast(
      wasLiked
        ? 'Removed from favorites'
        : res.queued
          ? 'Liked & queued for download'
          : 'Added to favorites',
    )
  } catch (err) {
    toast(err.message)
  } finally {
    if (rowBtn) rowBtn.disabled = false
  }
}

function currentDetailPlayContext() {
  if (page === 'album' && activeAlbum) return { type: 'album', name: activeAlbum.name, id: activeAlbum.name }
  if (page === 'artist' && activeArtist) return { type: 'artist', name: activeArtist.name, id: activeArtist.name }
  if (page === 'playlist') {
    return { type: 'playlist', name: state.lists.find((l) => l.id == pid)?.name || 'Playlist', id: pid }
  }
  if (page === 'search') return { type: 'search', name: 'Search', id: null }
  if (page === 'history') return { type: 'history', name: 'History', id: null }
  return { type: 'library', name: 'Library', id: null }
}

async function doAction(a, id, anchorEl = null) {
  const t = current?.id === +id ? current : lookup.get(+id)
  if (Object.hasOwn(actions, a)) {
    popover.close()
    sheet.close()
    return react(t, a)
  }
  switch (a) {
    case 'close':
      popover.close()
      return sheet.close()
    case 'go':
      if (id === 'library') {
        libTab = 'playlists'
        libLikedOnly = true
        kind = 'liked'
        pid = ''
        query = ''
      }
      await refresh()
      return go(id)
    case 'libTab':
      libTab = id
      return renderLibrary()
    case 'toggleLikedOnly':
      libLikedOnly = !libLikedOnly
      return renderLibrary()
    case 'sidePlTab':
      sidePlTab = id
      return renderSidebar()
    case 'likes':
      libTab = 'tracks'
      kind = 'liked'
      pid = ''
      query = ''
      return go('library')
    case 'filter':
      kind = kind === id && id !== '' ? '' : id
      return renderLibrary()
    case 'list':
      pid = id
      activeAlbum = null
      activeArtist = null
      recentLists = [Number(id), ...recentLists.filter((x) => x !== Number(id))].slice(0, 10)
      saveLS('f_recent_lists', recentLists)
      recentListTimes[id] = Math.floor(Date.now() / 1000)
      saveLS('f_recent_list_times', recentListTimes)
      return go('playlist')
    case 'openAlbum': {
      const alb = albumCards[Number(id)]
      if (!alb) return
      activeAlbum = alb
      activeArtist = null
      pid = ''
      return go('album')
    }
    case 'openArtist': {
      const art = artistCards[Number(id)]
      if (!art) return
      activeArtist = art
      activeAlbum = null
      pid = ''
      return go('artist')
    }
    case 'togglePin': {
      const numId = Number(id)
      if (pinnedLists.has(numId)) pinnedLists.delete(numId)
      else pinnedLists.add(numId)
      saveLS('f_pinned_lists', [...pinnedLists])
      renderSidebar()
      return renderPlaylistPage()
    }
    case 'playCollection': {
      const first = entries.find((x) => x.playable || state.canDownload)
      if (!first) return toast('No playable tracks')
      const newCtx = currentDetailPlayContext()
      const newKey = sourceKey(newCtx)
      const rest = entries
        .filter((x) => x.id !== first.id && (x.playable || state.canDownload))
        .map((x) => tagSource(x, newCtx))
      const taken = new Set([first.id, ...rest.map((x) => x.id)])
      const otherQueue = queue.filter((x) => sourceKey(x.queueSource) !== newKey && !taken.has(x.id))
      stopWave()
      queue = [...rest, ...otherQueue]
      playContext = newCtx
      play(tagSource(first, newCtx), false)
      return
    }
    case 'downloadPlaylist': {
      const { queued } = await api('sources/jobs', { list: Number(id) })
      if (queued) sourceTools.watch()
      return toast(
        queued
          ? `Queued ${plural(queued, 'track')} for download`
          : 'All tracks in this playlist are already downloaded',
      )
    }
    case 'newlist':
      popover.close()
      return modal('New playlist', '<input id="newName" placeholder="Playlist name">' + btn('makeList', 'plus', 'Create', 'primary', id))
    case 'makeList': {
      const r = await api('list', { name: $('#newName').value, id: +id })
      await refresh()
      return doAction('list', String(r.pid))
    }
    case 'deleteList':
      if (!confirm('Delete this playlist? Tracks will stay in your library.')) return
      await api('list', { pid: +id, delete: true })
      pinnedLists.delete(+id)
      saveLS('f_pinned_lists', [...pinnedLists])
      return doAction('go', 'library')
    case 'addTo':
      return openAddToMenu(id, anchorEl)
    case 'putIn': {
      const [l, i] = id.split(':')
      await api('list', { pid: +l, id: +i })
      popover.close()
      sheet.close()
      await refresh()
      return toast('Added to playlist')
    }
    case 'removeFrom':
      await api('list', { pid: +pid, id: +id, remove: true })
      popover.close()
      sheet.close()
      await refresh()
      return renderPlaylistPage()
    case 'prepare':
      popover.close()
      return prepareTrack(t, false)
    case 'pickPast': {
      const idx = Number(id)
      const target = past[idx]
      if (!target) return
      const after = past.slice(idx + 1)
      past = past.slice(0, idx)
      if (current) queue.unshift(...after, current)
      return play(target, true)
    }
    case 'pick': {
      if (!t) return
      if (!t.playable && !state.canDownload && t.meta?.youtube && state.permissions.youtube) return doAction('video', id)
      if (!t.playable && !state.canDownload) return menu(t, anchorEl)
      popover.close()
      sheet.close()
      if (current?.id === t.id) return pause()
      if (page === 'listen' && queue.some((x) => x.id === t.id)) {
        const picked = queue.find((x) => x.id === t.id)
        queue = queue.filter((x) => x.id !== t.id)
        if (picked?.queueSource) playContext = picked.queueSource
        return play(picked || t)
      }
      stopWave()
      const srcList = page === 'search' ? searchRows : entries
      const newCtx = currentDetailPlayContext()
      const newKey = sourceKey(newCtx)
      const clickedIdx = srcList.findIndex((x) => x.id === t.id)
      const ordered = clickedIdx >= 0 ? [...srcList.slice(clickedIdx + 1), ...srcList.slice(0, clickedIdx)] : srcList
      const rest = ordered
        .filter((x) => (x.playable || state.canDownload) && x.id !== t.id)
        .map((x) => tagSource(x, newCtx))
      const taken = new Set([t.id, ...rest.map((x) => x.id)])
      const otherQueue = queue.filter((x) => sourceKey(x.queueSource) !== newKey && !taken.has(x.id))
      queue = [...rest, ...otherQueue]
      playContext = newCtx
      return play(tagSource(t, newCtx))
    }
    case 'playOnline':
      popover.close()
      return playOnlineHit(Number(id))
    case 'addOnline':
      popover.close()
      return addOnlineHit(Number(id), anchorEl)
    case 'likeOnline':
      popover.close()
      return likeOnlineHit(Number(id), anchorEl)
    case 'menuOnline':
      return openOnlineMenu(Number(id), anchorEl)
    case 'addOnlineToPlaylist':
      return openAddOnlineToMenu(Number(id), anchorEl)
    case 'putOnlineIn': {
      const [pidStr, idxStr] = id.split(':')
      popover.close()
      sheet.close()
      const tid = await ensureOnlineInLibrary(Number(idxStr))
      if (!tid) return
      await api('list', { pid: Number(pidStr), id: tid })
      await refresh()
      return toast('Added to playlist')
    }
    case 'newOnlineList':
      popover.close()
      return modal('New playlist', '<input id="newName" placeholder="Playlist name">' + btn('makeOnlineList', 'plus', 'Create', 'primary', id))
    case 'makeOnlineList': {
      const tid = await ensureOnlineInLibrary(Number(id))
      await api('list', { name: $('#newName').value, id: tid || 0 })
      await refresh()
      sheet.close()
      return toast('Added to playlist')
    }
    case 'playNextOnline':
    case 'enqueueOnline': {
      popover.close()
      sheet.close()
      const tid = await ensureOnlineInLibrary(Number(id))
      if (!tid) return
      const tr = lookup.get(tid) || (await api('track/' + tid))
      remember([tr])
      const item = tagSource({ ...tr, queuedByUser: true }, { type: 'manual', name: 'Added to queue', id: null })
      if (a === 'playNextOnline') queue.unshift(item)
      else queue.push(item)
      if (page === 'listen') renderListen()
      return toast(a === 'playNextOnline' ? 'Playing next' : 'Added to queue')
    }
    case 'playNext': {
      const src = page === 'listen' ? { type: 'manual', name: 'Added to queue', id: null } : currentDetailPlayContext()
      queue.unshift(tagSource({ ...t, queuedByUser: true }, src))
      popover.close()
      sheet.close()
      if (page === 'listen') renderListen()
      return toast('Playing next')
    }
    case 'enqueue': {
      const src = page === 'listen' ? { type: 'manual', name: 'Added to queue', id: null } : currentDetailPlayContext()
      queue.push(tagSource({ ...t, queuedByUser: true }, src))
      popover.close()
      sheet.close()
      if (page === 'listen') renderListen()
      return toast('Added to queue')
    }
    case 'shuffleQueue': {
      if (queue.length < 2) return toast('Nothing to shuffle')
      const before = queue.map((x) => x.id).join(',')
      for (let i = queue.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1))
        ;[queue[i], queue[j]] = [queue[j], queue[i]]
      }
      if (queue.map((x) => x.id).join(',') === before) {
        ;[queue[0], queue[1]] = [queue[1], queue[0]]
      }
      justShuffled = true
      clearTimeout(shuffleTimer)
      shuffleTimer = setTimeout(() => {
        justShuffled = false
      }, 900)
      if (page === 'listen') renderListen()
      prefetchQueue()
      return toast(`Shuffled ${plural(queue.length, 'track')}`)
    }
    case 'scrollCurrent':
      positionQueueAtCurrent(true)
      window.scrollTo({ top: 0, behavior: 'smooth' })
      return
    case 'clear':
      queue = []
      stopWave()
      return renderListen()
    case 'pause':
      return pause()
    case 'prev':
      return previous()
    case 'next':
      return advance()
    case 'launch':
      return launch()
    case 'modeModal':
      return openModeModal(anchorEl)
    case 'mode':
      popover.close()
      Object.assign(c, state.modes[id], { mode: id })
      await save()
      sheet.close()
      if (waveMode) {
        playContext = { type: 'flow', name: modes[c.mode][0], id: null }
        await refill(true)
      }
      return page === 'flow' ? renderFlowPage() : renderListen()
    case 'source':
      return editSource(anchorEl)
    case 'setSource':
      popover.close()
      return setSource(id)
    case 'fromartist':
    case 'fromalbum':
    case 'fromtrack':
    case 'fromlist':
    case 'fromvibe':
      popover.close()
      return setSource(a.slice(4), id)
    case 'launchVibe':
      popover.close()
      sheet.close()
      customPresetVector = null
      customPresetLabel = ''
      c.source = 'vibe'
      c.seed = String(id)
      await save()
      return launch()
    case 'launchPreset':
      popover.close()
      sheet.close()
      customPresetVector = null
      customPresetLabel = ''
      c.source = 'preset'
      c.seed = String(id)
      await save()
      return launch()
    case 'gdriveSync': {
      toast('Синхронизация с Google Drive…')
      const r = await api('gdrive/sync', {})
      state = await api('state')
      if (page === 'settings') await renderSettings()
      return toast(
        `Манифест: ${r.manifest?.pending ?? 0} треков · Фич импортировано: ${r.features?.imported ?? 0}`,
      )
    }
    case 'gdrivePrefetch': {
      toast('Докачиваем треки в пул…')
      const r = await api('gdrive/prefetch', { limit: 10 })
      state = await api('state')
      if (page === 'settings') await renderSettings()
      return toast(`Скачано: ${r.downloaded ?? 0} из ${r.attempted ?? 0} · В архив: ${r.archived ?? 0}`)
    }
    case 'resetVibe':
      context = []
      liveVibe = null
      if (waveMode) await rebalanceQueue({ resetOffset: true })
      syncListenQueueAndVibe()
      if (page === 'flow') renderFlowPage()
      return toast('Вайб сессии сброшен')
    case 'rebuildVibes':
      toast('Пересобираем вайбы…')
      await ensureVibes(true)
      editingVibeId = null
      toast('Вайбы обновлены · ' + vibesList.length)
      if (sheet.open && $('#vibeModalList')) renderVibePickerModal()
      else if (page === 'flow') renderFlowPage()
      else if (page === 'listen') renderListen()
      return
    case 'startRenameVibe':
      editingVibeId = Number(id)
      if (sheet.open && $('#vibeModalList')) renderVibePickerModal()
      else if (page === 'flow') renderFlowPage()
      return
    case 'cancelRenameVibe':
      editingVibeId = null
      if (sheet.open && $('#vibeModalList')) renderVibePickerModal()
      else if (page === 'flow') renderFlowPage()
      return
    case 'rebuildMap':
      toast('Пересобираем карту и вайбы…')
      await ensureVibes(true)
      return renderMapPage()
    case 'mapExpandPlayer':
      window.__museMapExpandPlayer?.()
      return
    case 'mapPlayFirst':
      window.__museMapPlayFirst?.()
      return
    case 'mapCloseDrawer':
      $('#side')?.classList.remove('map-drawer-open')
      $('#mapDrawerVeil')?.remove()
      return
    case 'replaceVersion':
      popover.close()
      return openReplaceVersionModal(t)
    case 'runEnrich': {
      toast('Запускаем обогащение…')
      const r = await api('enrich/run', { limit: 20 })
      state = await api('state')
      if (page === 'settings') await renderSettings()
      return toast(`Обогащение завершено · библиотечных: ${r.status?.library ?? state.stats.total}`)
    }
    case 'tune':
      popover.close()
      draft = structuredClone(c)
      return tune()
    case 'reset':
      draft = structuredClone(state.defaults)
      return tune()
    case 'autoValue':
      draft[id] = null
      $('#v-' + id).textContent = '—'
      $('[data-key="' + id + '"]').value = 0.5
      return
    case 'preset':
      draft = structuredClone(state.presets[id])
      return tune()
    case 'dropPreset':
      state = await api('settings', { preset: id, remove: true })
      return tune()
    case 'savePreset': {
      const preset = $('#presetName').value
      state = await api('settings', { cfg: draft, preset })
      toast('Preset saved')
      break
    }
    case 'apply':
      state = await api('settings', { cfg: draft })
      break
    case 'import':
      return importDialog()
    case 'attach':
      return importDialog(t)
    case 'upload':
      return upload(id)
    case 'features': {
      const file = $('#features').files[0]
      if (!file) return toast('Select a JSONL file')
      const form = new FormData()
      form.append('file', file)
      return added((await api('features', form)).count)
    }
    case 'text':
      return added((await api('import', { text: $('#titles').value, name: $('#plname').value })).count)
    case 'scan':
      return added((await api('scan', {})).count)
    case 'demo': {
      const r = await api('import', { demo: true })
      await refresh()
      const s = await api('track/' + r.seed)
      remember([s])
      c = { ...c, source: 'track', seed: String(s.id) }
      await save()
      sheet.close()
      libTab = 'tracks'
      kind = ''
      await go('library')
      return toast('ListenBrainz sample added')
    }
    case 'sourceSearch':
      popover.close()
      return sourceTools.search(t?.title || searchQuery || query)
    case 'sourceOne':
      popover.close()
      return sourceTools.enqueue([t])
    case 'sourceAll':
      return sourceTools.enqueue()
    case 'sourceBatch':
      return sourceTools.enqueue(entries)
    case 'sourceStatus':
      return sourceTools.status()
    case 'sourceCancel':
      return sourceTools.cancel()
    case 'sourceTrack': {
      const row = await api('track/' + Number(id))
      remember([row])
      return menu(row, anchorEl)
    }
    case 'external':
      return external()
    case 'jam':
      return added((await api('discover', { provider: 'jamendo', query: $('#jam').value })).count)
    case 'batch': {
      const list = $$('input[name=discover]:checked').map((x) => Number(x.value))
      const el = $('#batchProgress')
      if (!list.length) return toast('Select at least one track')
      let n = 0
      for (const [i, seed] of list.entries()) {
        if (!sheet.open || !el.isConnected) return
        el.textContent = `Finding similar · ${i + 1} of ${list.length}`
        try {
          n += (await api('discover', { provider: 'listenbrainz', id: seed })).count
        } catch {
          /* Skip failed seed and continue batch. */
        }
      }
      await refresh()
      sheet.close()
      return toast('Found links · ' + n)
    }
    case 'similar': {
      popover.close()
      if (!state.permissions.listenbrainz) return external()
      const r = await api('discover', { provider: 'listenbrainz', id: +id })
      if (!r.count) return toast('No matches on ListenBrainz')
      await refresh()
      c.source = 'track'
      c.seed = id
      await save()
      sheet.close()
      return toast('Similar tracks found · ' + r.count)
    }
    case 'video':
      popover.close()
      audio.pause()
      return modal(
        t.title,
        `<iframe style="width:100%;aspect-ratio:16/9;border:0" src="https://www.youtube-nocookie.com/embed/${e(t.meta.youtube)}" title="YouTube" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe><p>The embedded player runs separately from the queue.</p>`,
      )
    case 'menu':
      return menu(t, anchorEl)
    case 'why':
      popover.close()
      return why(t)
    case 'edit':
      popover.close()
      return edit(t)
    case 'searchTab':
      searchTab = id
      return renderSearch()
    case 'clearSearch':
      searchQuery = ''
      return renderSearch()
    case 'applySearch':
      searchQuery = id
      return renderSearch()
    case 'delSearchHist':
      searchHistory.splice(Number(id), 1)
      saveLS('f_search_hist', searchHistory)
      return loadSearchResults(false)
    case 'clearSearchHist':
      searchHistory = []
      saveLS('f_search_hist', searchHistory)
      return loadSearchResults(false)
    case 'histFilter': {
      historyFilter = id
      const filterNames = { all: 'All', finish: 'Finished', like: 'Liked', skip: 'Skipped' }
      const crumb = $('.crumb strong')
      if (crumb) crumb.textContent = filterNames[id] || id
      for (const el of $$('.filter-strip [data-act="histFilter"]')) {
        el.classList.toggle('on', el.dataset.id === id)
      }
      return renderHistory(true)
    }
    case 'settingsTab':
      settingsTab = id
      if (id === 'analytics') analysisData = null
      return renderSettings()
    case 'rules':
    case 'artistRule':
      popover.close()
      return modal(
        'Artist rule',
        `<input id="name" placeholder="Artist name" value="${e(a === 'artistRule' ? id : t?.artist)}"><div class="wrap">${btn('block', 'ban', 'Block', 'red')}${btn('allow', 'check', 'Allowlist', 'btn')}</div>`,
      )
    case 'unrule':
    case 'block':
    case 'allow': {
      const artist = a === 'unrule' ? id : $('#name').value.trim()
      if (!artist) return toast('Enter an artist name')
      state = await api('artist', { artist, rule: a })
      sheet.close()
      if (a === 'block') {
        const matches = (x) => x?.artist.toLowerCase() === artist.toLowerCase()
        queue = queue.filter((x) => !matches(x))
        if (matches(current)) advance(false)
      }
      await go(page)
      return toast('Rule updated')
    }
    case 'rollback':
      state = await api('rollback', { id: +id })
      analysisData = null
      return renderSettings()
    case 'logout':
      await api('logout', {})
      location.reload()
      return
    default:
      return
  }
  c = state.cfg
  sheet.close()
  if (waveMode) await refill(true)
  await go(page)
}

document.addEventListener('click', (ev) => {
  if (ev.target === sheet && !$('#login')) {
    sheet.close()
    return
  }
  const b = ev.target.closest('[data-act]')
  if (!b || b.disabled) return
  ev.preventDefault()
  const insidePopover = Boolean(b.closest('#ctxMenu'))
  const anchorEl = insidePopover ? popover.anchor() : b
  if (!insidePopover && popover.isOpen() && popover.anchor() === b) {
    popover.close()
    return
  }
  run(async () => {
    b.disabled = true
    try {
      await doAction(b.dataset.act, b.dataset.id, anchorEl)
    } finally {
      if (b.isConnected) b.disabled = false
    }
  })
})

sheet.addEventListener('close', () => {
  sheet.classList.remove('picker-modal')
  if (!sheet.open) sheet.querySelector('iframe')?.remove()
})
sheet.addEventListener('cancel', (ev) => {
  if ($('#login')) ev.preventDefault()
})

run(start)
