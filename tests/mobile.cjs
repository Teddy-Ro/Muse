const { chromium } = require('playwright')
const assert = require('node:assert/strict')
;(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'] })
  const p = await b.newPage({ viewport: { width: 360, height: 800 }, isMobile: true, hasTouch: true })
  p.setDefaultTimeout(7000)
  const errors = []
  const emptyWave = Buffer.alloc(240044)
  emptyWave.write('RIFF')
  emptyWave.writeUInt32LE(emptyWave.length - 8, 4)
  emptyWave.write('WAVEfmt ', 8)
  emptyWave.writeUInt32LE(16, 16)
  emptyWave.writeUInt16LE(1, 20)
  emptyWave.writeUInt16LE(1, 22)
  emptyWave.writeUInt32LE(8000, 24)
  emptyWave.writeUInt32LE(16000, 28)
  emptyWave.writeUInt16LE(2, 32)
  emptyWave.writeUInt16LE(16, 34)
  emptyWave.write('data', 36)
  emptyWave.writeUInt32LE(emptyWave.length - 44, 40)
  p.on('pageerror', (e) => errors.push(e.message))
  p.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  p.on('response', (r) => {
    if (r.status() >= 400) console.log(r.status(), r.url())
  })
  const click = (a, id = '', base = '') =>
    p
      .locator(base + ' [data-act="' + a + '"]' + (id ? '[data-id="' + id + '"]' : '') + ':visible')
      .first()
      .click()
  const wait = () => p.waitForTimeout(260)
  try {
    await p.goto('http://127.0.0.1:8766/')
    await p.waitForSelector('.hero')
    assert.equal(
      (await (await p.request.get('http://127.0.0.1:8766/api/state')).json()).stats.total,
      0,
      'Use empty test DB',
    )
    await click('import')
    await click('demo')
    await p.waitForSelector('.track')

    console.log('demo', await p.locator('.track').count())
    await click('menu')
    await click('why', '', 'dialog')
    await click('close')
    await click('go', 'home')
    await click('tune')
    await p.locator('[data-key=novelty]').fill('0.36')
    await p.getByText('Модели и обучение', { exact: true }).click()
    await p.locator('[data-key=sound]').fill('0.24')
    await p.getByText('Пресеты', { exact: true }).click()
    await p.fill('#presetName', 'Проверка')
    await click('savePreset')
    await wait()
    await click('import')
    await p.getByText('Список треков', { exact: true }).click()
    await p.fill('#titles', 'Artist — Test 1\nArtist — Test 2')
    await p.fill('#plname', 'Два трека')
    await click('text')
    await p.waitForSelector('#query')
    await click('import')
    await p.setInputFiles(
      '#files',
      ['Red - Test.wav', 'Blue - Second.wav', 'Pink - Third.wav'].map((name) => ({
        name,
        mimeType: 'audio/wav',
        buffer: emptyWave,
      })),
    )
    await click('upload')
    await wait()
    await click('go', 'home')
    await click('source')
    await click('setSource', 'all')
    await wait()
    await click('launch')
    await p.waitForSelector('#player:not([hidden])')
    await wait()
    console.log('audio', await p.evaluate(() => [audio.currentTime, audio.paused, audio.duration]))
    assert.ok(await p.evaluate(() => audio.currentTime > 0))

    await click('like', '', '#player')
    await wait()
    await click('next', '', '#player')
    await wait()
    await click('menu', '', '#player')
    await click('edit')
    await p.fill('[name=genre]', 'rock')
    await p.click('#attrs button')
    await wait()
    await click('go', 'analytics')
    await wait()
    await click('pause', '', '#player')
    await wait()
    const stopped = await p.evaluate(() => audio.currentTime)
    await p.reload()
    await p.waitForSelector('#player:not([hidden])')
    await wait()
    const restored = await p.evaluate(() => audio.currentTime)
    assert.ok(stopped > 0 && Math.abs(stopped - restored) < 0.15)
    console.log('resume', stopped, restored)
    await click('go', 'settings')
    await wait()
    await p.click('[data-key=listenbrainz]')
    await wait()
    await click('go', 'home')
    await wait()
    for (const w of [320, 360, 390, 412, 768, 932, 1150, 1440]) {
      await p.setViewportSize({ width: w, height: 820 })
      assert.ok(await p.evaluate(() => document.body.scrollWidth <= innerWidth))
    }
  } catch (err) {
    console.log(err.message, (await p.locator('body').innerText()).slice(-850))
    process.exitCode = 1
  }
  await b.close()
  assert.deepEqual(errors, [])
})()
