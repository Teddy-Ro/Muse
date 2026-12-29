export const sourceLabels = {
  soundcloud: 'SoundCloud · audio',
  ytmusic: 'YouTube Music · audio',
  ytsearch: 'YouTube · audio search',
  youtube: 'YouTube Music · video',
  subsonic: 'OpenSubsonic · file',
  openverse: 'Openverse · CC0 file',
  jamendo: 'Jamendo · stream',
}

export const sourceShortLabels = {
  soundcloud: 'SoundCloud',
  ytmusic: 'YT Music',
  ytsearch: 'YouTube',
  youtube: 'YT Video',
  subsonic: 'Subsonic',
  openverse: 'Openverse',
  jamendo: 'Jamendo',
}

const statuses = {
  file: 'File saved',
  stream: 'Jamendo stream',
  video: 'YouTube video',
  missing: 'No confident match',
  error: 'Source or file error',
  skipped: 'Skipped',
}

export function createSources({
  api,
  state,
  modal,
  sheet,
  toast,
  run,
  btn,
  e,
  time,
  update,
  completed,
}) {
  const banner = document.querySelector('#sourceProgress')
  const enabled = () => state().sources.filter((name) => state().permissions[name])
  let timer
  let polling = false
  let requested = false

  function settings(toggle) {
    const on = (key, label) => toggle(key, label, !!state().permissions[key])
    return `<section class="box stack"><h2>External sources</h2>
      <p>Sources receive only the search query or artist and title. Listening history and ratings stay on your server.</p>
      ${on('listenbrainz', 'ListenBrainz · similar tracks')}
      ${state()
        .sources.map((key) => on(key, sourceLabels[key] || key))
        .join('')}
      ${on('automatic', 'Search automatically on import and ListenBrainz discoveries')}
      <p>Downloaded files remain on the server. Videos open separately. Changes apply to new requests.</p>
      <p>OpenSubsonic · ${state().sources.includes('subsonic') ? 'configured' : 'needs URL and API key'} · Jamendo · ${state().jamendo ? 'configured' : 'no Client ID'} · Library folder · ${state().cloud ? 'connected' : 'not configured'}</p>
      <div class="wrap">${btn('sourceSearch', 'search', 'Search by title', 'tinted')}${btn('sourceStatus', 'list-music', 'Search results')}${btn('external', 'globe', 'Find similar')}</div></section>`
  }

  function search(initial = '') {
    if (!enabled().length) {
      modal(
        'Search by title',
        '<p>Enable at least one music source in Settings.</p>' +
          btn('go', 'settings-2', 'Open Settings', 'primary', 'settings'),
      )
      return
    }
    modal(
      'Search by title',
      `<form id="sourceForm" class="stack">
      <label class="field">Source<select class="compact-select" name="source"><option value="all">All enabled sources</option>${enabled()
        .map((key) => `<option value="${key}">${sourceLabels[key] || key}</option>`)
        .join('')}</select></label>
      <label class="field">Title or artist<input required name="query" type="search" maxlength="600" value="${e(initial)}" placeholder="Enter artist or track"></label>
      <button class="primary">Search</button></form><div id="sourceResults" class="stack"></div>`,
    )
    const form = sheet.querySelector('#sourceForm')
    const results = sheet.querySelector('#sourceResults')
    form.onsubmit = (event) => {
      event.preventDefault()
      run(() => showMatches(form, results))
    }
  }

  async function showMatches(form, results) {
    const submit = form.querySelector('button')
    submit.disabled = true
    results.textContent = 'Searching…'
    try {
      const { rows } = await api('sources/search', Object.fromEntries(new FormData(form)))
      results.innerHTML =
        rows
          .map(
            (song, index) =>
              `<div class="spread"><div class="grow"><b>${e(song.title)}</b><br><small>${e(song.artist)}${song.album ? ' · ' + e(song.album) : ''}${song.duration ? ' · ' + time(song.duration) : ''}</small></div>
        <button class="tinted" data-choice="${index}" ${song.inLibrary ? 'disabled' : ''}>${song.inLibrary ? 'In library' : 'Add'}</button></div>`,
          )
          .join('') || '<p>No matches found. Try another source.</p>'
      results.onclick = (event) => {
        const button = event.target.closest('[data-choice]')
        if (button && !button.disabled) run(() => add(button, rows[button.dataset.choice].token))
      }
    } catch (error) {
      results.textContent = error.message
    } finally {
      submit.disabled = false
    }
  }

  async function add(button, token) {
    button.disabled = true
    try {
      const { queued } = await api('sources/add', { token })
      button.textContent = queued ? 'Queued' : 'In library'
      watch()
    } catch (error) {
      button.disabled = false
      throw error
    }
  }

  async function enqueue(tracks) {
    if (!enabled().length) return search()
    if (
      !tracks &&
      !confirm(
        'Send titles and artists of all missing tracks to enabled sources? Downloaded audio files will be saved on the server.',
      )
    )
      return
    const ids = tracks?.filter((t) => !t.playable).map((t) => t.id)
    const { queued } = await api('sources/jobs', ids ? { ids } : { missing: true })
    sheet.close()
    toast(queued ? 'Queued for search · ' + queued : 'No new tracks to search')
    watch()
  }

  function render({ counts, recent }) {
    const target = sheet.querySelector('#sourceJobs')
    if (!target) return
    target.innerHTML = `<p>Pending · ${counts.pending || 0} · Files · ${counts.file || 0} · Streams · ${counts.stream || 0} · Video · ${counts.video || 0}</p>
      ${counts.pending ? btn('sourceCancel', 'list-x', 'Stop search') : ''}
      ${recent.length ? '<h3>Recent results</h3>' : '<p>No completed requests yet.</p>'}
      ${recent
        .map(
          ({ track, state, provider, reason }) =>
            `<div class="spread"><div class="grow"><b>${e(track.artist)} — ${e(track.title)}</b><br><small>${e(reason || statuses[state] || state)} ${e(provider)}</small></div>${btn('sourceTrack', 'ellipsis', 'Open', 'plain', track.id)}</div>`,
        )
        .join('')}`
  }

  async function watch() {
    if (polling) {
      requested = true
      return
    }
    clearTimeout(timer)
    polling = true
    try {
      const result = await api('sources/jobs')
      for (const item of result.recent) update(item.track)
      render(result)
      const left = result.counts.pending || 0
      banner.hidden = !left
      banner.textContent = 'Searching sources · ' + left + ' left'
      if (left) timer = setTimeout(watch, 2000)
      else await completed()
    } catch (error) {
      banner.hidden = true
      toast(error.message)
    } finally {
      polling = false
      if (requested) {
        requested = false
        watch()
      }
    }
  }

  function status() {
    modal('Source search', '<div class="stack" id="sourceJobs">Refreshing…</div>')
    watch()
  }

  async function cancel() {
    await api('sources/jobs', { cancel: true })
    watch()
  }
  return { settings, search, enqueue, watch, status, cancel }
}
