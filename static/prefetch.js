export function createPrefetcher({ api, audio, state, queue, current, onStart, onDone }) {
  let active = 0
  const prefetched = new Set()
  const inFlight = new Set()
  const attempted = new Set()
  let lastTrackId = null

  async function pump() {
    const s = state()
    if ((!s?.cloud && !s?.canDownload) || !s?.prefetch || !current()) return
    if (audio.paused || audio.readyState < 2 || !navigator.onLine) return
    if (lastTrackId !== current().id) {
      lastTrackId = current().id
      attempted.clear()
    }
    const maxConcurrent = s.canDownload && !s.cloud ? 2 : 1
    while (active < maxConcurrent && !audio.paused && audio.readyState >= 2 && navigator.onLine) {
      const st = state()
      if (!st?.prefetch) break
      const upcoming = queue().slice(0, st.prefetch)
      for (const id of prefetched) {
        if (!upcoming.some((t) => t.id === id)) prefetched.delete(id)
      }
      const index = upcoming.findIndex(
        (t) =>
          (t.cloud || (t.storage === 'none' && st.canDownload) || (!t.playable && st.canDownload)) &&
          !prefetched.has(t.id) &&
          !inFlight.has(t.id) &&
          !attempted.has(t.id),
      )
      if (index < 0) break
      const target = upcoming[index]
      const id = target.id
      inFlight.add(id)
      attempted.add(id)
      active++
      if (onStart) onStart(id)
      const qIds = upcoming.slice(0, index + 1).map((t) => t.id)
      const curId = current().id
      api('prefetch', { current: curId, queue: qIds })
        .then((result) => {
          if (result.cached) prefetched.add(id)
          if (onDone) onDone(id, !!result.cached)
        })
        .catch(() => {
          if (onDone) onDone(id, false)
        })
        .finally(() => {
          inFlight.delete(id)
          active--
          pump()
        })
    }
  }

  return pump
}
