import { coverage, installSession, seek } from './playback.js'
import { artwork } from './art.js'
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)]
const audio = $('#audio'),
  sheet = $('#sheet'),
  note = $('#note')
const e = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  )
const icon = (name, cls = '') =>
  `<svg aria-hidden="true" class="${cls}"><use href="/static/icons.svg#${name}"/></svg>`
const btn = (act, ic, text = '', cls = '', id = '', title = '') =>
  `<button data-act="${act}" data-id="${e(id)}" class="${cls}" ${title ? 'title="' + e(title) + '" aria-label="' + e(title) + '"' : ''}>${ic ? icon(ic) : ''}${text}</button>`
const ib = (act, ic, title, id = '', cls = '') => btn(act, ic, '', 'plain circle ' + cls, id, title)
const pages = {
  home: ['audio-lines', 'Слушать'],
  find: ['compass', 'Находки'],
  library: ['library', 'Коллекция'],
  analytics: ['chart-no-axes-column', 'Аналитика'],
  settings: ['settings-2', 'Настройки'],
}
const modes = {
  mix: [
    'Моя волна',
    'Любимое и новое',
    'Знакомые треки и новые находки в твоём вкусе',
    'audio-lines',
    '#b8a5ff',
    '#46318a',
  ],
  new: ['Открытия', 'Только незнакомое', 'Музыка, которую ты ещё не слушал', 'compass', '#64e7cf', '#194d56'],
  forgotten: [
    'Забытое',
    'Из старых лайков',
    'Избранное, которое давно не звучало',
    'history',
    '#ffb580',
    '#662f33',
  ],
  venture: [
    'Эксперимент',
    'Смелее привычного',
    'Больше неожиданных артистов и жанров',
    'orbit',
    '#f795cf',
    '#6e235f',
  ],
}
const models = {
  taste: 'Личный вкус',
  sound: 'Звучание',
  related: 'ListenBrainz',
  lists: 'Плейлисты',
  session: 'Текущая сессия',
  mood: 'Фильтры и настроение',
  social: 'Похожие слушатели',
}
const actions = {
  like: 'Нравится',
  unlike: 'Убрать лайк',
  dislike: 'Не нравится',
  more: 'Больше такого',
  less: 'Меньше такого',
  later: 'Не в настроение',
  known: 'Уже знаю',
  report: 'Подозрение на ИИ',
  unreport: 'Снять подозрение',
  restore: 'Вернуть в волну',
  finish: 'Дослушано',
  skip: 'Пропущено',
  repeat: 'Повтор',
}
const sources = {
  all: 'Вся коллекция',
  recent: 'Недавнее',
  track: 'Трек',
  artist: 'Исполнитель',
  list: 'Плейлист',
}
let state,
  c,
  page = 'home',
  kind = '',
  pid = '',
  query = '',
  timer,
  current = null,
  queue = [],
  past = [],
  context = [],
  waveMode = false
let entries = [],
  findings = [],
  lookup = new Map(),
  more = false,
  gen = 0,
  trackTimer,
  saveDelay
let offset = 0
function toast(msg) {
  clearTimeout(timer)
  ;(sheet.open ? sheet : document.body).append(note)
  note.hidden = false
  note.textContent = msg
  timer = setTimeout(() => (note.hidden = true), 3700)
}
function modal(title, html, footer = '') {
  document.body.append(note)
  note.hidden = true
  sheet.innerHTML = `<div class="dhead spread"><h2 class="ellipsis">${e(title)}</h2>${ib('close', 'x', 'Закрыть')}</div><div class="dbody">${html}</div>${footer ? '<div class="dfoot spread">' + footer + '</div>' : ''}`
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
    throw Error('Сервер не ответил · ' + r.status)
  const j = await r.json()
  if (!r.ok) {
    if (r.status === 401) login()
    throw Error(j.error || 'Ошибка сервера')
  }
  return j
}
const run = (fn) =>
  Promise.resolve()
    .then(fn)
    .catch((err) => toast(err.message))
function login() {
  modal(
    'Фаза',
    `<form id="login" class="stack"><label>Пароль<input type="password" required id="pass" autocomplete="current-password"></label><button class="primary">Войти</button></form>`,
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
const title = (t) => t.artist + ' — ' + t.title
const time = (s) =>
  !Number.isFinite(s) ? '0:00' : Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0')
function hue(t) {
  return Array.from(t.artist + t.title).reduce((s, x) => (s * 31 + x.charCodeAt(0)) & 65535, 0) % 360
}
function cover(t, action = 'pick') {
  return `<button class="cover" style="--h:${hue(t)}" data-act="${action}" data-id="${t.id}" aria-label="${e(title(t))}">${icon(!t.playable ? 'music-2' : t.id === current?.id && !audio.paused ? 'audio-lines' : 'play')}</button>`
}
function rows(tracks) {
  return tracks
    .map(
      (t) => `<div class="track ${t.id === current?.id ? 'current' : ''}" data-track="${t.id}">${cover(t)}
   <button class="textbtn grow" data-act="pick" data-id="${t.id}"><b class="ellipsis">${e(t.title)}</b><small class="ellipsis">${e(t.artist)}${!t.playable ? ' · Без аудио' : ''}</small></button>
   ${t.why ? btn('why', '', t.why.score.toFixed(2), 'plain mini desktop', t.id, 'Почему этот трек?') : ''}
   <span class="badge">${t.meta.duration ? time(t.meta.duration) : ''}</span>
   ${ib(t.liked ? 'unlike' : 'like', 'heart', t.liked ? 'Убрать лайк' : 'Нравится', t.id, t.liked ? 'hot' : '')}
   ${ib('menu', 'ellipsis', 'Ещё', t.id)}</div>`,
    )
    .join('')
}
function nav() {
  const links = Object.entries(pages).map(([k, [ic, txt]]) =>
    btn('go', ic, txt, page === k ? 'active' : '', k),
  )
  $('#side').innerHTML =
    `<div class="brand"><img src="/static/mark.svg" alt="">Фаза</div><nav>${links.slice(0, 4).join('')}</nav>
   <div class="sidelist"><div class="spread"><b>Плейлисты</b>${ib('newlist', 'plus', 'Новый плейлист')}</div>
   <nav>${btn('likes', 'heart', 'Любимое')}${state.lists.map((l) => btn('list', 'list-music', '<span class="ellipsis">' + e(l.name) + '</span>', '', l.id)).join('')}</nav></div>
   <nav class="sidebottom">${btn('import', 'plus', 'Добавить музыку', 'add tinted')}${links[4]}</nav>`
  $('#head').innerHTML =
    `<h1>${pages[page][1]}</h1><div class="row">${btn('search', 'search', '<span class="desktop">Поиск по коллекции</span>', 'search', '', 'Поиск')}${ib('import', 'plus', 'Добавить музыку', '', 'mobile')}${ib('tune', 'sliders-horizontal', 'Настроить волну', '', 'desktop')}</div>`
}
function sourceName() {
  return (
    {
      list: state.lists.find((l) => l.id == c.seed)?.name,
      track: lookup.get(+c.seed)?.title,
      artist: c.seed,
    }[c.source] || sources[c.source]
  )
}
function empty(ic, a, b, buttons = '') {
  return `<div class="empty">${icon(ic)}<div class="grow"><h3>${a}</h3><p>${b}</p></div>${buttons}</div>`
}
function home() {
  const [name, , sub, , , tone] = modes[c.mode]
  $('#view').innerHTML = `<section class="hero" style="--tone:${tone}">
   <img alt="" src="${artwork(Object.keys(modes).indexOf(c.mode))}">
   ${btn('source', 'layers', '<span class="ellipsis">' + e(sourceName()) + '</span>' + icon('chevron-down'), 'source')}
   <h2>${name}</h2><p>${sub}</p>
   <div class="row controls">${btn('launch', 'play', 'Запустить волну', 'white big')}${btn('tune', 'sliders-horizontal', '<span class="desktop">Настроить</span>', 'tune big', '', 'Настроить волну')}</div>
   </section>
   <section><div class="spread"><h2>Режим волны</h2>${btn('tune', 'sliders-horizontal', 'Параметры', 'plain mobile')}</div>
   <div class="modes">${Object.entries(modes)
     .map(
       ([k, [label, hint, , ic, color]]) =>
         `<button class="mode ${k === c.mode ? 'active' : ''}" style="--c:${color}" data-act="mode" data-id="${k}" aria-pressed="${k === c.mode}"><span class="symbol">${icon(ic)}</span><strong>${label}</strong><small>${hint}</small>${k === c.mode ? icon('circle-check', 'check') : ''}</button>`,
     )
     .join('')}</div></section>
   <section id="next"></section>`
  showQueue()
}
function showQueue() {
  renderUpNext()
  const el = $('#next')
  if (!el) return
  el.innerHTML =
    `<div class="spread"><h2>Дальше в очереди</h2>${queue.length ? btn('clear', 'list-x', 'Очистить', 'plain') : ''}</div>` +
    (queue.length
      ? rows(queue)
      : state.stats.playable
        ? empty(
            'list-music',
            'Очередь пуста',
            'Запусти волну или выбери трек в коллекции.',
            btn('go', 'library', 'Коллекция', '', 'library'),
          )
        : empty(
            'music-2',
            'Добавь свою музыку',
            'Загрузи аудио для волны или список треков для рекомендаций.',
            btn('import', 'plus', 'Добавить', 'tinted'),
          ))
}
function find() {
  $('#view').innerHTML =
    `<section class="box stack"><div class="spread"><h3>Рекомендации</h3>${btn('source', 'layers', e(sourceName()), 'plain')}</div>
    <p>Здесь видны и треки без аудио. В режиме «${modes[c.mode][0]}» действуют твои фильтры.</p>
    <div class="wrap">${btn('recommend', 'refresh-cw', 'Подобрать', 'primary')}${btn('tune', 'sliders-horizontal', 'Настроить')}${btn('external', 'globe', 'Найти новые')}</div></section>
    <section>${findings.length ? rows(findings) : empty('compass', 'Открой новые треки', 'Ищи по своей коллекции, запроси похожие в ListenBrainz или проверь выдачу на примере Muse.', btn('demo', '', 'Пример Muse', 'tinted'))}</section>`
}
function library() {
  const tabs = {
    '': 'Все',
    audio: 'С аудио',
    liked: 'Любимое',
    recent: 'Недавнее',
    missing: 'Без аудио',
    rejected: 'Скрытые',
    reports: 'Подозрение на ИИ',
  }
  const pl = state.lists.find((l) => l.id == pid)
  $('#view').innerHTML =
    `<div class="stack"><div class="spread"><h2>${pl ? e(pl.name) : state.stats.total + ' треков'}</h2><div class="wrap">${pl ? ib('fromlist', 'radio', 'Волна по плейлисту', pid) + ib('deleteList', 'trash-2', 'Удалить плейлист', pid) : ib('newlist', 'list-plus', 'Создать плейлист')}${btn('import', 'plus', 'Добавить', 'tinted')}</div></div>
  <input type="search" id="query" placeholder="Найти трек или исполнителя" value="${e(query)}">
  <div class="tags">${Object.entries(tabs)
    .map(([k, v]) => btn('filter', '', v, !pid && kind === k ? 'active' : '', k))
    .join('')}</div>
  ${state.lists.length ? '<div class="tags">' + state.lists.map((l) => btn('list', 'list-music', e(l.name) + ' · ' + l.n, pid == l.id ? 'active' : '', l.id)).join('') + '</div>' : ''}</div>
  <section id="results"></section>`
  $('#query').oninput = (evt) => {
    query = evt.target.value
    clearTimeout(saveDelay)
    saveDelay = setTimeout(() => run(() => load(0)), 220)
  }
  return load(0)
}
async function load(start) {
  const id = ++gen
  const r = await api('tracks?' + new URLSearchParams({ kind, q: query, list: pid, offset: start }))
  if (id !== gen || page !== 'library') return
  offset = start
  entries = r.rows
  remember(entries)
  more = r.more
  $('#results').innerHTML =
    (entries.length
      ? rows(entries)
      : empty(
          'library',
          'Здесь пока пусто',
          'Измени запрос или добавь музыку.',
          btn('import', 'plus', 'Добавить'),
        )) +
    '<div class="spread">' +
    (offset ? btn('prevPage', 'chevron-left', 'Назад') : '<span></span>') +
    (more ? btn('nextPage', 'chevron-right', 'Дальше') : '') +
    '</div>'
}
async function go(p) {
  page = p
  sheet.close()
  window.scrollTo(0, 0)
  if (page !== 'library') {
    query = ''
    kind = ''
    pid = ''
  }
  nav()
  if (p === 'home') home()
  if (p === 'library') await library()
  if (p === 'find') find()
  if (p === 'settings') settings()
  if (p === 'analytics') await analytics()
}
async function refresh() {
  state = await api('state')
  nav()
}
async function start() {
  await refresh()
  c = state.cfg
  if (c.source === 'track') {
    const t = await api('track/' + Number(c.seed))
    remember([t])
  }
  if (state.resume) {
    const saved = await api('resume')
    if (saved.rows.length) {
      remember(saved.rows)
      queue = saved.rows
      waveMode = saved.wave
      play(queue.shift(), true, saved.position, saved.ranges)
    }
  }
  await go('home')
}
function editSource() {
  modal(
    'Источник волны',
    `<div class="menu">${Object.entries(sources)
      .map(([k, v]) => btn('setSource', k === c.source ? 'check' : 'circle', v, '', k))
      .join('')}</div>`,
  )
}
async function setSource(src, seed = '') {
  if (src === 'list' && !seed) {
    modal(
      'Выбери плейлист',
      state.lists.length
        ? state.lists.map((l) => btn('fromlist', 'list-music', e(l.name), '', l.id)).join('')
        : btn('newlist', 'plus', 'Создать плейлист'),
    )
    return
  }
  if (['artist', 'track'].includes(src) && !seed) {
    modal(
      'Выбери источник',
      '<input id="choose" type="search" placeholder="Трек или исполнитель"><div class="menu" id="choices"></div>',
    )
    async function search() {
      let { rows: r } = await api('tracks?q=' + encodeURIComponent($('#choose').value))
      remember(r)
      if (!$('#choices')) return
      $('#choices').innerHTML = r.length
        ? (src === 'track'
            ? r.map((t) => btn('fromtrack', 'music-2', e(title(t)), '', t.id))
            : [...new Set(r.map((t) => t.artist))].map((a) => btn('fromartist', 'mic', e(a), '', a))
          ).join('')
        : btn('import', 'plus', 'Добавить музыку')
    }
    $('#choose').oninput = () => {
      clearTimeout(saveDelay)
      saveDelay = setTimeout(() => run(search), 200)
    }
    await search()
    return
  }
  c.source = src
  c.seed = String(seed)
  await save()
  if (waveMode) await refill(true)
  findings = []
  await go(page === 'find' ? 'find' : 'home')
}
async function save() {
  state = await api('settings', { cfg: c })
  c = state.cfg
}
function importDialog(t) {
  modal(
    t ? 'Привязать аудио' : 'Добавить музыку',
    `
   <div class="stack"><h3>${t ? e(title(t)) : 'Аудиофайлы'}</h3><p>MP3, FLAC, M4A, WAV, OGG, Opus · до 150 МБ на файл. Без тегов используй имя «Исполнитель — Трек».</p>
   <input id="files" type="file" accept="audio/*,.flac,.opus,.m4a" ${t ? '' : 'multiple'}>
   ${btn('upload', 'upload', 'Загрузить', 'primary', t?.id || '')}<progress id="uploadBar" hidden></progress></div>
   ${
     t
       ? ''
       : `<details ${state.stats.total ? '' : 'open'}><summary>Список треков</summary><div class="stack">
    <p>TXT, CSV, JSON, M3U с EXTINF. Для текста — по треку на строку. Аудио при этом не загружается.</p>
    <input type="file" id="textfile" accept=".txt,.csv,.json,.m3u,.m3u8">
    <textarea id="titles" placeholder="Muse — Blockades"></textarea>
    <input id="plname" placeholder="Название плейлиста (необязательно)">
    ${btn('text', 'list-plus', 'Импортировать')}</div></details>
    <details><summary>Признаки с ноутбука</summary><div class="stack">
    <p>Выбери JSONL из trainer.py. Существующие записи получат признаки, новые останутся незнакомыми. Плейлист не создаётся.</p>
    <input type="file" id="features" accept=".jsonl">
    ${btn('features', 'upload', 'Импортировать признаки')}
    </div></details>
    ${btn('demo', 'sparkles', 'Пример Muse · 16 записей без аудио', 'tinted')}
    ${state.cloud ? btn('scan', 'cloud', 'Сканировать подключённую папку') : ''}
    ${btn('external', 'globe', 'Внешние источники')}`
   }`,
  )
  if (!t)
    $('#textfile').onchange = async (evt) => {
      const f = evt.target.files[0]
      if (f) {
        $('#titles').value = await f.text()
        $('#plname').value = f.name.replace(/\.[^.]+$/, '')
      }
    }
}
async function external() {
  const seeds = state.permissions.listenbrainz ? (await api('seeds', { cfg: c })).seeds : []
  modal(
    'Внешние источники',
    `
   <h3>ListenBrainz</h3><p>Выбери «Ещё → Найти похожие» у трека. Сервис получит его название и исполнителя. В ответе будут метаданные без аудио.</p>
   ${seeds.length ? seeds.map((s) => `<label class="flex"><input type="checkbox" name="discover" value="${s.id}" checked><span class="ellipsis">${e(title(s))}</span></label>`).join('') + btn('batch', 'compass', 'Найти по выбранным', 'primary') + '<p id="batchProgress"></p>' : btn('go', 'library', 'К трекам', '', 'library')}
   <h3>Jamendo</h3><p>Поиск доступных потоков независимых артистов. ${state.jamendo ? '' : 'Для подключения нужен JAMENDO_CLIENT_ID на сервере.'}</p>
   ${state.jamendo && state.permissions.jamendo ? '<input id="jam" placeholder="Например, synth rock">' + btn('jam', 'search', 'Искать и добавить') : ''}
   ${btn('go', 'settings-2', 'Разрешения источников', 'tinted', 'settings')}`,
  )
}
async function requestWave(play, exclude = [], tail = []) {
  const result = await api('wave', { cfg: c, audio: play, exclude, tail, context })
  return result
}
async function recommend() {
  const r = await requestWave(false)
  remember(r.rows)
  findings = r.rows
  await go('find')
  if (!findings.length) toast('Нет совпадений. Проверь знакомость и фильтры.')
}
async function added(n) {
  sheet.close()
  await refresh()
  kind = ''
  pid = ''
  query = ''
  findings = []
  await go('library')
  toast('Обработано треков · ' + n)
}
async function upload(id) {
  const files = [...$('#files').files],
    bar = $('#uploadBar')
  if (!files.length) return toast('Выбери аудио')
  bar.hidden = false
  bar.max = files.length
  bar.value = 0
  let failed = 0,
    reason = ''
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
  if (failed) toast('Не загружено: ' + failed + '. ' + reason)
}
let draft
const scales = {
  novelty: 'Незнакомая музыка',
  similarity: 'Похожесть звучания',
  explore: 'Экспериментальность',
  recent: 'Влияние недавнего',
  popularity: 'Популярность',
  energy: 'Энергичность',
  valence: 'Настроение',
  familiar: 'Знакомость после прослушивания',
  ai: 'Порог подозрения на ИИ',
  likeBoost: 'Влияние лайков',
  skipPenalty: 'Штраф за пропуск',
  dislikePenalty: 'Штраф за дизлайк',
  repeatBoost: 'Влияние повторов',
  sessionBoost: 'Влияние сессии',
}
function toggle(k, label, value = draft[k]) {
  return `<label class="spread">${label}<input type="checkbox" data-key="${k}" ${value ? 'checked' : ''}></label>`
}
function range(k, model = false) {
  const val = model ? (draft.auto ? state.learned : draft.weights)[k] : draft[k],
    optional = ['popularity', 'energy', 'valence'].includes(k)
  return `<label><div class="spread"><span>${model ? models[k] : scales[k]}</span><div class="row">
    ${optional ? `<button type="button" class="mini ${val === null ? 'tinted' : ''}" data-act="autoValue" data-id="${k}">Авто</button>` : ''}
    <b class="hot" id="v-${k}">${val === null ? '—' : Number(val).toFixed(2)}</b></div></div>
    <input type="range" min="0" max="1" step="0.01" data-key="${k}" value="${val ?? 0.5}"></label>`
}
const num = (k, label) =>
  `<label class="spread">${label}<input type="number" min="0" max="9999" step="1" data-key="${k}" value="${draft[k]}"></label>`
const txt = (k, label) =>
  `<label>${label}<input data-key="${k}" value="${e(draft[k])}" placeholder="Через запятую"></label>`
const group = (name, html, open = false) =>
  `<details ${open ? 'open' : ''}><summary>${name}</summary><div class="stack">${html}</div></details>`
function tune() {
  const presetNames = Object.keys(state.presets)
  modal(
    'Параметры волны',
    `
   <div class="spread"><b>${modes[draft.mode][0]}</b>${btn('reset', '', 'Сбросить', 'plain')}</div>
   ${presetNames.length ? '<div class="tags">' + presetNames.map((p) => btn('preset', 'bookmark', e(p), '', p)).join('') + '</div>' : ''}
   ${['novelty', 'similarity', 'explore', 'recent'].map((k) => range(k)).join('')}
   ${num('spacing', 'Интервал артиста, треков')}
   ${group(
     'Звучание и настроение',
     range('energy') +
       range('valence') +
       '<p>От спокойного к энергичному, от мрачного к светлому.</p>' +
       range('popularity') +
       toggle('strict', 'Только с известными значениями') +
       '<label>Вокал<select data-key="vocals">' +
       ['', 'Мужской', 'Женский', 'Инструментал']
         .map((v) => `<option value="${v}" ${draft.vocals === v ? 'selected' : ''}>${v || 'Любой'}</option>`)
         .join('') +
       '</select></label>',
   )}
   ${group('Годы, жанры и языки', num('start', 'Год от') + num('end', 'Год до') + txt('genres', 'Жанры') + txt('noGenres', 'Исключить жанры') + txt('languages', 'Языки') + txt('noLanguages', 'Исключить языки'))}
   ${group('Знакомость и повторы', range('familiar') + toggle('knownLists', 'Считать плейлисты знакомыми') + toggle('dedup', 'Объединять дубликаты и ремастеры') + toggle('splitVersions', 'Различать ремиксы и версии') + num('cooldown', 'Пауза после пропуска, дней') + num('forgotten', 'Забытое через, дней'))}
   ${group('Фильтр ИИ', range('ai') + '<p>Скрываем треки с оценкой от порога включительно. Учитываем оценки из импорта и твои отметки. Неоценённые треки пропускаем. Исключения — в настройках.</p>')}
   ${group(
     'Модели и обучение',
     toggle('auto', 'Автоматические веса') +
       toggle('feedback', 'Обновлять при реакциях') +
       '<p>Сдвиг любого веса включает ручной режим. При переходе ползунком остальные веса сохраняются. Отключи переключатель, чтобы вернуть свои ручные значения.</p>' +
       Object.keys(models)
         .map((k) => range(k, true))
         .join(''),
   )}
   ${group('Сила реакций', ['likeBoost', 'skipPenalty', 'dislikePenalty', 'repeatBoost', 'sessionBoost'].map((k) => range(k)).join(''))}
   ${group(
     'Пресеты',
     '<input id="presetName" placeholder="Имя пресета">' +
       btn('savePreset', 'bookmark', 'Сохранить пресет') +
       presetNames
         .map((k) => `<div class="spread">${e(k)}${ib('dropPreset', 'trash-2', 'Удалить', k)}</div>`)
         .join(''),
   )}
  `,
    btn('close', '', 'Отмена', 'plain') + btn('apply', 'check', 'Применить', 'primary'),
  )
  $$('dialog [data-key]').forEach(
    (x) =>
      (x.oninput = () => {
        const k = x.dataset.key,
          v =
            x.type === 'checkbox'
              ? x.checked
              : ['range', 'number'].includes(x.type)
                ? Number(x.value)
                : x.value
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
        if (x.type === 'range') {
          $('#v-' + k).textContent = v.toFixed(2)
          x.closest('label').querySelector('button')?.classList.remove('tinted')
        }
      }),
  )
}
function settings() {
  $('#view').innerHTML =
    `<div class="stack"><section class="box stack"><h2>Моя волна</h2><p>Звучание, знакомость, фильтр ИИ, алгоритмы и пресеты.</p>
   ${btn('tune', 'sliders-horizontal', 'Настроить волну', 'tinted')}</section>
   <section class="box stack"><h2>Внешние источники</h2><p>История и реакции остаются на сервере. Запросы отправляются при использовании разрешённого источника.</p>
   ${toggle('listenbrainz', 'ListenBrainz · названия и исполнители', !!state.permissions.listenbrainz)}
   ${toggle('jamendo', 'Jamendo · запросы и потоковое аудио', !!state.permissions.jamendo)}
   ${toggle('youtube', 'YouTube · поиск и встроенный плеер', !!state.permissions.youtube)}
   <p>Jamendo · ${state.jamendo ? 'подключён' : 'нет Client ID'} · Google Диск / папка · ${state.cloud ? 'подключена' : 'не настроена'}</p>
   ${btn('external', 'globe', 'Поиск по источникам')}</section>
   <section class="box stack"><h2>Исполнители</h2><p>Блокировка исключает исполнителя из волн. Белый список отключает для него фильтр ИИ.</p>
   ${Object.entries(state.rules)
     .map(
       ([k, v]) =>
         `<div class="spread"><b>${e(k)}</b><small>${v === 'block' ? 'Блокировка' : 'Белый список'}</small>${ib('unrule', 'x', 'Удалить правило', k)}</div>`,
     )
     .join('')}
   ${btn('rules', 'user-round-plus', 'Добавить правило')}</section>
   <section class="box stack"><h2>Хранилище</h2><p>Аудио доступно для ${state.stats.playable} из ${state.stats.total} треков. Лимит кеша подключённой папки — ${state.cache} МБ. Файлы, загруженные вручную, не вытесняются.</p>
   ${btn('import', 'upload', 'Импортировать')}${state.password ? btn('logout', 'log-out', 'Выйти') : ''}</section></div>`
  $$('#view [data-key]').forEach(
    (el) =>
      (el.onchange = () =>
        run(async () => {
          state = await api('settings', {
            permissions: { ...state.permissions, [el.dataset.key]: el.checked },
          })
          toast('Разрешения сохранены')
        })),
  )
}
async function analytics() {
  const a = await api('analysis')
  if (page !== 'analytics') return
  $('#view').innerHTML =
    `<section class="box stack"><h2>Модели</h2><p>${c.auto ? 'Автоматические' : 'Ручные'} веса · реакции на треки, где использован сигнал. Ошибка — средний квадрат отклонения от реакции, меньше лучше.</p>
    ${Object.entries(models)
      .map(([k, name]) => {
        const m = a.models[k],
          v = (c.auto ? state.learned : c.weights)[k]
        return `<div><div class="spread"><b>${name}</b><b class="hot">${v.toFixed(2)}</b></div><progress max="1" value="${v}"></progress>
      <small>Реакций ${m.count} · Лайков ${m.likes} · Скипов ${m.skips} · Ошибка ${m.count ? (m.error / m.count).toFixed(3) : '—'}</small></div>`
      })
      .join('')}
    ${btn('tune', 'sliders-horizontal', 'Настроить')}</section>
    <section class="box stack"><h2>Жанры за неделю</h2><p>Дослушивания за последние 7 дней и предыдущие 7 дней.</p>
    ${a.genres.map((x) => `<div class="spread">${e(x.genre)}<b>${x.current} / ${x.previous}</b></div>`).join('') || '<p>Пока нет прослушиваний с жанрами.</p>'}</section>
    ${group('История обучения', btn('rollback', 'rotate-ccw', 'Исходные веса', '', '0') + a.versions.map((x) => `<div class="spread"><span>№${x.id} · ${actions[x.reason] || e(x.reason)}<br><small>${new Date(x.at * 1000).toLocaleString('ru')}</small></span>${btn('rollback', '', 'Вернуть', '', x.id)}</div>`).join(''))}
    ${group('Последние действия', a.history.map((x) => `<div><b>${e(title(x))}</b><p>${actions[x.action]} · ${new Date(x.at * 1000).toLocaleString('ru')}</p></div>`).join('') || '<p>Пока нет действий</p>')}`
}
function menu(t) {
  const b = (act, ic, label = actions[act]) => btn(act, ic, label, '', t.id)
  modal(
    t.title,
    `<p>${e(t.artist)} · ${e(t.meta.album || '')}${t.playable ? '' : ' Только метаданные'}</p>
  <div class="menu">
   ${t.playable ? b('pick', 'play', 'Воспроизвести') + b('enqueue', 'list-end', 'В конец очереди') : b('attach', 'upload', 'Привязать аудиофайл')}
   ${b('why', 'info', 'Почему этот трек?')}${b('addTo', 'list-plus', 'В плейлист')}${pid ? b('removeFrom', 'list-minus', 'Убрать из плейлиста') : ''}
   ${b('fromtrack', 'radio', 'Волна по треку')}${btn('fromartist', 'mic', 'Волна по артисту', '', t.artist)}
   ${b('similar', 'compass', 'Найти похожие · ListenBrainz')}
   ${state.permissions.youtube && t.meta.youtube ? b('video', 'play', 'Смотреть на YouTube') : ''}
   ${state.permissions.youtube ? `<a class="btn" rel="noreferrer" target="_blank" href="https://www.youtube.com/results?search_query=${encodeURIComponent(title(t))}">Найти на YouTube ↗</a>` : ''}
   ${t.meta.share ? `<a class="btn" target="_blank" rel="noreferrer" href="${e(t.meta.share)}">Открыть в Jamendo ↗</a>` : ''}
   ${b(t.liked ? 'unlike' : 'like', 'heart')}${b(t.disliked ? 'restore' : 'dislike', 'thumbs-down')}${b('more', 'plus')}${b('less', 'minus')}${b('later', 'moon')}${b('known', 'check')}${b(t.reported ? 'unreport' : 'report', 'bot')}
   ${b('rules', 'shield', 'Правило для артиста')}${b('edit', 'pencil', 'Изменить признаки')}</div>`,
  )
}
function why(t) {
  const w = t.why
  modal(
    'Почему этот трек?',
    `<h3>${e(title(t))}</h3>${
      w
        ? `<p>${w.fresh ? 'Незнакомый' : 'Знакомый'} · итог ${w.score.toFixed(3)} с учётом случайного исследования. До него — ${w.affinity.toFixed(3)}.</p>
  <p>Оценка сигнала × эффективный вес</p>
  ${
    Object.entries(w.features)
      .map(
        ([k, v]) =>
          `<div class="spread">${models[k]}<b>${v.toFixed(2)} × ${w.weights[k].toFixed(2)}</b></div>`,
      )
      .join('') || '<p>Холодный старт · недостаточно признаков.</p>'
  }`
        : '<p>Выбран из коллекции вручную.</p>'
    }
  <p>Источник · ${e(t.origin)}<br>ИИ · ${t.reported ? '1.00, твоя отметка' : t.meta.ai != null ? t.meta.ai + ' ' + e(t.meta.aiReason || 'оценка из метаданных') : 'нет оценки'}</p>`,
  )
}
function edit(t) {
  const fields = {
    genre: 'Жанр',
    language: 'Язык',
    year: 'Год',
    energy: 'Энергичность',
    valence: 'Настроение',
    popularity: 'Популярность',
    ai: 'Подозрение на ИИ',
    aiReason: 'Причина',
    youtube: 'YouTube · ID видео (11 символов)',
  }
  modal(
    'Признаки трека',
    `<p>${e(title(t))}</p><form id="attrs" class="stack">
  ${Object.entries(fields)
    .map(
      ([k, v]) =>
        `<label>${v}<input name="${k}" ${['energy', 'valence', 'ai', 'popularity'].includes(k) ? 'type="number" min="0" max="1" step="0.01" placeholder="0–1"' : ''} value="${e(t.meta[k])}"></label>`,
    )
    .join('')}
  <label>Вокал<select name="vocals">${['', 'Мужской', 'Женский', 'Инструментал'].map((v) => `<option value="${v}" ${t.meta.vocals === v ? 'selected' : ''}>${v || 'Неизвестно'}</option>`).join('')}</select></label><button class="primary">Сохранить</button></form>`,
  )
  $('#attrs').onsubmit = (evt) => {
    evt.preventDefault()
    run(async () => {
      const u = await api('attributes', { id: t.id, meta: Object.fromEntries(new FormData(evt.target)) })
      update(u)
      sheet.close()
      toast('Признаки обновлены')
    })
  }
}
function update(t) {
  for (const x of [current, lookup.get(t.id), ...entries, ...queue, ...findings])
    if (x?.id === t.id) Object.assign(x, t)
  for (const row of $$('[data-track="' + t.id + '"]')) row.outerHTML = rows([lookup.get(t.id) || t])
  if (current?.id === t.id) player()
}
let revision = 0,
  cycle = [],
  finished = false,
  seekCount = 0
let restoredRanges = [],
  pendingRefill = null,
  awaitingNext = false,
  transientFailures = 0,
  offlineResume = null
const recentIds = () => [...past.slice(-99), current].filter(Boolean).map((t) => t.id)

function refill(reset = false) {
  if (!waveMode) return
  const rev = ++revision
  if (reset) cycle = recentIds()
  const pending = requestWave(true, cycle.slice(-1500), recentIds())
    .then((r) => {
      if (rev !== revision || !waveMode) return
      const pinned = queue.filter((t) => t.queuedByUser)
      const omitted = new Set([...cycle, ...pinned.map((t) => t.id)])
      queue = [...r.rows.filter((t) => !omitted.has(t.id)), ...pinned]
      remember(queue)
      showQueue()
    })
    .finally(() => {
      if (pendingRefill !== pending) return
      pendingRefill = null
      if (awaitingNext && waveMode && rev === revision) {
        awaitingNext = false
        if (queue.length) play(queue.shift())
        else toast('Больше подходящих треков нет')
      }
    })
  pendingRefill = pending
  return pending
}

function stopWave() {
  waveMode = false
  awaitingNext = false
  pendingRefill = null
  revision++
}

async function launch() {
  if (!state.stats.playable) return importDialog()
  stopWave()
  context = []
  cycle = []
  past = []
  waveMode = true
  const rev = ++revision
  const r = await requestWave(true).catch((err) => {
    if (rev === revision) stopWave()
    throw err
  })
  if (rev !== revision) return
  if (!r.rows.length) {
    waveMode = false
    modal(
      'Нет подходящего аудио',
      `<p>Без файлов: ${r.stats.missing || 0}. Отсеяно по знакомости: ${r.stats.familiar || 0}. Остальные ограничения: ${(r.stats.ai || 0) + (r.stats.filter || 0) + (r.stats.hidden || 0) + (r.stats.spacing || 0)}.</p>
    ${btn('tune', 'sliders-horizontal', 'Изменить параметры', 'primary')}${btn('go', 'compass', 'Открыть рекомендации', '', 'find')}${btn('import', 'upload', 'Загрузить аудио')}`,
    )
    return
  }
  remember(r.rows)
  queue = r.rows
  play(queue.shift(), true)
}
function renderUpNext() {
  const slot = sheet.querySelector('#upNext')
  if (!slot) return
  const next = queue[0]
  slot.textContent = next ? 'Далее · ' + title(next) : pendingRefill ? 'Подбираем треки…' : 'Конец очереди'
}
function openPlayer() {
  modal('Сейчас играет', '<div id="nowPlaying" class="stack"></div>')
  renderPlayerSheet()
  progress()
}
function renderPlayerSheet() {
  const el = sheet.querySelector('#nowPlaying')
  if (!el || !sheet.open || !current) return
  const t = current
  const art = artwork(Object.keys(modes).indexOf(c.mode))
  const controls = `${ib('prev', 'skip-back', 'Назад')}${btn('pause', audio.paused ? 'play' : 'pause', '', 'white circle', '', audio.paused ? 'Слушать' : 'Пауза')}${ib('next', 'skip-forward', 'Дальше')}`
  const reactions = `${ib(t.disliked ? 'restore' : 'dislike', 'thumbs-down', t.disliked ? 'Вернуть' : 'Не нравится', t.id, t.disliked ? 'hot' : '')}
   ${ib(t.liked ? 'unlike' : 'like', 'heart', t.liked ? 'Убрать лайк' : 'Нравится', t.id, t.liked ? 'hot' : '')}
   ${btn('more', 'circle-plus', 'Больше такого', 'tinted', t.id)}
   ${ib('menu', 'ellipsis', 'Ещё', t.id)}`
  if (el.dataset.id !== String(t.id)) {
    el.dataset.id = t.id
    el.innerHTML = `
    <div class="record-art" style="--h:${hue(t)}"><img alt="" src="${art}"></div>
    <div><h2 class="ellipsis">${e(t.title)}</h2><p class="ellipsis">${e(t.artist)}</p></div>
    <div><input id="fullSeek" aria-label="Перемотка" type="range" min="0" max="1" step=".001">
    <div class="spread"><small id="fullElapsed"></small><small id="fullEnd"></small></div></div>
    <div id="fullControls" class="flex"></div><div id="fullReactions" class="spread"></div>
    <button id="upNext" class="ellipsis" data-act="queue"></button>`
    el.querySelector('#fullSeek').oninput = (evt) => seek(audio, evt.target.value * audio.duration)
  }
  el.querySelector('#fullControls').innerHTML = controls
  el.querySelector('#fullReactions').innerHTML = reactions
  renderUpNext()
}
function player() {
  const t = current,
    el = $('#player')
  if (!t) {
    el.hidden = true
    return
  }
  el.hidden = false
  renderPlayerSheet()
  el.innerHTML = `<div class="row grow">${cover(t, 'expand')}<button class="textbtn grow" data-act="expand" data-id="${t.id}"><b class="ellipsis">${e(t.title)}</b><small class="ellipsis">${e(t.artist)}</small></button>
   ${ib(t.liked ? 'unlike' : 'like', 'heart', t.liked ? 'Убрать лайк' : 'Нравится', t.id, t.liked ? 'hot' : '')}</div>
   <div><div class="transport flex">${ib('prev', 'skip-back', 'Назад', '', 'desktop')}${btn('pause', audio.paused ? 'play' : 'pause', '', 'white circle', '', audio.paused ? 'Слушать' : 'Пауза')}${ib('next', 'skip-forward', 'Дальше')}</div>
   <div class="seek"><span id="elapsed">0:00</span><input id="seek" type="range" aria-label="Позиция" min="0" max="1" step="0.001" value="0"><span id="end">0:00</span></div></div>
   <div class="extras row">${ib('dislike', 'thumbs-down', 'Не нравится', t.id, 'desktop')}${ib('more', 'circle-plus', 'Больше такого', t.id, 'desktop')}${ib('menu', 'ellipsis', 'Ещё', t.id)}</div>`
  $('#seek').oninput = (evt) => {
    seek(audio, evt.target.value * audio.duration)
  }
  progress()
}
function fraction() {
  return audio.duration ? Math.min(1, audio.currentTime / audio.duration) : 0
}
function progress() {
  if (!$('#seek')) return
  $('#elapsed').textContent = time(audio.currentTime)
  $('#end').textContent = time(audio.duration)
  $('#seek').value = fraction()
  if (sheet.open && $('#fullSeek')) {
    $('#fullElapsed').textContent = time(audio.currentTime)
    $('#fullEnd').textContent = time(audio.duration)
    $('#fullSeek').value = fraction()
  }
}
function play(t, back = false, restore = null, ranges = []) {
  if (!t) return
  if (current && !back) past.push(current)
  if (past.length > 150) past.shift()
  awaitingNext = false
  transientFailures = 0
  offlineResume = null
  restoredRanges = ranges || []
  current = t
  finished = false
  seekCount = 0
  trackTimer = 0
  cycle.push(t.id)
  if (cycle.length > 1500) cycle.shift()
  remember([t])
  audio.src = '/api/play/' + t.id
  audio.onloadedmetadata = () => {
    if (restore !== null && Number.isFinite(audio.duration)) {
      audio.currentTime = Math.min(restore, Math.max(0, audio.duration - 0.5))
      progress()
    }
  }
  if (restore === null)
    audio.play().catch((err) => {
      if (err.name === 'NotAllowedError') toast('Нажми воспроизведение в плеере')
    })
  if ('mediaSession' in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: t.title,
      artist: t.artist,
      album: t.meta.album || 'Фаза',
    })
  }
  player()
  showQueue()
  if (restore === null && waveMode && queue.length < 3 && !pendingRefill) run(() => refill())
}
function previous() {
  if (audio.currentTime > 4 || !past.length) {
    audio.currentTime = 0
    return
  }
  queue.unshift({ ...current, queuedByUser: true })
  play(past.pop(), true)
}
// Take a synchronous snapshot before replacing the audio source. Serialize writes so that a
// delayed pause or checkpoint cannot undo a later skip, dislike, or completed listen.
let lastWrite = Promise.resolve()
function feedback(t, act, heard = coverage(audio, restoredRanges)) {
  const payload = {
    ...(act === 'progress' && t === current
      ? {
          position: audio.currentTime,
          ranges: heard.ranges,
          queue: queue.slice(0, 30).map((t) => t.id),
          wave: waveMode,
        }
      : {}),
    id: t.id,
    action: act,
    fraction: heard.fraction,
    seeks: seekCount,
    features: t.why?.features || {},
  }
  const pending = lastWrite.then(() => api('event', payload))
  lastWrite = pending.catch(() => {})
  return pending.then((result) => {
    state.learned = result.learned
    // Avoid replacing controls during a scrub gesture on every periodic checkpoint.
    if (act !== 'progress') update(result.track)
  })
}
function checkpoint() {
  if (!current || finished || audio.ended || audio.error || !audio.currentTime || !navigator.onLine) return
  trackTimer = Date.now()
  feedback(current, 'progress').catch((err) => toast(err.message))
}
function advance(skip = true) {
  if (!current) return
  if (skip && !finished) {
    const heard = coverage(audio, restoredRanges)
    const early = heard.fraction < 0.35
    const recorded = feedback(current, early ? 'skip' : 'leave', heard)
    if (early) {
      context.push([current.id, -c.skipPenalty])
      context = context.slice(-10)
    }
    const active = waveMode
    run(async () => {
      await recorded
      if (early && active && waveMode && queue.length > 1 && !pendingRefill) await refill()
    })
  }
  if (queue.length) play(queue.shift())
  else {
    finished = true
    audio.pause()
    if (waveMode && pendingRefill) awaitingNext = true
    else toast('Очередь закончилась')
  }
}
function pause() {
  if (!audio.paused) {
    audio.pause()
    return
  }
  if (offlineResume) {
    retryOffline()
    return
  }
  if (finished) {
    awaitingNext = false
    seek(audio, 0)
    finished = false
    restoredRanges = []
  }
  run(() => audio.play())
}
audio.onseeking = () => {
  seekCount++
}
audio.onplaying = () => {
  transientFailures = 0
  player()
}
audio.onpause = () => {
  player()
  checkpoint()
}
audio.ontimeupdate = () => {
  progress()
  if (!audio.paused && (!trackTimer || Date.now() - trackTimer > 20000)) checkpoint()
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden) checkpoint()
})
window.addEventListener('pagehide', checkpoint)
audio.onended = () => {
  const heard = coverage(audio, restoredRanges)
  const action = heard.fraction < 0.95 ? 'leave' : current.plays ? 'repeat' : 'finish'
  finished = true
  feedback(current, action, heard).catch((err) => toast(err.message))
  advance(false)
}
function retryOffline() {
  if (!offlineResume || !navigator.onLine) return
  const { position, ranges } = offlineResume
  offlineResume = null
  restoredRanges = ranges
  audio.onloadedmetadata = () => seek(audio, position)
  audio.load()
  run(() => audio.play())
}
window.addEventListener('online', retryOffline)
audio.onerror = () => {
  if (!current || !audio.error) return
  if (!navigator.onLine || audio.error.code === MediaError.MEDIA_ERR_NETWORK) {
    offlineResume = { position: audio.currentTime, ranges: coverage(audio, restoredRanges).ranges }
    if (navigator.onLine && ++transientFailures <= 2) {
      const pending = offlineResume
      setTimeout(() => {
        if (pending === offlineResume) retryOffline()
      }, 1000 * transientFailures)
    } else toast('Связь прервалась. Очередь сохранена.')
    player()
    return
  }
  const name = current.title
  advance(false)
  toast('Аудио недоступно · ' + name)
}
installSession(audio, previous, () => advance(), pause)
async function react(t, act) {
  const skip = ['less', 'later', 'dislike', 'report'].includes(act)
  if (['like', 'more', 'less', 'later', 'dislike'].includes(act)) {
    context.push([t.id, skip ? -1 : 1])
    context = context.slice(-10)
  }
  await feedback(t, act)
  if (skip) {
    queue = queue.filter((x) => x.id !== t.id)
    cycle.push(t.id)
  }
  if (waveMode) await refill()
  if (skip && t.id === current?.id) advance(false)
  toast(actions[act])
  showQueue()
}
async function doAction(a, id) {
  const t = current?.id === +id ? current : lookup.get(+id)
  if (Object.hasOwn(actions, a)) {
    if (!sheet.querySelector('#nowPlaying')) sheet.close()
    return react(t, a)
  }
  switch (a) {
    case 'close':
      return sheet.close()
    case 'go':
      if (id === 'library') {
        kind = ''
        pid = ''
        query = ''
      }
      await refresh()
      return go(id)
    case 'search':
      pid = ''
      kind = ''
      await go('library')
      return $('#query').focus()
    case 'likes':
      kind = 'liked'
      pid = ''
      query = ''
      return go('library')
    case 'filter':
      kind = id
      pid = ''
      return go('library')
    case 'list':
      pid = id
      kind = ''
      query = ''
      return go('library')
    case 'nextPage':
      window.scrollTo(0, 0)
      return load(offset + 50)
    case 'prevPage':
      window.scrollTo(0, 0)
      return load(offset - 50)
    case 'newlist':
      return modal(
        'Новый плейлист',
        '<input id="newName" placeholder="Название">' + btn('makeList', 'plus', 'Создать', 'primary', id),
      )
    case 'makeList': {
      const r = await api('list', { name: $('#newName').value, id: +id })
      await refresh()
      return doAction('list', String(r.pid))
    }
    case 'deleteList':
      if (!confirm('Удалить плейлист? Треки останутся в коллекции.')) return
      await api('list', { pid: +id, delete: true })
      if (c.source === 'list' && c.seed === id) {
        c.source = 'all'
        c.seed = ''
        await save()
      }
      return doAction('go', 'library')
    case 'addTo':
      return modal(
        'Добавить в плейлист',
        state.lists.map((l) => btn('putIn', 'list-music', e(l.name), '', l.id + ':' + id)).join('') +
          btn('newlist', 'plus', 'Новый плейлист', 'tinted', id),
      )
    case 'putIn': {
      const [l, i] = id.split(':')
      await api('list', { pid: +l, id: +i })
      sheet.close()
      await refresh()
      return toast('Трек в плейлисте')
    }
    case 'removeFrom':
      await api('list', { pid: +pid, id: +id, remove: true })
      sheet.close()
      await refresh()
      return go('library')
    case 'import':
      return importDialog()
    case 'upload':
      return upload(id)
    case 'features': {
      const file = $('#features').files[0]
      if (!file) return toast('Выбери JSONL')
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
      await recommend()
      return toast('Пример ListenBrainz · без аудио')
    }
    case 'external':
      return external()
    case 'jam':
      return added((await api('discover', { provider: 'jamendo', query: $('#jam').value })).count)
    case 'batch': {
      const list = $$('input[name=discover]:checked').map((x) => Number(x.value)),
        el = $('#batchProgress')
      if (!list.length) return toast('Выбери трек')
      let n = 0,
        errors = 0
      for (const [i, seed] of list.entries()) {
        if (!sheet.open || !el.isConnected) return
        el.textContent = 'Ищу похожие · ' + (i + 1) + ' из ' + list.length
        try {
          n += (await api('discover', { provider: 'listenbrainz', id: seed })).count
        } catch {
          errors++
        }
      }
      if (!sheet.open || !el.isConnected) return
      if (!n) return toast(errors ? 'Источник не ответил' : 'Не нашлось точных совпадений')
      await refresh()
      sheet.close()
      await recommend()
      return toast('Найдено связей · ' + n + (errors ? ' · Ошибок ' + errors : ''))
    }
    case 'similar': {
      if (!state.permissions.listenbrainz) return external()
      const r = await api('discover', { provider: 'listenbrainz', id: +id })
      if (!r.count) return toast('У ListenBrainz нет совпадений')
      await refresh()
      c.source = 'track'
      c.seed = id
      await save()
      sheet.close()
      return recommend()
    }
    case 'video':
      audio.pause()
      return modal(
        t.title,
        `<iframe style="width:100%;aspect-ratio:16/9;border:0" src="https://www.youtube-nocookie.com/embed/${e(t.meta.youtube)}" title="YouTube" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe><p>Внешний плеер работает отдельно от фоновой очереди.</p>`,
      )
    case 'menu':
      return menu(t)
    case 'why':
      return why(t)
    case 'edit':
      return edit(t)
    case 'attach':
      return importDialog(t)
    case 'source':
      return editSource()
    case 'setSource':
      return setSource(id)
    case 'fromartist':
    case 'fromtrack':
    case 'fromlist':
      return setSource(a.slice(4), id)
    case 'mode':
      Object.assign(c, state.modes[id], { mode: id })
      await save()
      if (waveMode) await refill(true)
      home()
      findings = []
      return
    case 'tune':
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
      toast('Пресет сохранён')
      break
    }
    case 'apply':
      state = await api('settings', { cfg: draft })
      break
    case 'launch':
      return launch()
    case 'recommend':
      return recommend()
    case 'pick':
      if (!t.playable) return menu(t)
      sheet.close()
      if (current?.id === t.id) return pause()
      if (queue.some((x) => x.id === t.id)) {
        queue = queue.filter((x) => x.id !== t.id)
      } else {
        stopWave()
        queue = (page === 'library' ? entries : page === 'find' ? findings : []).filter(
          (x) => x.playable && x.id !== t.id,
        )
      }
      return play(t)
    case 'enqueue':
      queue.push({ ...t, queuedByUser: true })
      sheet.close()
      showQueue()
      return toast('Добавлено в очередь')
    case 'expand':
      return openPlayer()
    case 'queue':
      await go('home')
      $('#next').scrollIntoView()
      return
    case 'pause':
      return pause()
    case 'prev':
      return previous()
    case 'next':
      return advance()
    case 'clear':
      queue = []
      stopWave()
      showQueue()
      return
    case 'rules':
      return modal(
        'Правило для артиста',
        `<input id="name" placeholder="Имя исполнителя" value="${e(t?.artist)}">${btn('block', 'ban', 'Заблокировать', 'red')}${btn('allow', 'check', 'В белый список')}`,
      )
    case 'unrule':
    case 'block':
    case 'allow': {
      const artist = a === 'unrule' ? id : $('#name').value.trim()
      if (!artist) return toast('Введи имя')
      state = await api('artist', { artist, rule: a })
      sheet.close()
      if (a === 'block') {
        const matches = (x) => x?.artist.toLowerCase() === artist.toLowerCase()
        queue = queue.filter((x) => !matches(x))
        findings = findings.filter((x) => !matches(x))
        if (matches(current)) advance(false)
      }
      await go(page)
      return toast('Правило обновлено')
    }
    case 'rollback':
      state = await api('rollback', { id: +id })
      return analytics()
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
  if (page === 'find') await recommend()
  else await go(page)
}
document.addEventListener('click', (ev) => {
  const b = ev.target.closest('[data-act]')
  if (!b || b.disabled) return
  ev.preventDefault()
  run(async () => {
    b.disabled = true
    try {
      await doAction(b.dataset.act, b.dataset.id)
    } finally {
      b.disabled = false
    }
  })
})
sheet.addEventListener('close', () => {
  if (!sheet.open) sheet.querySelector('iframe')?.remove()
})
sheet.addEventListener('cancel', (ev) => {
  if ($('#login')) ev.preventDefault()
})
run(start)
