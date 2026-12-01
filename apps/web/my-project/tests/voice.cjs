const assert = require('node:assert/strict')
const { resolve } = require('node:path')
const { chromium } = require('playwright')

const address = process.env.TEST_URL || 'http://127.0.0.1:4185'
const origin = new URL(address).origin
const fixture = process.env.VOICE_AUDIO_FILE
const fakeMic = ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']

async function verifyCapture(browser) {
  const page = await browser.newPage({ reducedMotion: 'reduce' })
  await page.addInitScript(() => {
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    window.testTracks = []
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      if (window.testMicrophone === 'denied') throw new DOMException('', 'NotAllowedError')
      if (window.testMicrophone === 'absent') throw new DOMException('', 'NotFoundError')
      if (!navigator.userActivation.isActive)
        throw new Error('Microphone requested outside the click')
      // A silent stream keeps coverage independent of microphone hardware and sound in the room.
      const audio = new AudioContext()
      await audio.resume()
      const stream =
        window.testMicrophone === 'silence'
          ? audio.createMediaStreamDestination().stream
          : await original(constraints)
      window.testTracks.push(...stream.getTracks())
      return stream
    }
  })
  try {
    await page.goto(address)
    const button = (name) => page.getByRole('button', { name, exact: true })
    for (const [mode, text] of [
      ['denied', /Разрешите доступ к микрофону/],
      ['absent', /Микрофон не найден/],
    ]) {
      await page.evaluate((value) => {
        window.testMicrophone = value
      }, mode)
      await button('Голосовой режим').click()
      await page.getByRole('status').filter({ hasText: text }).waitFor()
      await button('Текстовый ввод').click()
    }
    await page.evaluate(() => {
      window.testMicrophone = 'silence'
    })
    await button('Голосовой режим').click()
    await page.getByRole('heading', { name: 'Слушаю вас' }).waitFor()
    await page.locator('.voice-traveler canvas, .voice canvas').waitFor()
    await button('Остановить запись').click()
    await page.getByText(/Речь не обнаружена/).waitFor()
    await page.waitForFunction(
      () =>
        window.testTracks.length === 1 && window.testTracks.every((t) => t.readyState === 'ended'),
    )
    await button('Продолжить').click()
    await page.getByRole('heading', { name: 'Слушаю вас' }).waitFor()
    await page.keyboard.press('Escape')
    await page.getByRole('textbox', { name: 'Сообщение Буби' }).waitFor()
    await page.waitForFunction(
      () =>
        window.testTracks.length === 2 && window.testTracks.every((t) => t.readyState === 'ended'),
    )
    console.log('PASS microphone denied, absent, silence, stop, retry, Escape, stream cleanup')
  } finally {
    await page.close()
  }
}

async function verifySpeech(browser) {
  const context = await browser.newContext()
  const external = []
  // The real STT check is intentionally offline except for the local app and its BUBI proxy.
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin === origin) return route.continue()
    external.push(url.hostname)
    return route.abort()
  })
  const page = await context.newPage()
  try {
    await page.goto(address)
    await page.getByRole('button', { name: 'Голосовой режим', exact: true }).click()
    await page.getByRole('heading', { name: 'Слушаю вас' }).waitFor()
    const field = page.getByRole('textbox', { name: 'Распознанный текст' })
    await field.waitFor({ timeout: 90_000 })
    const text = await field.inputValue()
    assert.match(text, new RegExp(process.env.VOICE_EXPECT || 'операц|сч[её]т', 'i'))
    const request = page.waitForResponse(
      (r) => r.url().endsWith('/messages') && r.request().method() === 'POST',
    )
    await page.getByRole('button', { name: 'Отправить текст' }).click()
    const reply = await request
    assert.equal(reply.request().postDataJSON().inputMode, 'voice')
    assert.equal(reply.request().postDataJSON().text, text)
    assert.equal(reply.status(), 200)
    await page.getByRole('textbox', { name: 'Сообщение Буби' }).waitFor({ timeout: 25_000 })
    assert.deepEqual(external, [])
    console.log(
      'PASS real Whisper transcription → Conversation API → chat, with no external browser requests',
    )
  } finally {
    await context.close()
  }
}

;(async () => {
  const args = fixture
    ? [...fakeMic, '--use-file-for-fake-audio-capture=' + resolve(fixture) + '%noloop']
    : fakeMic
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, args })
  try {
    await verifyCapture(browser)
    if (fixture) await verifySpeech(browser)
  } finally {
    await browser.close()
  }
})().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
