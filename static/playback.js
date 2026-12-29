// Media position and listening history differ if the listener seeks or repeats a passage.
export function coverage(audio, restored = []) {
  const duration = audio.duration
  if (!Number.isFinite(duration) || duration <= 0) return { fraction: 0, ranges: restored }
  const ranges = restored.map(([from, to]) => [from, to])
  const played = audio.played
  for (let n = 0; n < played.length; n++) ranges.push([played.start(n), played.end(n)])
  ranges.sort((a, b) => a[0] - b[0])
  const merged = []
  for (const [from, to] of ranges) {
    const last = merged.at(-1)
    if (last && from <= last[1] + 0.001) last[1] = Math.max(last[1], to)
    else merged.push([from, to])
  }
  const heard = merged.reduce((sum, [from, to]) => sum + Math.max(0, to - from), 0)
  return { fraction: Math.min(1, heard / duration), ranges: merged.slice(-128) }
}

export function seek(audio, position) {
  if (Number.isFinite(audio.duration) && Number.isFinite(position))
    audio.currentTime = Math.min(audio.duration, Math.max(0, position))
}

export function syncSession(audio) {
  const session = navigator.mediaSession
  if (!session) return
  session.playbackState = audio.ended ? 'none' : audio.paused ? 'paused' : 'playing'
  if (Number.isFinite(audio.duration) && audio.duration > 0 && audio.playbackRate > 0) {
    session.setPositionState?.({
      duration: audio.duration,
      position: Math.min(audio.duration, Math.max(0, audio.currentTime)),
      playbackRate: audio.playbackRate,
    })
  } else session.setPositionState?.()
}

export function installSession(audio, prev, next, resume) {
  const session = navigator.mediaSession
  if (!session) return
  const handlers = {
    play: () => {
      if (audio.paused) resume()
    },
    pause: () => audio.pause(),
    nexttrack: next,
    previoustrack: prev,
    seekto: ({ seekTime }) => seek(audio, seekTime),
    seekforward: ({ seekOffset = 10 }) => seek(audio, audio.currentTime + seekOffset),
    seekbackward: ({ seekOffset = 10 }) => seek(audio, audio.currentTime - seekOffset),
  }
  for (const [name, handler] of Object.entries(handlers)) {
    try {
      session.setActionHandler(name, handler)
    } catch {
      /* Some browsers implement only a subset. */
    }
  }
  for (const name of ['pause', 'playing', 'loadedmetadata', 'seeked', 'ratechange', 'ended', 'emptied']) {
    audio.addEventListener(name, () => syncSession(audio))
  }
}
