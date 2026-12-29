const $ = (s) => document.querySelector(s)
const view =
  ['frame', 'signal', 'vinyl'][new URLSearchParams(location.search).get('view') - 1] || 'frame'
document.body.className = view
const tracks = [
  ['Kerala', 'Bonobo', 237, 'Migration'],
  ['Angel Echoes', 'Four Tet', 240, 'There Is Love in You'],
  ['A Walk', 'Tycho', 316, 'Dive'],
  ['Open Eye Signal', 'Jon Hopkins', 482, 'Immunity'],
  ['Looped', 'Kiasmos', 360, 'Kiasmos'],
  ['Two Thousand and Seventeen', 'Four Tet', 252, 'New Energy'],
  ['Rosewood', 'Bonobo', 242, 'Fragments'],
  ['Loud Places', 'Jamie xx', 283, 'In Colour'],
  ['Archangel', 'Burial', 240, 'Untrue'],
]
const modes = ['Моя волна', 'Открытия', 'Забытое', 'Эксперимент']
const navItems = [
  ['audio-lines', 'Слушать'],
  ['compass', 'Находки'],
  ['library', 'Коллекция'],
  ['chart-no-axes-column', 'Аналитика'],
]
const liked = new Set([2, 6])
const lists = ['Любимое', 'В дороге', 'После полуночи', 'Для работы']
let current = 0,
  seconds = 86,
  playing = true,
  mode = 0,
  source = 'Вся коллекция',
  historyIds = [],
  tab = 'Дальше',
  order = tracks.map((_, i) => i)
const time = (n) => Math.floor(n / 60) + ':' + String(Math.floor(n % 60)).padStart(2, '0')
const num = (i) => String(i).padStart(2, '0')
const icon = (name) =>
  `<svg class="i ${name}" aria-hidden="true" viewBox="0 0 24 24">${icons[name]}</svg>`
const btn = (action, name, label, cls = '', text = '') =>
  `<button class="${cls}" data-action="${action}" title="${label}" aria-label="${label}">${name ? icon(name) : ''}${text}</button>`
const cover = (id, cls = '') =>
  `<span class="cover ${cls}" style="--cx:${(id % 3) * 50}%;--cy:${Math.floor(id / 3) * 50}%"></span>`
const logo = `<div class="logo"><svg viewBox="0 0 46 36" aria-hidden="true"><g fill="currentColor" transform="skewX(-16)"><rect x="8" y="12" width="9" height="21" rx="4.5"/><rect x="19" y="3" width="9" height="30" rx="4.5"/><rect x="30" y="3" width="9" height="21" rx="4.5"/></g></svg>Фаза</div>`
const tools =
  btn('Поиск', 'search', 'Поиск') +
  btn('Добавить музыку', 'plus', 'Добавить музыку') +
  btn('Настройки', 'settings', 'Настройки')
const nav = `<nav>${navItems.map(([ic, n], i) => btn(n, ic, n, i ? '' : 'selected', `<span>${n}</span>`)).join('')}</nav>`
function header() {
  return `<header>${logo}${nav}<div class="tools">${tools}</div></header>`
}
function sidebar() {
  return `<aside>${logo}${btn('Поиск', 'search', 'Поиск', 'searchbar', 'Поиск <kbd>⌘ K</kbd>')}${nav}
 <div class="playlist"><div class="muted">Плейлисты ${btn('Добавить музыку', 'plus', 'Добавить музыку')}</div>
 ${lists.map((l, i) => btn(l, i ? 'list-music' : 'heart', l, '', l)).join('')}</div>
 <div class="bottom">${btn('Добавить музыку', 'plus', 'Добавить музыку', '', 'Добавить музыку')}${btn('Настройки', 'settings', 'Настройки', '', 'Настройки')}</div></aside>`
}
function station() {
  return `<div class="station">${btn('Режим волны', '', 'Режим волны', 'mode', modes[mode] + icon('chevron-down'))}
 ${btn('Настроить волну', 'sliders-horizontal', 'Настроить волну', 'tune')}</div>`
}
function like(id) {
  return btn(
    'like:' + id,
    'heart',
    liked.has(id) ? 'Убрать лайк' : 'Нравится',
    liked.has(id) ? 'liked' : '',
  )
}
function controls() {
  return `<div class="controls">${btn('less', 'circle-minus', 'Меньше такого')}
 ${btn('prev', 'skip-back', 'Предыдущий', 'solid')}${btn('toggle', playing ? 'pause' : 'play', playing ? 'Пауза' : 'Играть', 'solid main')}
 ${btn('next', 'skip-forward', 'Следующий', 'solid')}${like(current)}</div>`
}
const nextIds = () => {
  const p = order.indexOf(current)
  return order.slice(p + 1).concat(order.slice(0, p))
}
function row(id, i, compact = false) {
  const [song, artist, duration, album] = tracks[id]
  return `<div class="row">
 <button class="pick" data-action="pick:${id}"><span class="number">${num(i + 1)}</span>${cover(id)}<span class="track"><b>${song}</b><small>${artist}</small></span></button>
 ${compact ? '' : `<span class="album">${album}</span><time>${time(duration)}</time>${like(id)}${btn('more:' + id, 'ellipsis', 'Ещё')}`}</div>`
}
function queue() {
  return `<div class="queue"><div class="qhead">${btn('Дальше', '', 'Дальше', tab === 'Дальше' ? 'on' : '', 'Дальше')}${btn('История', '', 'История', tab === 'История' ? 'on' : '', 'История')}${btn('Очередь', 'list-music', 'Вся очередь', 'all')}</div>
 ${(tab === 'Дальше' ? nextIds() : historyIds.concat([7, 6, 8, 3])).map((id, i) => row(id, i)).join('')}</div>`
}
function seek() {
  return `<div class="seek"><div class="bar"><div class="ruler"></div><div class="cursor"></div><input type="range" min="0" max="${tracks[current][2]}" value="${seconds}" aria-label="Перемотка"></div>
 <div class="times"><time class="position">${time(seconds)}</time><time>${time(tracks[current][2])}</time></div></div>`
}
function now() {
  const [title, artist] = tracks[current]
  return `<div class="now" style="--length:${title.length}"><h1>${title}</h1><p>${artist}</p></div>`
}
function frame() {
  return `${header()}<div class="portrait">${cover(current)}</div>
 <main><article>${station()}${now()}${seek()}${controls()}</article></main>
 <footer><div class="qhead">Дальше${btn('Очередь', '', 'Вся очередь', 'all', 'Вся очередь' + icon('arrow-right'))}</div>
 <div class="strip">${nextIds()
   .slice(0, 4)
   .map((id, i) => row(id, i, true))
   .join('')}</div></footer>`
}
function signal() {
  return `${sidebar()}<main><div class="bread"><span>Слушать</span> <em>/</em>${station()}${btn('Поиск', 'search', 'Поиск', 'mobile')}</div>
 <article><div class="meta">${cover(current)}${now()}<div class="readout"></div></div>
 ${seek()}${controls()}${queue()}</article></main>`
}
function vinyl() {
  const [, artist, , album] = tracks[current]
  return `${header()}<main><section class="deck">
 <div class="decktop">${station()}<span>А &nbsp; / &nbsp; ${num(current + 1)}</span></div>
 <div class="record"><div class="grooves"></div><div class="label"><strong>Фаза</strong><div class="hole"></div><b>${artist}</b><small>${album}</small></div></div>
 <div class="caption"><span>33 ⅓ &nbsp; ОБ/МИН</span><div class="barcode"></div><span>СТЕРЕО</span></div>
 </section><article>${now()}${seek()}${controls()}${queue()}</article></main>`
}
function draw() {
  $('#app').innerHTML = { frame, signal, vinyl }[view]()
  document.title = 'Фаза · ' + tracks[current][0] + ' — ' + tracks[current][1]
  waveform()
  update()
}

// A deterministic placeholder waveform for the silent player.
function waveform() {
  if (view === 'vinyl') return
  const big = view === 'signal'
  const width = $('.bar').clientWidth
  const count = Math.floor(width / (big ? 5 : 3.4))
  let seed = current + 71
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  let bars = ''
  for (let i = 0; i < count; i++) {
    const x = i / count
    const amp = (0.26 + 0.74 * Math.sin(x * 19 + 1) ** 2) * (0.52 + 0.48 * Math.cos(45 * x + 2) ** 2)
    const beat = Math.abs(Math.sin(49 * x + current)) ** 12
    const top = big
      ? 4 + amp * (21 * random() + beat * (35 + 50 * random()))
      : 6 + amp * (18 + 80 * random())
    const bottom = big ? 5 + amp * (15 + 45 * random()) : top * 0.77
    bars += `<i style="height:${(top + bottom) / 2}%;top:${50 - top / 2}%"></i>`
  }
  $('.ruler').innerHTML = bars
}
function dotTime(t) {
  const digits = [
    '7555557',
    '2622227',
    '7117447',
    '7117117',
    '5557111',
    '7447117',
    '7447557',
    '7111222',
    '7557557',
    '7557117',
    '0020020',
  ]
  let dots = ''
  for (const [i, d] of [...t].entries()) {
    const rows = digits[d === ':' ? 10 : Number(d)]
    for (let y = 0; y < 7; y++)
      for (let x = 0; x < 3; x++) {
        if (rows[y] & (4 >> x)) dots += `<circle cx="${i * 5 + x + 0.5}" cy="${y + 0.5}" r=".386"/>`
      }
  }
  return `<svg viewBox="0 0 18 7" role="img" aria-label="${t}" fill="currentColor">${dots}</svg>`
}
function update() {
  const total = tracks[current][2]
  const t = time(seconds)
  $('.seek').style.setProperty('--p', (seconds / total) * 100 + '%')
  $('.position').textContent = t
  $('.bar input').value = seconds
  if (view === 'signal') $('.readout').innerHTML = dotTime(t) + '<span> / ' + time(total) + '</span>'
}
const dialog = $('dialog')
function popup(title, html) {
  dialog.querySelector('section').innerHTML = `<h2>${title}</h2>` + html
  dialog.showModal()
  dialog.scrollTop = 0
}
function choices(action, items, selected) {
  return items
    .map((item, i) =>
      btn(action + ':' + i, '', item, 'choice', item + (item === selected ? icon('check') : '')),
    )
    .join('')
}
function rows(ids) {
  return ids.map((id, i) => row(id, i, true)).join('') || '<p>Здесь пока пусто</p>'
}
function pick(id) {
  historyIds.unshift(current)
  current = id
  seconds = 0
  playing = true
  draw()
}
function action(a) {
  const [name, idx] = a.split(':')
  const id = Number(idx)
  if (name === 'like') {
    if (liked.has(id)) liked.delete(id)
    else liked.add(id)
    draw()
    return
  }
  dialog.close()
  switch (name) {
    case 'toggle':
      playing = !playing
      $('.controls .main').outerHTML = btn(
        'toggle',
        playing ? 'pause' : 'play',
        playing ? 'Пауза' : 'Играть',
        'solid main',
      )
      return
    case 'pick':
      return pick(id)
    case 'prev': {
      const previous = historyIds.shift() ?? nextIds().at(-1)
      current = previous
      seconds = 0
      playing = true
      break
    }
    case 'next':
    case 'less':
      return pick(nextIds()[0])
    case 'История':
    case 'Дальше':
      tab = name
      break
    case 'Слушать':
      window.scrollTo(0, 0)
      return
    case 'Очередь':
      return popup(name, rows(nextIds()))
    case 'more':
      return popup(
        tracks[id][0],
        btn('pick:' + id, 'play', 'Слушать', 'choice', 'Слушать') +
          btn(
            'favorite:' + id,
            'heart',
            'Любимое',
            'choice',
            liked.has(id) ? 'Убрать из любимого' : 'В любимое',
          ),
      )
    case 'favorite':
      return action('like:' + idx)
    case 'Режим волны':
      return popup(name, choices('mode', modes, modes[mode]))
    case 'mode':
      mode = id
      order = [
        [0, 1, 2, 3, 4, 5, 6, 7, 8],
        [0, 8, 7, 6, 1, 3, 2, 4, 5],
        [0, 4, 6, 2, 3, 8, 7, 1, 5],
        [0, 3, 7, 2, 8, 5, 1, 6, 4],
      ][id]
      break
    case 'Настройки':
    case 'Настроить волну':
      return popup(
        'Настроить волну',
        choices('mode', modes, modes[mode]) +
          '<h3>Источник</h3>' +
          choices('src', ['Вся коллекция', ...lists], source),
      )
    case 'src':
      source = ['Вся коллекция', ...lists][id]
      return popup(source, rows([order, [...liked], [2, 5, 4], [8, 7, 3], [1, 4, 6]][id]))
    case 'Коллекция':
      return popup(name, rows(order))
    case 'Находки':
      return popup(name, rows(nextIds().filter((i) => !liked.has(i))))
    case 'Аналитика':
      return popup(
        'За эту сессию',
        `<p>Включено треков · ${historyIds.length + 1}</p><p>В любимом · ${liked.size}</p>`,
      )
    case 'Поиск':
      popup(
        name,
        '<input type="search" placeholder="Трек или исполнитель" aria-label="Поиск"><div class="results">' +
          rows(order) +
          '</div>',
      )
      $('dialog input').focus()
      return
    case 'Добавить музыку':
      return popup(
        name,
        '<p>В этом макете используется демонстрационная коллекция. Импорт доступен в приложении «Фаза».</p>',
      )
    default:
      if (lists.includes(name)) action('src:' + (lists.indexOf(name) + 1))
      return
  }
  draw()
}
document.addEventListener('click', (e) => {
  const button = e.target.closest('[data-action]')
  if (button) action(button.dataset.action)
  if (e.target === dialog) dialog.close()
})
document.addEventListener('input', (e) => {
  if (e.target.type === 'range') {
    seconds = Number(e.target.value)
    update()
  }
  if (e.target.type === 'search')
    $('.results').innerHTML = rows(
      order.filter((id) =>
        tracks[id].slice(0, 2).join(' ').toLowerCase().includes(e.target.value.toLowerCase()),
      ),
    )
})
window.addEventListener('keydown', (e) => {
  if (e.target.tagName === 'INPUT') return
  if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
    e.preventDefault()
    action('Поиск')
  }
  if (e.code === 'Space' && !dialog.open && e.target.tagName !== 'BUTTON') {
    e.preventDefault()
    action('toggle')
  }
})
window.addEventListener('resize', waveform)
draw()
setInterval(() => {
  if (playing && !dialog.open && !document.hidden) {
    if (++seconds >= tracks[current][2]) action('next')
    else update()
  }
}, 1000)
