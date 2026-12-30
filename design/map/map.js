const $ = (s) => document.querySelector(s)
const icon = (name) =>
  `<svg aria-hidden="true"><use href="#icon-${name}"/></svg>`
document
  .querySelectorAll('i')
  .forEach((i) => (i.outerHTML = icon(i.textContent)))
const world = $('#world'),
  main = $('main'),
  hint = $('#hint'),
  panel = $('#queue'),
  search = $('input[type=search]')
const ids = tracks.map((t) => t[0]),
  data = new Map(tracks.map((t) => [t[0], t]))
const info = (id) =>
  `<span>${data.get(id)[2]}<small>${data.get(id)[1]}</small></span>`
const cover = (id) => 'art/' + id + '.jpg'
let current = 171,
  route = [2049, 950, 3094],
  past = [3071, 3149, 2476, 2479],
  playing = true,
  drawing = false,
  historyOpen = false
const mobile = matchMedia('(max-width:760px)')
let desktopPlayer = false
const board = ids.slice(0, slots.length)
let zoom = 1,
  dx = 0,
  dy = 0,
  scale = 1,
  nodes = new Map(),
  timer,
  elapsed = 74
const likes = new Set(ids.filter((_, i) => i % 3 === 1)),
  dislikes = new Set()
const availability = new Map([
  [171, 'device'],
  [2049, 'server'],
  [950, 'missing'],
  [3094, 'failed'],
])
const states = {
  device: ['circle-check', 'Скачано на устройство'],
  server: ['circle', 'Доступно на сервере'],
  missing: ['circle-plus', 'Скачать трек'],
  loading: ['circle', 'Скачивание…'],
  failed: ['x', 'Ошибка скачивания · повторить'],
}
function status(id) {
  return (
    availability.get(id) ?? ['missing', 'device', 'server', 'failed'][id % 4]
  )
}
function showStatus() {
  const state = status(current),
    [symbol, title] = states[state]
  const button = $('#save')
  button.title = title
  button.className = state
  button.innerHTML = icon(symbol)
}
$('#save').onclick = () => {
  const id = current,
    state = status(id)
  if (state === 'device' || state === 'loading') return notify(states[state][1])
  availability.set(id, 'loading')
  showStatus()
  setTimeout(() => {
    availability.set(id, 'device')
    if (current === id) showStatus()
  }, 1100)
}
const regions = [
  ['Трип-хоп', 160, 52],
  ['Постпанк', 277, 322],
  ['Синтвейв', 550, 134],
  ['Альтернативный рок', 1121, 48],
  ['Инди-фолк', 147, 590],
  ['Инди-поп', 692, 610],
  ['Поп', 1278, 373],
]
function notify(msg) {
  clearTimeout(timer)
  $('#toast').textContent = msg
  $('#toast').hidden = false
  timer = setTimeout(() => ($('#toast').hidden = true), 2200)
}
function visible() {
  const counts = {},
    result = new Set()
  for (const id of board) {
    if (id === null) continue
    const [, a, t] = data.get(id)
    if (
      ![a, t]
        .join(' ')
        .toLowerCase()
        .includes(search.value.trim().toLowerCase())
    )
      continue
    counts[a] = (counts[a] || 0) + 1
    if (counts[a] <= +$('#density').value) result.add(id)
  }
  return result
}
function transform() {
  const w = main.clientWidth,
    h = main.clientHeight
  scale = Math.min(w / 1400, Math.max(320, h - 132) / 680) * zoom
  if (mobile.matches)
    scale = Math.min(0.79, Math.max(0.47, (h - 104) / 900), w / 600) * zoom
  world.style.transform = `translate(${dx}px,${dy}px) scale(${scale})`
  $('#scale').textContent = Math.round(zoom * 100) + '%'
}
function center(id) {
  const [x, y] = nodes.get(id) || [700, 340]
  dx = (700 - x) * scale
  dy = (340 - y) * scale
  transform()
}
function resetView() {
  zoom = 1
  dx = dy = 0
  transform()
  if (innerWidth <= 760) center(current)
}
function candidates() {
  return board.filter(
    (id) =>
      id !== null && id !== current && !past.includes(id) && !dislikes.has(id),
  )
}
function render() {
  hint.hidden = true
  const shown = visible()
  nodes = new Map()
  const stretch =
    innerWidth <= 760
      ? 1
      : Math.min(
          1.65,
          Math.max(
            1,
            ((main.clientHeight - 132) * 1400) / (680 * main.clientWidth),
          ),
        )
  const mapY = (y) => 340 + (y - 340) * stretch
  let line = ''
  board.forEach((id, i) => {
    if (shown.has(id) || id === current || route.includes(id))
      nodes.set(
        id,
        mobile.matches
          ? [360 + slots[i][1], 1040 - slots[i][0]]
          : [slots[i][0], mapY(slots[i][1])],
      )
  })
  $('#empty').hidden = shown.size > 0
  let prev = current
  for (const id of route) {
    if (nodes.has(prev) && nodes.has(id)) {
      const [x, y] = nodes.get(prev),
        [u, v] = nodes.get(id)
      const cx = (x + u) / 2 + (v - y) * 0.17,
        cy = (y + v) / 2 - (u - x) * 0.17
      const angle = (Math.atan2(v - y, u - x) * 180) / Math.PI
      line += `<path d="M${x} ${y} Q${cx} ${cy} ${u} ${v}" stroke="#ff5862" stroke-width="3"/><path transform="translate(${(x + 2 * cx + u) / 4} ${(y + 2 * cy + v) / 4}) rotate(${angle})" d="M-4 -5L2 0L-4 5" stroke="#ff5862" stroke-width="3"/>`
    }
    prev = id
  }
  world.innerHTML =
    `<svg class="lines">${line}<path id="tail" stroke="#ff5862" stroke-width="3" stroke-dasharray="6 7"/></svg>` +
    regions
      .map(
        ([label, x, y]) =>
          `<span class="genre" style="left:${x}px;top:${mapY(y)}px">${label}</span>`,
      )
      .join('')
  for (const [id, [x, y]] of nodes) {
    const el = document.createElement('button'),
      active = id === current,
      n = route.indexOf(id) + 1
    const name = data.get(id)[1] + ' — ' + data.get(id)[2]
    el.dataset.id = id
    el.className = 'bubble ' + (active ? 'active' : n ? 'queued' : '')
    el.style.cssText = `left:${x}px;top:${y}px;background-image:url(${cover(id)})`
    el.ariaLabel = name
    if (active)
      el.innerHTML = `<div class="bars">${playing ? '<span></span><span></span><span></span>' : icon('play')}</div><div class="caption">${info(id)}</div>`
    if (n) el.innerHTML = '<b>' + n + '</b>'
    el.onpointerenter = (e) => {
      if (e.pointerType === 'touch' || active || drag) return
      const r = el.getBoundingClientRect()
      hint.textContent = name
      hint.hidden = false
      const half = hint.offsetWidth / 2 + 5
      hint.style.left =
        Math.max(
          half,
          Math.min(
            main.clientWidth - half,
            r.left - main.offsetLeft + r.width / 2,
          ),
        ) + 'px'
      hint.style.top = Math.max(48, r.top - main.offsetTop - 15) + 'px'
    }
    el.onpointerleave = () => (hint.hidden = true)
    el.onclick = () => {
      if (drawing) {
        if (active) return notify('Маршрут начинается с текущего трека')
        if (n) route.splice(n - 1, 1)
        else route.push(id)
        render()
      } else if (active) toggle()
      else start(id)
    }
    world.append(el)
  }
  $('#undo').disabled = $('#clear').disabled = !route.length
  $('#amount').textContent =
    $('#density').value === '6' ? 'Все' : $('#density').value
  $('#filter').classList.toggle('on', $('#density').value !== '6')
  $('#song').innerHTML = `<img alt="" src="${cover(current)}">${info(current)}`
  $('#list b').textContent = route.length
  updateRail()
  for (const [key, set] of Object.entries({
    like: likes,
    dislike: dislikes,
  }))
    $('#' + key).classList.toggle('on', set.has(current))
  showStatus()
  $('#play').title = playing ? 'Пауза' : 'Играть'
  $('#play').innerHTML = icon(playing ? 'pause' : 'play')
  $('#prev').disabled = !past.length
  timeline()
  if (!panel.hidden) showQueue()
}
function start(id, back = false) {
  if (!board.includes(id)) {
    const index = board.findIndex((t) => t !== current && !route.includes(t))
    if (index < 0) return notify('На карте нет свободного места')
    board[index] = id
  }
  if (!back) past.push(current)
  route = route.filter((t) => t !== id)
  current = id
  playing = true
  elapsed = 0
  render()
  const r = $('.active').getBoundingClientRect(),
    bounds = main.getBoundingClientRect()
  if (
    r.left < bounds.left ||
    r.right > bounds.right ||
    r.top < bounds.top ||
    r.bottom > bounds.bottom - (mobile.matches ? 128 : 60)
  )
    center(current)
}
function next() {
  start(
    route[0] ??
      candidates().find((id) => visible().has(id)) ??
      candidates()[0] ??
      board.find((id) => id !== null && id !== current) ??
      current,
  )
}
function toggle() {
  playing = !playing
  render()
}
function timeline() {
  const duration = current === 171 ? 243 : 180 + (current % 119)
  const time = (n) => Math.floor(n / 60) + ':' + String(n % 60).padStart(2, '0')
  $('#seek').max = duration
  $('#seek').value = elapsed
  $('#seek').style.setProperty('--pos', (elapsed / duration) * 100 + '%')
  $('time').textContent = time(elapsed)
  $('time:last-child').textContent = time(duration)
}
setInterval(() => {
  if (playing && !drag) {
    if (++elapsed >= +$('#seek').max) next()
    else timeline()
  }
}, 1000)
$('#seek').oninput = (e) => {
  elapsed = +e.target.value
  timeline()
}
$('#play').onclick = toggle
$('#prev').onclick = () => {
  route.unshift(current)
  start(past.pop(), true)
}
$('#next').onclick = next
for (const [key, set, msg] of [
  ['like', likes, 'Понравившиеся'],
  ['dislike', dislikes, 'Не нравится'],
]) {
  $('#' + key).onclick = () => {
    if (set.has(current)) set.delete(current)
    else {
      set.add(current)
      if (set === likes) dislikes.delete(current)
      if (set === dislikes) likes.delete(current)
    }
    notify(msg + (set.has(current) ? ' · добавлено' : ' · удалено'))
    render()
  }
}
// Mock recommendation pools. A slot keeps its coordinates across wave changes.
let wave = 'mix'
const waveButtons = document.querySelectorAll('[data-wave]')
const oldLikes = new Set(likes)
const unusual = new Set([
  2686, 2614, 3372, 2227, 3208, 2551, 2406, 2044, 1955, 1929, 1948, 1238, 2095,
  2747, 2019, 2659, 2020, 3390, 2662, 3071, 2502, 3032, 2838, 2571, 3156, 2467,
  2855, 2742, 2385, 2198, 3131, 2479, 2022, 1363, 2506, 3067, 2492, 3225, 2211,
  2554, 2734, 2952, 2829, 2804, 2863,
])
function recommended(id) {
  if (dislikes.has(id) || past.includes(id)) return false
  switch (wave) {
    case 'new':
      return !likes.has(id) && (!unusual.has(id) || ids.indexOf(id) < 32)
    case 'forgotten':
      return oldLikes.has(id) && likes.has(id)
    case 'venture':
      return unusual.has(id)
    default:
      return true
  }
}
function updateWave() {
  for (const button of waveButtons) {
    const chosen = button.dataset.wave === wave
    button.classList.toggle('chosen', chosen)
    button.setAttribute('aria-pressed', String(chosen))
  }
}
function refreshWave() {
  const fixed = new Set([current, ...route])
  const pool = ids.filter((id) => !fixed.has(id) && recommended(id))
  const before = new Set(board)
  const group = (i) => [9, 19, 24, 33, 42].find((end) => i % slots.length < end)
  // Prefer unseen recommendations near their original genre cluster.
  const open = board.map((id, i) => i).filter((i) => !fixed.has(board[i]))
  const pick = (items) => items[Math.floor(Math.random() * items.length)]
  for (const i of open) board[i] = null
  // Leave a few alternatives for another tap even in small mock pools.
  const count = Math.min(open.length, Math.ceil(pool.length * 0.84))
  for (let n = 0; n < count; n++) {
    const fresh = pool.filter((id) => !before.has(id))
    const id = pick(fresh.length ? fresh : pool)
    const home = group(ids.indexOf(id))
    const nearby = open.filter((i) => group(i) === home)
    const slot = pick(nearby.length ? nearby : open)
    board[slot] = id
    open.splice(open.indexOf(slot), 1)
    pool.splice(pool.indexOf(id), 1)
  }
  render()
}
for (const button of waveButtons)
  button.onclick = () => {
    wave = button.dataset.wave
    updateWave()
    refreshWave()
  }
$('#shuffle').onclick = () => {
  refreshWave()
  notify('Карта обновлена · маршрут сохранён')
}
$('#song').onclick = () => center(current)
$('#locate').onclick = () => {
  hide()
  resetView()
  center(current)
}
$('#focus').onclick = () => center(current)
$('#scale').onclick = resetView
function magnify(factor, x = 0, y = 0) {
  const old = zoom
  zoom = Math.max(0.55, Math.min(2.5, zoom * factor))
  dx = x + ((dx - x) * zoom) / old
  dy = y + ((dy - y) * zoom) / old
  transform()
}
$('#plus').onclick = () => magnify(1.2)
$('#minus').onclick = () => magnify(1 / 1.2)
main.onwheel = (e) => {
  if (e.target.closest('aside')) return
  e.preventDefault()
  magnify(
    Math.exp(-e.deltaY * 0.001),
    e.clientX - main.offsetLeft - main.clientWidth / 2,
    e.clientY - main.offsetTop - main.clientHeight / 2,
  )
}
let drag = null
function point(e) {
  const box = world.getBoundingClientRect()
  return [(e.clientX - box.left) / scale, (e.clientY - box.top) / scale]
}
// Test the whole segment so quick strokes still catch each cover in order.
function trace(to) {
  const [a, b] = drag.last,
    vx = to[0] - a,
    vy = to[1] - b
  const hits = []
  for (const [id, [x, y]] of nodes) {
    const t = Math.max(
      0,
      Math.min(1, ((x - a) * vx + (y - b) * vy) / (vx * vx + vy * vy || 1)),
    )
    if (Math.hypot(x - a - t * vx, y - b - t * vy) <= 42) hits.push([t, id])
  }
  hits.sort((a, b) => a[0] - b[0])
  let changed = false
  for (const [, id] of hits) {
    const end = route.at(-1) ?? current
    const previous = route.at(-2) ?? current
    if (route.length && drag.lastHit === end && id === previous) {
      route.pop()
      changed = true
    } else if (id !== current && !route.includes(id)) {
      route.push(id)
      changed = true
    }
    drag.lastHit = id
  }
  if (changed) render()
  const start = nodes.get(route.at(-1) ?? current)
  $('#tail').setAttribute('d', `M${start} L${to}`)
  drag.last = to
}
main.onpointerdown = (e) => {
  if (drag || e.button !== 0 || e.target.closest('header,aside,.tools,#empty'))
    return
  drag = {
    id: e.pointerId,
    x: e.clientX,
    y: e.clientY,
    dx,
    dy,
    last: point(e),
    lastHit: null,
    trace: drawing || !!e.target.closest('.bubble'),
    moved: false,
  }
}
main.onpointermove = (e) => {
  if (!drag || e.pointerId !== drag.id) return
  const x = e.clientX - drag.x,
    y = e.clientY - drag.y
  if (!drag.moved) {
    if (Math.hypot(x, y) < 6) return
    main.setPointerCapture(e.pointerId)
    drag.moved = true
    main.classList.toggle('tracing', drag.trace)
    hint.hidden = true
  }
  if (drag.trace) trace(point(e))
  else {
    dx = drag.dx + x
    dy = drag.dy + y
    transform()
  }
}
main.onpointerup =
  main.onpointercancel =
  main.onlostpointercapture =
    (e) => {
      if (
        !drag ||
        drag.id !== e.pointerId ||
        (e.type === 'lostpointercapture' && e.target !== main)
      )
        return
      if (e.type === 'pointerup' && drag.moved && drag.trace) trace(point(e))
      drag = null
      main.classList.remove('tracing')
      $('#tail').removeAttribute('d')
    }
main.oncontextmenu = (e) => {
  if (e.target.closest('.bubble')) e.preventDefault()
}
mobile.onchange = () => {
  closeRail()
  player(mobile.matches || desktopPlayer)
  resetView()
}
window.onresize = () => {
  render()
  resetView()
}
function draw() {
  drawing = !drawing
  main.classList.toggle('drawing', drawing)
  $('#draw').classList.toggle('on', drawing)
  $('#draw span').textContent = drawing ? 'Готово' : 'Маршрут'
  if (drawing)
    notify(
      'Ведите по кружкам, чтобы собрать маршрут. Вернитесь на предыдущий кружок, чтобы отменить шаг.',
    )
}
$('#draw').onclick = draw
$('#undo').onclick = () => {
  route.pop()
  render()
}
$('#clear').onclick = () => {
  route = []
  render()
}
function hide() {
  document.querySelectorAll('aside').forEach((el) => (el.hidden = true))
}
function openPanel(el) {
  const closed = el.hidden
  hide()
  el.hidden = !closed
}
$('#filter').onclick = () => openPanel($('#filters'))
$('#options').onclick = () => openPanel($('#more'))
$('#close').onclick = hide
function showQueue() {
  const entries = historyOpen ? past.slice().reverse() : route
  panel.innerHTML = `<h3>${historyOpen ? 'История' : 'Очередь'} · ${entries.length}<button title="Закрыть">${icon('x')}</button></h3>`
  $('#queue h3 button').onclick = hide
  if (!entries.length)
    panel.insertAdjacentHTML(
      'beforeend',
      historyOpen
        ? 'Ещё ничего не сыграло'
        : 'Зажмите кружок и проведите по другим трекам.',
    )
  entries.forEach((id, i) => {
    const row = document.createElement('button')
    row.className = 'row'
    row.innerHTML = `${i + 1}<img src="${cover(id)}" alt="">${info(id)}${historyOpen ? '' : '<em>' + icon('x') + '</em>'}`
    row.onclick = (e) => {
      if (e.target.closest('em')) {
        route.splice(i, 1)
        render()
      } else {
        hide()
        start(id)
      }
    }
    panel.append(row)
  })
}
$('#list').onclick = () => {
  historyOpen = false
  openPanel(panel)
  showQueue()
}
$('#history').onclick = () => {
  historyOpen = true
  openPanel(panel)
  showQueue()
}
document.addEventListener('pointerdown', (e) => {
  if (!e.target.closest('aside,#filter,#list,#options,#upNext,#past,#library'))
    hide()
})
function filter() {
  render()
  const match = [...visible()].find((id) => nodes.has(id))
  if (match !== undefined && (search.value || innerWidth <= 760)) center(match)
  else resetView()
}
search.oninput = filter
$('#filters').oninput = filter
$('#reset').onclick = $('#restore').onclick = () => {
  $('#density').value = 6
  search.value = ''
  filter()
  hide()
}
document.onkeydown = (e) => {
  if (e.key === 'Escape') {
    hide()
    if (drawing) draw()
    closeRail()
    search.blur()
  }
  if (e.target === search) {
    if (e.key === 'Enter' && visible().size) {
      start([...visible()][0])
      closeRail()
      search.blur()
      center(current)
    }
    return
  }
  if (
    e.key === '/' ||
    ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')
  ) {
    openRail()
    e.preventDefault()
    search.focus()
  }
  if (e.code === 'Space' && e.target === document.body) {
    e.preventDefault()
    toggle()
  }
}
function openRail() {
  if (innerWidth > 760) return
  $('#rail').classList.add('open')
  $('#veil').hidden = false
}
function closeRail() {
  $('#rail').classList.remove('open')
  $('#veil').hidden = true
}
$('#menu').onclick = openRail
$('#veil').onclick = $('#dismiss').onclick = closeRail
function player(show) {
  closeRail()
  $('footer').hidden = !show
  $('.mini').hidden = show
  if (!mobile.matches) desktopPlayer = show
  render()
  transform()
}
$('#listen').onclick = $('#expand').onclick = () => player(true)
$('#collapse').onclick = () => player(false)

$('#miniPlay').onclick = toggle
$('#mapHome').onclick = () => {
  closeRail()
  resetView()
}
$('#past').onclick = () => {
  closeRail()
  $('#history').click()
}
$('#upNext').onclick = () => {
  closeRail()
  $('#list').click()
}
function collection(favorites) {
  closeRail()
  const list = $('#collection')
  openPanel(list)
  list.innerHTML =
    '<h3>' +
    (favorites ? 'Любимые' : 'Медиатека') +
    '<button title="Закрыть">' +
    icon('x') +
    '</button></h3>'
  $('#collection h3 button').onclick = hide
  for (const id of favorites
    ? likes
    : ids.filter(
        (id) => likes.has(id) || past.includes(id) || status(id) === 'device',
      )) {
    const item = document.createElement('button')
    item.className = 'row'
    item.innerHTML = `<img src="${cover(id)}" alt="">${info(id)}`
    item.onclick = () => {
      hide()
      start(id)
      center(id)
    }
    list.append(item)
  }
}
$('#library').onclick = () => collection(false)
$('#favorites').onclick = () => collection(true)
function updateRail() {
  $('#favorites small').textContent = likes.size
  $('#upNext small').textContent = route.length
  $('#expand').innerHTML =
    `<img src="${cover(current)}" alt="">${info(current)}`
  $('#miniPlay').innerHTML = icon(playing ? 'pause' : 'play')
  $('#miniPlay').title = playing ? 'Пауза' : 'Играть'
  const recent = $('#recents')
  recent.replaceChildren()
  for (const id of [...new Set([...past].reverse())].slice(0, 4)) {
    const row = document.createElement('button')
    row.innerHTML = `<img src="${cover(id)}" alt="">${data.get(id)[2]}`
    row.onclick = () => {
      closeRail()
      start(id)
    }
    recent.append(row)
  }
}
for (const tab of ['recent', 'pinned']) {
  $('#' + tab).onclick = () => {
    $('#pins').hidden = tab === 'recent'
    $('#recents').hidden = tab === 'pinned'
    $('#recent').classList.toggle('chosen', tab === 'recent')
    $('#pinned').classList.toggle('chosen', tab === 'pinned')
  }
}
updateWave()
player(mobile.matches)
resetView()
