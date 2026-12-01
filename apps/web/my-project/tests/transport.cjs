// Exercise the Web HTTP client against responses shaped like the B2 contract.
const assert = require('node:assert/strict')
const { randomUUID } = require('node:crypto')
const { chromium } = require('playwright')

;(async () => {
  const { createServer } = await import('vite')
  const server = await createServer({
    define: {
      'import.meta.env.VITE_BUBI_MODE': JSON.stringify('live'),
      'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/bubi/v1'),
    },
    server: { host: '127.0.0.1', port: 0 },
    logLevel: 'error',
  })
  await server.listen()
  let browser
  try {
    browser = await chromium.launch({ executablePath: process.env.CHROME_PATH })
    const page = await browser.newPage({
      reducedMotion: 'reduce',
      permissions: ['clipboard-read', 'clipboard-write'],
    })
    const origin = server.resolvedUrls.local[0]
    const state = { conversationId: randomUUID(), messages: [], activeDraft: null }
    const errorTrace = randomUUID()
    let authenticated = false
    const attempts = []
    const stored = new Map()
    let creates = 0
    let nextFailure
    let browserTimeout = false
    await page.addInitScript(() => {
      const timeout = AbortSignal.timeout.bind(AbortSignal)
      AbortSignal.timeout = (ms) => timeout(window.testShortTimeout ? 50 : ms)
    })
    await page.route('**/bubi/v1/**', async (route) => {
      const req = route.request()
      const path = new URL(req.url()).pathname
      const json = (data, status = 200) => route.fulfill({ status, json: data })
      const fail = (status, code) =>
        json(
          {
            messageId: randomUUID(),
            traceId: errorTrace,
            role: 'assistant',
            kind: 'error',
            text: 'Internal diagnostic detail',
            data: { code },
            actions: [],
          },
          status,
        )
      assert.equal(req.headers().authorization, undefined)
      if (!authenticated) return fail(401, 'UNAUTHORIZED')
      if (path.endsWith('/conversations')) {
        assert.deepEqual(req.postDataJSON(), {})
        creates++
        return json({ conversationId: state.conversationId }, 201)
      }
      if (req.method() === 'GET') {
        assert.equal(path, '/bubi/v1/conversations/' + state.conversationId)
        return json(state)
      }
      assert.equal(path, '/bubi/v1/conversations/' + state.conversationId + '/messages')
      const body = req.postDataJSON()
      attempts.push(body)
      assert.equal(body.channel, 'WEB')
      assert.equal(body.inputMode, 'text')
      const failure = nextFailure
      nextFailure = undefined
      if (failure === 'timeout') {
        assert.ok(browserTimeout)
        await new Promise((resolve) => setTimeout(resolve, 150))
        await route.abort().catch(() => {})
        return
      }
      if (failure === 'empty') return route.fulfill({ status: 200, body: '' })
      if (failure) return fail(failure, 'TEST_' + failure)
      if (stored.has(body.clientMessageId)) {
        const previous = stored.get(body.clientMessageId)
        assert.deepEqual(previous.body, body)
        return json(previous.reply)
      }
      const traceId = randomUUID()
      const reply = {
        messageId: randomUUID(),
        traceId,
        role: 'assistant',
        kind: 'clarification',
        text: 'Уточните, какую операцию вы хотите выполнить.',
        data: { missing: ['intent'] },
        actions: [],
      }
      state.messages.push(
        {
          messageId: randomUUID(),
          traceId,
          role: 'user',
          kind: 'user_text',
          text: body.text,
          data: {},
          actions: [],
        },
        reply,
      )
      stored.set(body.clientMessageId, { body, reply })
      if (stored.size === 1) return route.abort()
      return json(reply)
    })

    await page.goto(origin)
    const input = page.getByRole('textbox', { name: 'Сообщение Буби' })
    const submit = () => page.getByRole('button', { name: 'Отправить', exact: true }).click()
    const alert = page.getByRole('alert')
    await input.fill('Привет из Web')
    await submit()
    await alert.getByText(/Демо-сессия недоступна/).waitFor()
    authenticated = true
    await submit()
    await alert.getByText(/Нет связи/).waitFor()
    await page.reload()
    await page.getByText('Привет из Web', { exact: true }).waitFor()
    assert.equal(attempts.length, 1, 'Reload must only read the conversation')
    assert.equal(await input.inputValue(), 'Привет из Web')
    await submit()
    await page.getByRole('button', { name: 'Отправить', exact: true }).waitFor()
    await page.waitForFunction(() => document.querySelector('textarea')?.value === '')
    assert.deepEqual(attempts[0], attempts[1])
    assert.equal(creates, 1)
    assert.equal(state.messages.length, 2)
    assert.equal(state.messages[0].traceId, state.messages[1].traceId)

    for (const [failure, message] of [
      [400, /не смог принять запрос/],
      [409, /Параметры запроса изменились/],
      [500, /временно недоступен/],
      ['empty', /пустой или некорректный ответ/],
      ['timeout', /слишком долго/],
    ]) {
      nextFailure = failure
      browserTimeout = failure === 'timeout'
      await page.evaluate((short) => {
        window.testShortTimeout = short
      }, browserTimeout)
      await input.fill('Запрос ' + failure)
      await submit()
      await alert.getByText(message).waitFor()
      assert.equal(await input.inputValue(), 'Запрос ' + failure)
      if (failure === 409) await alert.getByText('Trace ID · ' + errorTrace).waitFor()
    }
    await page.evaluate(() => {
      window.testShortTimeout = false
    })
    const lastId = attempts.at(-1).clientMessageId
    await input.fill('Новый текст')
    await submit()
    await page.getByText('Новый текст', { exact: true }).waitFor()
    assert.notEqual(attempts.at(-1).clientMessageId, lastId)
    assert.equal(await page.getByRole('button', { name: 'Подтвердить' }).count(), 0)
    const mine = page.locator('.response.mine').last()
    assert.match(await mine.locator('time').innerText(), /^\d{2}:\d{2}$/)
    await mine.getByRole('button', { name: 'Копировать сообщение' }).click()
    await mine.getByRole('status').getByText('Скопировано').waitFor()
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'Новый текст')
    await mine.getByRole('button', { name: 'Редактировать сообщение' }).click()
    assert.equal(await input.inputValue(), 'Новый текст')
    const like = page.getByRole('button', { name: 'Поставить лайк' }).last()
    const dislike = page.getByRole('button', { name: 'Поставить дизлайк' }).last()
    await like.click()
    assert.equal(await like.getAttribute('aria-pressed'), 'true')
    await dislike.click()
    assert.equal(await like.getAttribute('aria-pressed'), 'false')
    await page.reload()
    await dislike.waitFor()
    assert.equal(await dislike.getAttribute('aria-pressed'), 'true')
    console.log(
      'PASS · B2 browser contract, Bearer, clarification, retry, trace, reload, 400/401/409/500, disconnect, empty response, timeout',
    )
  } finally {
    await browser?.close()
    await server.close()
  }
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
