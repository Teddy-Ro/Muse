// Independent, silent demonstrations of three views of the same session.
const tracks = [
  ['Faidherbe Square', 'ProleteR', 'Curses From Past Times', 207, 'square'],
  ['Do Your Worst', 'Rival Sons', 'Feral Roots', 210, 'roots'],
  ['Comfortably Numb', 'Pink Floyd', 'The Wall', 361, 'blank'],
  ['Pure Morning', 'Placebo', 'Without You I’m Nothing', 238, 'blank'],
  ['I Need Your Love', 'Calvin Harris feat. Ellie Goulding', 'Halcyon', 90, 'love'],
  ['Open Eye Signal', 'Jon Hopkins', 'Immunity', 482, 3],
  ['A Walk', 'Tycho', 'Dive', 316, 2],
  ['Kerala', 'Bonobo', 'Migration', 237, 0],
  ['Angel Echoes', 'Four Tet', 'There Is Love in You', 240, 1],
  ['Looped', 'Kiasmos', 'Kiasmos', 360, 4],
  ['Two Thousand and Seventeen', 'Four Tet', 'New Energy', 252, 5],
  ['Loud Places', 'Jamie xx', 'In Colour', 283, 7],
  ['Archangel', 'Burial', 'Untrue', 240, 8],
].map(([title, artist, album, duration, art], id) => ({ id, title, artist, album, duration, art }))
const all = tracks.map((t) => t.id)
const modes = [
  ['Flow', 'Favorites and fresh picks tuned to your taste', 'audio-lines', [7, 6, 10, 2, 9, 1]],
  ['Discover', 'Unfamiliar music close to your taste', 'compass', [11, 3, 9, 5, 12, 10, 1]],
  ['Forgotten', 'Older likes you haven’t heard in a while', 'history', [6, 4, 8, 2, 9, 3]],
  ['Explore', 'Step beyond your usual artists, eras and genres', 'orbit', [0, 1, 2, 3, 4]],
]
const pages = {
  listen: ['Listen', 'audio-lines'],
  flow: ['Flow', 'compass'],
  library: ['Library', 'library'],
  history: ['History', 'history'],
  search: ['Search', 'search'],
}
const shuffleIcon =
  '<path d="m18 14 4 4-4 4M18 2l4 4-4 4M2 18h2q2 0 3.3-1.7l5.4-8.6Q14 6 16 6h6M2 6h2q2 0 4 3m5 7q1 2 3 2h6"/>'
const icon = (name) =>
  `<svg class="icon ${name}" aria-hidden="true" viewBox="0 0 24 24">${name === 'shuffle' ? shuffleIcon : icons[name]}</svg>`
const button = (action, name, label, cls = 'ico') =>
  `<button class="${cls}" data-action="${action}" aria-label="${label}">${icon(name)}</button>`
const cover = (art) =>
  typeof art === 'string'
    ? `<span class="cover ${art}"></span>`
    : `<span class="cover" style="--x:${(art % 3) * 50}%;--y:${Math.floor(art / 3) * 50}%"></span>`
const meta = (title, subtitle) => `<span class="meta"><b>${title}</b><small>${subtitle}</small></span>`
const time = (s) => Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0')
const heading = (title, action = '') => `<header><h1>${title}</h1>${action}</header>`
const section = (title) => `<div class="kicker">${title}</div>`
const option = (action, name, title, sub = '', check = false) =>
  `<button class="option" data-action="${action}">${icon(name)}${meta(title, sub)}${check ? icon('check') : ''}</button>`
const empty = (message) => `<p class="empty">${message}</p>`
const divider = (name) => `<div class="divider">${icon('radio')}From: ${name}</div>`
const input = (placeholder) =>
  `<label class="filter-field">${icon('search')}<input type="search" placeholder="${placeholder}" aria-label="${placeholder}"></label>`

function waveform(id) {
  const bars = Array.from({ length: 92 }, (_, i) => {
    const x = i + 5 * id
    const h =
      4 + Math.abs(Math.sin(x * 0.18) * 22 + Math.cos(x * 0.51) * 13) * (0.53 + 0.6 * Math.sin(x * 19) ** 2)
    return `<rect x="${i * 4}" y="${24 - h / 2}" width="2.4" height="${h}" rx="1.2"/>`
  }).join('')
  const mask = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 368 48" preserveAspectRatio="none">${bars}</svg>`
  return `<span class="wave" style="--wave:url('data:image/svg+xml,${encodeURIComponent(mask)}')"></span>`
}

function mount(phone, start) {
  phone.append(document.querySelector('template').content.cloneNode(true))
  const $ = (selector) => phone.querySelector(selector)
  const screen = $('.screen'),
    view = $('.scroll'),
    footer = $('footer'),
    overlay = $('.overlay')
  const lists = [
    { name: 'Favorites', art: 3, ids: [6, 7, 4, 8, 10, 11] },
    { name: 'В ноль', art: 'square', ids: [0, 1, 2, 3, 4] },
    { name: 'After midnight', art: 5, ids: [10, 12, 5, 8, 9] },
    { name: 'On the road', art: 2, ids: [9, 6, 0, 8, 10, 11] },
  ]
  let page = start,
    tab = 1,
    mode = 3,
    source = 1,
    query = '',
    likedOnly = false
  let queue = all.map((id) => ({ id, from: id < 5 ? 'Explore' : 'Flow' }))
  let index = 0,
    history = [7, 6, 5, 8, 12, 9],
    elapsed = 1,
    playing = false
  let toastTimer,
    activeSheet = '',
    selected = 0,
    compact = false
  const current = () => tracks[queue[index].id]
  const liked = (id) => lists[0].ids.includes(id)
  const likeButton = (id) =>
    button(
      'like:' + id,
      'heart',
      liked(id) ? 'Remove from Favorites' : 'Add to Favorites',
      liked(id) ? 'ico liked' : 'ico',
    )
  const playButton = (style) =>
    button('toggle', playing ? 'pause' : 'play', playing ? 'Pause' : 'Play', style)
  const sourceName = () => lists[source]?.name ?? 'Entire library'
  const settings = button('settings', 'settings', 'Settings')

  function row(id, position = -1) {
    const t = tracks[id],
      inQueue = position >= 0,
      now = inQueue && position === index
    return `<div class="row ${now ? 'current' : ''}">
      <button class="row-main" data-action="${inQueue ? 'jump:' + position : 'play:' + id}">
        ${inQueue ? `<span class="number">${String(position + 1).padStart(2, '0')}</span>` : ''}
        ${cover(t.art)}${meta(t.title, t.artist)}
      </button>
      <span class="duration">${time(t.duration)}</span>
      ${likeButton(id)}${button('more:' + id, 'ellipsis', 'More')}
    </div>`
  }
  const rows = (ids) => ids.map((id) => row(id)).join('') || empty('No tracks here yet')

  function listen() {
    const t = current(),
      next = tracks[queue[(index + 1) % queue.length].id]
    return `<div class="art">${cover(t.art)}</div>
      <div class="bar">
        <div class="brand"><img src="../../static/mark.svg" alt="">Muse</div>
        <div class="actions">${button('search', 'search', 'Search')}${settings}</div>
      </div>
      <div class="spacer"></div>
      <div class="now">
        <div class="station">
          <button data-action="modes">${modes[mode][0]}${icon('chevron-down')}</button>
          <button data-action="sources">${sourceName()}</button>
          ${button('flow', 'sliders-horizontal', 'Tune Flow')}
        </div>
        <div class="title">
          <h1 style="--size:${t.title.length < 11 ? 40 : t.title.length < 18 ? 33 : 26}px">${t.title}</h1>
          <p>${t.artist}</p>
        </div>
        <div class="seek">${waveform(t.id)}<span class="needle"></span>
          <input type="range" min="0" max="${t.duration}" value="${elapsed}" aria-label="Seek">
        </div>
        <div class="times"><time>${time(elapsed)}</time><time>${time(t.duration)}</time></div>
        <div class="transport">
          ${button('less', 'heart-off', 'Less like this')}
          ${button('prev', 'skip-back', 'Previous', 'skip')}
          ${playButton('big')}
          ${button('next', 'skip-forward', 'Next', 'skip')}
          ${likeButton(t.id)}
        </div>
        <div class="queue-head">
          <button data-action="queue">Queue ${icon('chevron-right')}</button>
          ${button('shuffle', 'shuffle', 'Shuffle queue')}
          ${button('more:' + t.id, 'ellipsis', 'More')}
        </div>
        <button class="up-next" data-action="queue">${cover(next.art)}${meta(next.title, next.artist)}<span class="duration">${time(next.duration)}</span>${icon('list-music')}</button>
      </div>`
  }

  function queuePage() {
    return (
      heading('Queue', button('listen', 'chevron-down', 'Back to Listen')) +
      `<div class="q-actions"><button data-action="shuffle">${icon('shuffle')}Shuffle</button>
       <button data-action="locate">${icon('audio-lines')}To current</button></div>` +
      queue.map(({ id, from }, i) => (queue[i - 1]?.from !== from ? divider(from) : '') + row(id, i)).join('')
    )
  }

  function flow() {
    return (
      heading('Tune Flow', settings) +
      section('Flow mode') +
      modes.map(([name, desc, ic], i) => option('mode:' + i, ic, name, desc, i === mode)).join('') +
      section('Seed source') +
      option('sources', 'radio', sourceName(), 'Choose a playlist or the entire library') +
      `<button class="primary" data-action="start">${icon('play')}Start ${modes[mode][0]}</button>`
    )
  }

  function library() {
    const tabs = ['Playlists', 'Albums', 'Artists', 'Tracks']
    return (
      heading('Library', button('new', 'plus', 'New playlist')) +
      `<div class="tabs">${tabs.map((label, i) => `<button data-action="tab:${i}" aria-pressed="${tab === i}">${label}</button>`).join('')}</div>
      <div class="filters">${input('Filter library')}${button('liked', 'heart', 'Filter by likes', likedOnly ? 'ico liked' : 'ico')}</div>
      <div class="results">${results()}</div>`
    )
  }

  function results() {
    const matches = (text) => text.toLowerCase().includes(query.trim().toLowerCase())
    const ids = all.filter(
      (i) =>
        (page === 'search' || !likedOnly || liked(i)) &&
        matches([tracks[i].title, tracks[i].artist, tracks[i].album].join(' ')),
    )
    if (page === 'search')
      return query ? (ids.length ? rows(ids) : empty('No results')) : section('Recent') + rows(history)
    if (tab === 3) return rows(ids)
    const tile = (action, art, title, subtitle) =>
      `<button class="tile" data-action="${action}">${cover(art)}${meta(title, subtitle)}</button>`
    let cards
    if (tab === 0) {
      cards = lists
        .map((list, i) =>
          matches(list.name) && (!likedOnly || list.ids.some(liked))
            ? tile('list:' + i, list.art, list.name, list.ids.length + ' tracks')
            : '',
        )
        .join('')
    } else {
      const order = [5, 6, 7, 8, 9, 10, 11, 12, 0, 1, 2, 3, 4].filter((i) => ids.includes(i))
      if (tab === 2) {
        const artists = [...new Set(order.map((i) => tracks[i].artist))]
        return (
          artists
            .map((artist) => option('artist:' + tracks.findIndex((t) => t.artist === artist), 'mic', artist))
            .join('') || empty('No artists')
        )
      }
      cards = order.map((i) => tile('album:' + i, tracks[i].art, tracks[i].album, tracks[i].artist)).join('')
    }
    return cards ? `<div class="grid">${cards}</div>` : empty('No results')
  }

  function dock() {
    const t = current()
    const mini = `<div class="mini">
      <button class="mini-main" data-action="listen">${cover(t.art)}${meta(t.title, t.artist)}</button>
      ${playButton('ico')}${button('next', 'skip-forward', 'Next')}
      <span class="progress"></span>
    </div>`
    return (
      (page === 'listen' ? '' : mini) +
      `<nav>${Object.entries(pages)
        .map(
          ([id, [title, name]]) =>
            `<button data-action="${id}" aria-pressed="${page === id || (page === 'queue' && id === 'listen')}">${icon(name)}${title}</button>`,
        )
        .join('')}</nav>`
    )
  }

  function render() {
    const scroll = view.scrollTop
    view.className = 'scroll ' + page
    if (page === 'listen') view.innerHTML = listen()
    if (page === 'queue') view.innerHTML = queuePage()
    if (page === 'flow') view.innerHTML = flow()
    if (page === 'library') view.innerHTML = library()
    if (page === 'history') view.innerHTML = heading('History') + divider('Recently played') + rows(history)
    if (page === 'search')
      view.innerHTML =
        heading('Search') + input('Track, album or artist') + `<div class="results">${results()}</div>`
    if ($('.filter-field input')) $('.filter-field input').value = query
    footer.innerHTML = dock()
    view.scrollTop = scroll
    updateTime()
  }

  function show(message) {
    clearTimeout(toastTimer)
    $('output').textContent = message
    toastTimer = setTimeout(() => ($('output').textContent = ''), 1600)
  }
  function close() {
    activeSheet = ''
    overlay.hidden = true
    overlay.replaceChildren()
    view.inert = footer.inert = false
  }
  function sheet(action, id = selected) {
    activeSheet = action
    selected = id
    const t = tracks[id]
    let title, content
    switch (action) {
      case 'settings':
        title = 'Settings'
        content =
          option('flow', 'sliders-horizontal', 'Flow settings') +
          option('density', 'list', 'Compact track lists', 'Fit more tracks in the queue', compact)
        break
      case 'modes':
        title = 'Flow mode'
        content = modes.map(([name, desc, ic], i) => option('mode:' + i, ic, name, desc, i === mode)).join('')
        break
      case 'sources':
        title = 'Seed source'
        content =
          option('source:-1', 'library', 'Entire library', '', source === -1) +
          lists
            .map((l, i) => option('source:' + i, i ? 'list-music' : 'heart', l.name, '', i === source))
            .join('')
        break
      case 'more':
        title = t.title
        content =
          option('like:' + id, 'heart', liked(id) ? 'Remove from Favorites' : 'Add to Favorites') +
          option('add:' + id, 'list-plus', 'Add to playlist') +
          (id === current().id ? '' : option('after:' + id, 'list-end', 'Play next')) +
          option('album:' + id, 'layers', t.album, t.artist)
        break
      case 'add':
        title = 'Add to playlist'
        content = lists
          .map((l, i) => option('save:' + i, 'list-music', l.name, '', l.ids.includes(id)))
          .join('')
        break
      case 'new':
        title = 'New playlist'
        content =
          '<form><input class="new-name" placeholder="Playlist name" maxlength="36" required aria-label="Playlist name"><button class="primary">Create playlist</button></form>'
        break
      case 'list':
        title = lists[id].name
        content = rows(lists[id].ids)
        break
      case 'album':
        title = t.album
        content = rows(all.filter((i) => tracks[i].album === t.album))
        break
      case 'artist':
        title = t.artist
        content = rows(all.filter((i) => tracks[i].artist === t.artist))
        break
    }
    overlay.innerHTML = `<section class="sheet" role="dialog" aria-modal="true">
      <span class="handle"></span><header><h2>${title}</h2>${button('close', 'x', 'Close')}</header>${content}</section>`
    overlay.hidden = false
    view.inert = footer.inert = true
    ;($('.new-name') || $('.sheet button')).focus({ preventScroll: true })
  }

  function go(target) {
    close()
    query = ''
    page = target
    render()
    view.scrollTop = 0
    if (page === 'search') $('.filter-field input').focus()
    if (page === 'queue' && index > 4) locate()
  }
  function locate() {
    view.scrollTop = Math.max(0, $('.current').offsetTop - 160)
  }
  function playAt(i) {
    history = [current().id, ...history.filter((id) => id !== current().id)]
    index = (i + queue.length) % queue.length
    playing = true
    elapsed = 0
    render()
    if (page === 'queue') locate()
  }
  function launch() {
    const seed = lists[source]?.ids || []
    const ids = [...new Set([...modes[mode][3], ...seed, ...all])]
    queue = ids.map((id) => ({ id, from: modes[mode][0] }))
    index = elapsed = 0
    playing = true
    go('listen')
  }
  function shuffle() {
    for (let i = queue.length - 1; i > index + 1; i--) {
      const j = index + 1 + Math.floor(Math.random() * (i - index))
      ;[queue[i], queue[j]] = [queue[j], queue[i]]
    }
    show(queue.length - index > 2 ? 'Upcoming tracks shuffled' : 'Not enough tracks to shuffle')
  }
  phone.addEventListener('click', (e) => {
    if (e.target === overlay) return close()
    const action = e.target.closest('[data-action]')?.dataset.action
    if (!action) return
    const [key, value] = action.split(':'),
      id = Number(value)
    if (key in pages || key === 'queue') return go(key)
    if (['settings', 'sources', 'modes', 'new', 'add', 'list', 'album', 'artist', 'more'].includes(key))
      return sheet(key, value === undefined ? 0 : id)
    switch (key) {
      case 'close':
        return close()
      case 'locate':
        return locate()
      case 'start':
        return launch()
      case 'mode':
        mode = id
        if (page === 'listen') return launch()
        break
      case 'source':
        source = id
        break
      case 'tab':
        tab = id
        query = ''
        break
      case 'liked':
        likedOnly = !likedOnly
        break
      case 'density':
        compact = !compact
        screen.classList.toggle('compact', compact)
        break
      case 'toggle':
        playing = !playing
        break
      case 'next':
        return playAt(index + 1)
      case 'prev':
        return playAt(index - 1)
      case 'less':
        show('Less like this')
        return playAt(index + 1)
      case 'jump':
        return playAt(id)
      case 'play':
        close()
        playAt(queue.findIndex((entry) => entry.id === id))
        return go('listen')
      case 'shuffle':
        shuffle()
        break
      case 'like':
        lists[0].ids = liked(id) ? lists[0].ids.filter((n) => n !== id) : [id, ...lists[0].ids]
        if (['list', 'artist', 'album'].includes(activeSheet)) {
          render()
          return sheet(activeSheet)
        }
        break
      case 'after':
        if (queue.findIndex((item) => item.id === id) < index) index--
        queue = queue.filter((item) => item.id !== id)
        queue.splice(index + 1, 0, { id, from: 'Play next' })
        show('Playing next')
        break
      case 'save':
        if (!lists[id].ids.includes(selected)) lists[id].ids.push(selected)
        show('Saved to playlist')
        break
    }
    close()
    render()
  })
  phone.addEventListener('submit', (e) => {
    e.preventDefault()
    const name = $('.new-name').value.trim()
    if (!name) return
    const encoded = document.createElement('span')
    encoded.textContent = name
    lists.push({ name: encoded.innerHTML, art: 8, ids: [] })
    tab = 0
    likedOnly = false
    go('library')
    show('Playlist created')
  })
  phone.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') close()
  })
  phone.addEventListener('input', (e) => {
    if (e.target.type === 'search') {
      query = e.target.value
      $('.results').innerHTML = results()
    }
    if (e.target.type === 'range') {
      elapsed = Number(e.target.value)
      updateTime()
    }
  })
  function updateTime() {
    screen.style.setProperty('--played', (elapsed / current().duration) * 100 + '%')
    if (page === 'listen') {
      $('time').textContent = time(elapsed)
      $('.seek input').value = elapsed
    }
  }
  setInterval(() => {
    if (!playing) return
    if (++elapsed >= current().duration) playAt(index + 1)
    else updateTime()
  }, 1000)
  render()
}

function fit() {
  const width = innerWidth >= 980 ? 1322 : 410
  document
    .querySelector('main')
    .style.setProperty(
      '--scale',
      innerWidth <= 540 ? 1 : Math.min((innerWidth - 60) / width, (innerHeight - 54) / 864, 1.25),
    )
}
fit()
window.addEventListener('resize', fit)
for (const phone of document.querySelectorAll('article')) mount(phone, phone.dataset.start)
