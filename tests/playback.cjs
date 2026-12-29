// Playback and Android-style Media Session checks with silent files in an empty local test database.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const origin = 'http://127.0.0.1:' + (process.env.PORT || '8766')

function silentFile(name, seconds) {
  const len = Math.round(16000 * seconds)
  const b = Buffer.alloc(44 + len)
  b.write('RIFF')
  b.writeUInt32LE(len + 36, 4)
  b.write('WAVEfmt ', 8)
  b.writeUInt32LE(16, 16)
  b.writeUInt16LE(1, 20)
  b.writeUInt16LE(1, 22)
  b.writeUInt32LE(8000, 24)
  b.writeUInt32LE(16000, 28)
  b.writeUInt16LE(2, 32)
  b.writeUInt16LE(16, 34)
  b.write('data', 36)
  b.writeUInt32LE(len, 40)
  return { name: name + '.wav', mimeType: 'audio/wav', buffer: b }
}

async function check(browser) {
  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (err) => errors.push(err.message))
  page.setDefaultTimeout(7000)
  const api = async (path, opts = {}) => {
    const r = await ctx.request.fetch(origin + '/api/' + path, { ...opts, headers: { 'X-Wave': '1' } })
    assert.equal(r.status(), 200)
    return r.json()
  }
  assert.equal((await api('state')).stats.total, 0, 'Use empty test database')
  const upload = (name, seconds) =>
    api('upload', { method: 'POST', multipart: { file: silentFile(name, seconds) } })
  const a = await upload('Artist A - First', 15)
  const b = await upload('Artist B - Second', 15)
  const c = await upload('Artist C - Third', 1.1)
  await page.addInitScript(() => {
    window.handlers = {}
    const native = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession)
    navigator.mediaSession.setActionHandler = (k, f) => {
      window.handlers[k] = f
      return native(k, f)
    }
  })
  const act = (name, data = {}) => page.evaluate(([name, data]) => window.handlers[name](data), [name, data])
  const playing = (id) =>
    page.waitForFunction(
      (id) => audio.currentSrc.endsWith('/' + id) && !audio.paused && audio.currentTime > 0.05,
      id,
    )
  await page.goto(origin)
  const click = (selector) =>
    page
      .locator(selector + ':visible')
      .first()
      .click()
  await click('[data-act=go][data-id=library]')
  await click('[data-act=libTab][data-id=tracks]')
  await click('[data-act=filter][data-id=""]')
  await click('[data-act=pick][data-id="' + a.id + '"]')
  await playing(a.id)
  // Clicking a track in Library keeps user on Library and shows mini-player
  assert.ok(await page.locator('#query').isVisible())
  await page.waitForSelector('#player:not([hidden])')
  await click('#player [data-act=go][data-id=listen]')
  await page.waitForSelector('#seek')
  assert.equal(await page.locator('.hero-now h1').textContent(), 'First')
  assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
  if (process.env.WAVE_SCREENSHOT) await page.screenshot({ path: process.env.WAVE_SCREENSHOT })
  await act('seekto', { seekTime: 12 })
  await page.waitForFunction(() => audio.currentTime >= 12)
  await act('pause')
  await page.waitForFunction(() => navigator.mediaSession.playbackState === 'paused')
  await page.waitForFunction(async () => (await (await fetch('/api/resume')).json()).position >= 12)
  const saved = await api('resume')
  assert.ok(saved.ranges.reduce((sum, [from, to]) => sum + to - from, 0) < 3)
  const fresh = await api('wave', { method: 'POST', data: { cfg: { novelty: 1 }, audio: true } })
  assert.ok(
    fresh.rows.some((t) => t.id === a.id),
    'Seeking must not count as listening',
  )
  await act('seekbackward', { seekOffset: 10 })
  await page.waitForFunction(() => audio.currentTime < 5)
  await act('play')
  await playing(a.id)
  await act('nexttrack')
  await playing(c.id)
  assert.equal(await page.locator('.hero-now h1').textContent(), 'Third')
  await playing(b.id)
  await page.waitForFunction(async (id) => (await (await fetch('/api/track/' + id)).json()).plays === 1, c.id)
  assert.equal((await api('track/' + a.id)).plays, 0)
  await act('pause')
  console.log('Media Session, seek, pause, next and natural transition OK')
  // Replay real, returned audio in a fixed order. Hold the queue refill until the first track ends.
  await page.goto(origin)
  let release
  const gate = new Promise((resolve) => (release = resolve))
  let calls = 0
  await page.route('**/api/wave', async (route) => {
    const n = ++calls
    if (n === 2) await gate
    await route.fulfill({ json: { rows: n === 1 ? [c] : n === 2 ? [b] : [], stats: {} } })
  })
  await click('[data-act=go][data-id=flow]')
  await click('[data-act=launch]')
  await playing(c.id)
  await page.waitForFunction(() => audio.ended)
  release()
  await playing(b.id)
  assert.equal(await page.evaluate(() => navigator.mediaSession.metadata.title), 'Second')
  console.log('Automatic continuation after delayed refill OK')
  await ctx.setOffline(true)
  await page.waitForFunction(() => !navigator.onLine)
  await act('previoustrack')
  await page.waitForFunction(() => audio.error !== null)
  await page.waitForFunction(() => document.querySelector('#note').textContent.includes('Connection lost'))
  await ctx.setOffline(false)
  await playing(c.id)
  await playing(b.id)
  console.log('Queue survived going offline and reconnecting')
  assert.deepEqual(errors, [])
}
;(async () => {
  const browser = await chromium.launch({ args: ['--disable-dev-shm-usage', '--disable-gpu'] })
  try {
    await check(browser)
  } finally {
    await browser.close()
  }
})().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
