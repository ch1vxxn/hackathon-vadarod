import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { chromium } from 'playwright'

const dialogs = new Map()
const requests = []
const sendEvent = (response, name, data) =>
  response.write(`event: ${name}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`)

const backend = createServer(async (request, response) => {
  assert.equal(request.headers.authorization, 'Bearer stream-test')
  const json = (value, status = 200) => {
    response.writeHead(status, { 'Content-Type': 'application/json' })
    response.end(JSON.stringify(value))
  }
  const [, , , , id] = request.url.split('/')
  if (!id) {
    const conversationId = randomUUID()
    dialogs.set(conversationId, { conversationId, messages: [], activeDraft: null })
    return json({ conversationId }, 201)
  }
  const dialog = dialogs.get(id)
  assert.ok(dialog)
  if (request.method === 'GET') return json(dialog)

  let raw = ''
  for await (const chunk of request) raw += chunk
  const body = JSON.parse(raw)
  assert.equal(body.channel, 'WEB')
  assert.equal(body.inputMode, 'text')
  assert.ok(request.headers.accept.includes('text/event-stream'))
  const traceId = randomUUID()
  const openStream = () => {
    response.writeHead(200, {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'X-Bubi-Trace-Id': traceId,
      'Cache-Control': 'no-cache',
    })
    response.flushHeaders()
    response.write(': connected\r\n\r\n')
  }
  if (body.text !== 'Запрос без заголовков') openStream()
  const closed = once(response, 'close')
  requests.push({
    id,
    body,
    response,
    closed,
    finish(text) {
      const user = {
        messageId: randomUUID(),
        traceId,
        role: 'user',
        kind: 'user_text',
        text: body.text,
        actions: [],
        data: {},
      }
      const reply = {
        messageId: randomUUID(),
        traceId,
        role: 'assistant',
        kind: 'assistant_text',
        text,
        actions: [],
        data: {},
      }
      dialog.messages.push(user, reply)
      sendEvent(response, 'done', { message: reply })
      response.end()
    },
  })
})

backend.listen(0, '127.0.0.1')
await once(backend, 'listening')
process.env.BUBI_API_ORIGIN = 'http://127.0.0.1:' + backend.address().port
process.env.BUBI_DEMO_TOKEN = 'stream-test'
const { createServer: createVite } = await import('vite')
const vite = await createVite({
  define: {
    'import.meta.env.VITE_BUBI_MODE': JSON.stringify('live'),
    'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/bubi/v1'),
  },
  server: { host: '127.0.0.1', port: 0 },
  logLevel: 'error',
})
let browser
const watchdog = setTimeout(() => {
  console.error('Streaming test timed out')
  process.exit(1)
}, 45000)
try {
  await vite.listen()
  browser = await chromium.launch({ executablePath: process.env.CHROME_PATH })
  const page = await browser.newPage({ reducedMotion: 'no-preference' })
  page.setDefaultTimeout(7000)
  await page.addInitScript(() => {
    const timeout = AbortSignal.timeout.bind(AbortSignal)
    AbortSignal.timeout = (ms) => timeout(window.testShortTimeout ? 800 : ms)
  })
  await page.goto(vite.resolvedUrls.local[0])
  const input = page.getByRole('textbox', { name: 'Сообщение Буби' })
  const send = page.getByRole('button', { name: 'Отправить', exact: true })
  const stop = page.getByRole('button', { name: 'Остановить генерацию' })
  const thinking = page.getByText('Буби думает', { exact: true })
  const partial = page.locator('.streamed-answer')
  const submit = async (text) => {
    await input.fill(text)
    const dimensions = await send.boundingBox()
    const count = requests.length
    await send.click()
    await stop.or(page.getByRole('alert')).waitFor()
    assert.equal(await stop.isVisible(), true, await page.getByRole('alert').allTextContents())
    assert.equal(await send.count(), 0)
    assert.equal(await input.inputValue(), '')
    await thinking.waitFor()
    await page.locator('.response.mine').getByText(text, { exact: true }).last().waitFor()
    const stopDimensions = await stop.boundingBox()
    assert.deepEqual(
      [stopDimensions.width, stopDimensions.height],
      [dimensions.width, dimensions.height],
    )
    assert.equal(stopDimensions.width, stopDimensions.height)
    while (requests.length === count) await new Promise((resolve) => setTimeout(resolve, 10))
    return requests.at(-1)
  }

  const beforeHeaders = await submit('Запрос без заголовков')
  assert.equal(beforeHeaders.response.headersSent, false)
  const style = await thinking.evaluate((element) => {
    const css = getComputedStyle(element)
    const animation = element.getAnimations()[0]
    animation.pause()
    animation.currentTime = 0
    const from = getComputedStyle(element).backgroundPosition
    // At an iteration boundary an infinite animation starts over.
    animation.currentTime = 1999
    const to = getComputedStyle(element).backgroundPosition
    return {
      gradient: css.backgroundImage,
      clip: css.backgroundClip,
      duration: animation.effect.getTiming().duration,
      iterations: animation.effect.getTiming().iterations === Infinity,
      from,
      to,
    }
  })
  assert.match(style.gradient, /^linear-gradient\(45deg/)
  assert.equal(style.clip, 'text')
  assert.equal(style.duration, 2000)
  assert.equal(style.iterations, true)
  assert.equal(style.from, '100% 0%')
  const [endX, endY] = style.to.split(' ').map(Number.parseFloat)
  assert.ok(endX < 1 && endY > 99)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  assert.equal(
    await thinking.evaluate((element) => getComputedStyle(element).animationName),
    'none',
  )
  await stop.click()
  await beforeHeaders.closed
  assert.equal(beforeHeaders.response.writableEnded, false)
  await send.waitFor()
  await thinking.waitFor({ state: 'hidden' })
  assert.equal(await page.getByRole('alert').count(), 0)

  const first = await submit('Первый вопрос')
  const frame = Buffer.from('event: token\r\ndata: {"text":"Часть"}\r\n\r\n')
  const split = frame.indexOf(Buffer.from('Ч')) + 1
  first.response.write(frame.subarray(0, split))
  first.response.write(frame.subarray(split, frame.length - 1))
  first.response.write(frame.subarray(frame.length - 1))
  await partial.getByText('Часть', { exact: true }).waitFor()
  sendEvent(first.response, 'thinking_summary', { text: 'Подбор ответа', mode: 'append' })
  sendEvent(first.response, 'reasoning_content', { text: 'секретная цепочка' })
  sendEvent(first.response, 'token', { text: ' ответа' })
  await partial.getByText('Часть ответа', { exact: true }).waitFor()
  assert.equal(await page.getByText('Подбор ответа', { exact: true }).count(), 0)
  assert.equal(await page.getByText('секретная цепочка', { exact: true }).count(), 0)
  await stop.click()
  await first.closed
  assert.equal(first.response.writableEnded, false)
  sendEvent(first.response, 'token', { text: 'Опоздавший ответ' })
  await send.waitFor()
  await thinking.waitFor({ state: 'hidden' })
  assert.equal(await page.getByRole('alert').count(), 0)

  const second = await submit('Первый вопрос')
  assert.equal(second.id, first.id)
  assert.notEqual(second.body.clientMessageId, first.body.clientMessageId)
  await page.keyboard.press('Enter')
  assert.equal(requests.length, 3)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  const start = 'Ответ модели приходит постепенно, даже если сервер отправил сразу несколько слов.'
  const complete = start + ' После окончания запроса Буби допечатывает оставшуюся часть.'
  sendEvent(second.response, 'token', { text: start })
  const liveTail = partial.locator('.typing-tail')
  await liveTail.waitFor()
  assert.equal(await stop.isVisible(), true)
  await thinking.waitFor({ state: 'hidden' })
  const remaining = (await liveTail.textContent()).length
  assert.ok(remaining > 0 && remaining < start.length)
  second.finish(complete)
  const finalCard = page.locator('.response').filter({ hasText: complete }).last()
  const finalTail = finalCard.locator('.typing-tail')
  await finalTail.waitFor()
  assert.ok(complete.length - (await finalTail.textContent()).length >= start.length - remaining)
  await finalTail.waitFor({ state: 'detached', timeout: 2500 })
  await finalCard.getByText(complete, { exact: true }).waitFor()
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await partial.getByText('Часть ответа', { exact: true }).waitFor()
  assert.equal(await page.getByText('Опоздавший ответ', { exact: true }).count(), 0)

  const third = await submit('Запрос перед переходом')
  sendEvent(third.response, 'token', { text: 'Останется в первом диалоге' })
  await partial.getByText('Останется в первом диалоге').waitFor()
  await page.getByRole('button', { name: 'Новый диалог' }).click()
  await third.closed
  const fourth = await submit('Другой диалог')
  assert.notEqual(fourth.id, first.id)
  assert.equal(await page.getByText('Останется в первом диалоге').count(), 0)
  sendEvent(fourth.response, 'error', { code: 'GENERATION_FAILED' })
  await page.getByRole('alert').getByText('Не удалось завершить генерацию.').waitFor()
  await send.waitFor()
  assert.equal(await input.inputValue(), 'Другой диалог')
  await page.evaluate(() => {
    window.testShortTimeout = true
  })
  const fifth = await submit('Другой диалог')
  assert.equal(fifth.body.clientMessageId, fourth.body.clientMessageId)
  fifth.response.destroy()
  await page
    .getByRole('alert')
    .getByText(/Нет связи|Поток ответа прервался|слишком долго/)
    .waitFor()
  await thinking.waitFor({ state: 'hidden' })

  await page.evaluate(() => {
    window.testShortTimeout = false
  })
  const sixth = await submit('Переход через историю')
  sendEvent(sixth.response, 'token', { text: 'Ответ из второго диалога' })
  await partial.getByText('Ответ из второго диалога').waitFor()
  await page.getByRole('button', { name: 'История диалогов' }).click()
  await page.getByRole('button', { name: 'Запрос без заголовков', exact: true }).click()
  await sixth.closed
  await partial.getByText('Останется в первом диалоге').waitFor()
  assert.equal(await partial.getByText('Ответ из второго диалога').count(), 0)
  await page.reload()
  await partial.getByText('Часть ответа', { exact: true }).waitFor()
  await thinking.waitFor({ state: 'hidden' })
  console.log('Streaming, cancellation through proxy, generation retry and history passed')
} finally {
  clearTimeout(watchdog)
  await browser?.close()
  await vite.close()
  backend.closeAllConnections()
  await new Promise((resolve) => backend.close(resolve))
}
