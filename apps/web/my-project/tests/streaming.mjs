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
  response.writeHead(200, {
    'Content-Type': 'text/event-stream; charset=utf-8',
    'X-Bubi-Trace-Id': traceId,
    'Cache-Control': 'no-cache',
  })
  response.flushHeaders()
  response.write(': connected\r\n\r\n')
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
  const page = await browser.newPage({ reducedMotion: 'reduce' })
  page.setDefaultTimeout(7000)
  await page.goto(vite.resolvedUrls.local[0])
  const input = page.getByRole('textbox', { name: 'Сообщение Буби' })
  const send = page.getByRole('button', { name: 'Отправить', exact: true })
  const stop = page.getByRole('button', { name: 'Остановить генерацию' })
  const thinking = page.locator('.thinking-block')
  const partial = page.locator('.streamed-answer')
  const submit = async (text) => {
    await input.fill(text)
    const dimensions = await send.boundingBox()
    await send.click()
    await stop.or(page.getByRole('alert')).waitFor()
    assert.equal(await stop.isVisible(), true, await page.getByRole('alert').allTextContents())
    assert.deepEqual(
      [(await stop.boundingBox()).width, (await stop.boundingBox()).height],
      [dimensions.width, dimensions.height],
    )
    return requests.at(-1)
  }

  const first = await submit('Первый вопрос')
  await thinking.waitFor()
  const frame = Buffer.from(
    'event: thinking_summary\r\ndata: {"text":"Подбор","mode":"replace"}\r\n\r\n',
  )
  const split = frame.indexOf(Buffer.from('П')) + 1
  first.response.write(frame.subarray(0, split))
  first.response.write(frame.subarray(split, frame.length - 1))
  first.response.write(frame.subarray(frame.length - 1))
  await thinking.getByText('Подбор', { exact: true }).waitFor()
  sendEvent(first.response, 'thinking_summary', { text: ' ответа', mode: 'append' })
  sendEvent(first.response, 'reasoning_content', { text: 'секретная цепочка' })
  await thinking.getByText('Подбор ответа', { exact: true }).waitFor()
  assert.equal(await page.getByText('секретная цепочка').count(), 0)
  await thinking.locator('summary').click()
  await thinking.getByText('Подбор ответа').waitFor({ state: 'hidden' })
  await thinking.locator('summary').click()
  await thinking.getByText('Подбор ответа').waitFor()
  sendEvent(first.response, 'token', { text: 'Часть' })
  await partial.getByText('Часть', { exact: true }).waitFor()
  sendEvent(first.response, 'token', { text: ' ответа' })
  await partial.getByText('Часть ответа', { exact: true }).waitFor()
  await stop.click()
  await first.closed
  assert.equal(first.response.writableEnded, false)
  await send.waitFor()
  await thinking.getByText('Остановлено').waitFor()
  assert.equal(await page.getByRole('alert').count(), 0)

  const second = await submit('Первый вопрос')
  assert.equal(second.id, first.id)
  assert.notEqual(second.body.clientMessageId, first.body.clientMessageId)
  await page.keyboard.press('Enter')
  assert.equal(requests.length, 2)
  sendEvent(second.response, 'thinking_summary', { text: 'Подготовка ответа', mode: 'replace' })
  sendEvent(second.response, 'token', { text: 'Полный' })
  await partial.getByText('Полный', { exact: true }).waitFor()
  second.finish('Полный ответ')
  await thinking.getByText('Завершено').waitFor()
  await page.locator('.response').getByText('Полный ответ', { exact: true }).waitFor()
  await partial.getByText('Часть ответа', { exact: true }).waitFor()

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
  const fifth = await submit('Другой диалог')
  assert.equal(fifth.body.clientMessageId, fourth.body.clientMessageId)
  fifth.response.end()
  await page.getByRole('alert').getByText('Поток ответа прервался.').waitFor()

  const sixth = await submit('Переход через историю')
  sendEvent(sixth.response, 'token', { text: 'Ответ из второго диалога' })
  await partial.getByText('Ответ из второго диалога').waitFor()
  await page.getByRole('button', { name: 'История диалогов' }).click()
  await page.getByRole('button', { name: 'Первый вопрос', exact: true }).click()
  await sixth.closed
  await partial.getByText('Останется в первом диалоге').waitFor()
  assert.equal(await partial.getByText('Ответ из второго диалога').count(), 0)
  await page.reload()
  await partial.getByText('Часть ответа', { exact: true }).waitFor()
  await thinking.getByText('Завершено').waitFor()
  console.log('Streaming, cancellation through proxy, generation retry and history passed')
} finally {
  clearTimeout(watchdog)
  await browser?.close()
  await vite.close()
  backend.closeAllConnections()
  await new Promise((resolve) => backend.close(resolve))
}
