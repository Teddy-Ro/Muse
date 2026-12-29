// Isolated end-to-end test. Neither the real library nor public services are used.
const assert = require('node:assert/strict')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const { mkdtempSync, rmSync } = require('node:fs')
const { createServer } = require('node:http')
const { tmpdir } = require('node:os')
const { join } = require('node:path')
const { setTimeout: delay } = require('node:timers/promises')
const { chromium } = require('playwright')

const origin = 'http://127.0.0.1:18773'
const wav = Buffer.alloc(160044)
wav.write('RIFF')
wav.writeUInt32LE(wav.length - 8, 4)
wav.write('WAVEfmt ', 8)
wav.writeUInt32LE(16, 16)
wav.writeUInt16LE(1, 20)
wav.writeUInt16LE(1, 22)
wav.writeUInt32LE(8000, 24)
wav.writeUInt32LE(16000, 28)
wav.writeUInt16LE(2, 32)
wav.writeUInt16LE(16, 34)
wav.write('data', 36)
wav.writeUInt32LE(wav.length - 44, 40)

let downloads = 0
const server = createServer((req, res) => {
  const { pathname, searchParams } = new URL(req.url, origin)
  assert.equal(searchParams.get('apiKey'), 'test-only')
  if (pathname === '/rest/download') {
    downloads++
    res.writeHead(200, { 'Content-Type': 'audio/wav' })
    return res.end(wav)
  }
  assert.equal(pathname, '/rest/search3')
  const title = searchParams.get('query').replace(/^Test /, '')
  const song = [{ title, artist: 'Test', duration: 10, id: title, suffix: 'wav' }]
  res.end(JSON.stringify({ 'subsonic-response': { status: 'ok', searchResult3: { song } } }))
})

async function check(page) {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.setDefaultTimeout(12000)
  const click = (selector) =>
    page
      .locator(selector + ':visible')
      .first()
      .click()
  const enable = async (name) => {
    const pending = page.waitForResponse((r) => r.url().endsWith('/api/settings'))
    await click('[data-key=' + name + ']')
    assert.ok((await (await pending).json()).permissions[name])
  }
  await page.goto(origin)
  await click('[data-act=go][data-id=settings]')
  await enable('subsonic')
  await enable('automatic')
  await click('[data-act=import]')
  await page.fill('#titles', 'Test — One\nTest — One')
  await click('[data-act=text]')
  await page.waitForFunction(() => document.querySelector('#results .track .badge')?.textContent === '0:10')
  await click('[data-act=pick]')
  await page.waitForFunction(() => !audio.paused && audio.currentTime > 0)
  await click('#player [data-act=pause]')
  await click('[data-act=sourceSearch]')
  await page.selectOption('#sourceForm select', 'subsonic')
  await page.fill('#sourceForm input', 'Two')
  await click('#sourceForm button')
  await click('[data-choice]')
  await page.waitForSelector('[data-choice]:disabled')
  await click('[data-act=close]')
  await click('[data-act=sourceStatus]')
  await page.waitForSelector('#sourceJobs:has-text("Files · 2")')
  assert.ok(await page.evaluate(() => document.querySelector('dialog').scrollWidth <= innerWidth))
  await click('[data-act=sourceTrack]')
  await page.waitForSelector('#ctxMenu:not([hidden])')
  assert.ok(await page.evaluate(() => document.querySelector('#ctxMenu').matches(':popover-open')))
  await page.keyboard.press('Escape')
  await page.waitForFunction(() => document.querySelector('#ctxMenu').hidden)
  assert.equal(downloads, 2)
  assert.deepEqual(errors, [])
  console.log('OpenSubsonic: automatic import, deduplication, playback, popover and manual selection OK')
}

;(async () => {
  const root = mkdtempSync(join(tmpdir(), 'melora-sources-'))
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const app = spawn('.venv/bin/python', ['app.py'], {
    stdio: 'inherit',
    env: {
      ...process.env,
      PORT: '18773',
      WAVE_HOST: '127.0.0.1',
      WAVE_PASSWORD: '',
      WAVE_DATA: root,
      SUBSONIC_URL: 'http://127.0.0.1:' + server.address().port,
      SUBSONIC_API_KEY: 'test-only',
    },
  })
  let browser
  try {
    for (let i = 0; i < 40; i++) {
      if (app.exitCode !== null) throw Error('Test server failed')
      if (await fetch(origin + '/api/state').catch(() => false)) break
      await delay(100)
    }
    assert.equal(app.exitCode, null)
    browser = await chromium.launch({ args: ['--disable-dev-shm-usage', '--disable-gpu'] })
    await check(await browser.newPage({ viewport: { width: 360, height: 740 }, isMobile: true }))
  } finally {
    await browser?.close()
    if (app.kill()) await once(app, 'exit')
    server.close()
    rmSync(root, { recursive: true, force: true })
  }
})().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
