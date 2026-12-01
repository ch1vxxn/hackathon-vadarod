// Exercises the real HTTP adapter against intercepted TL1 responses.
const assert = require('node:assert/strict')
const { chromium } = require('playwright')
const samples = require('../src/api/fixtures.json')
;(async () => {
  const { createServer } = await import('vite')
  const server = await createServer({
    define: { 'import.meta.env.VITE_BUBI_MODE': JSON.stringify('live') },
    server: { host: '127.0.0.1', port: 0 },
    logLevel: 'error',
  })
  await server.listen()
  let browser
  try {
    browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME_PATH })
    const page = await browser.newPage()
    const state = { conversationId: 'shared', messages: [], activeDraft: null }
    const messages = [],
      actions = []
    const clone = (kind) => structuredClone(samples.find((m) => m.kind === kind))
    const status = clone('payment_status')
    let reads = 0
    await page.route('**/bubi/v1/**', async (route) => {
      const req = route.request(),
        url = new URL(req.url()).pathname
      const json = (data, status = 200) => route.fulfill({ status, json: data })
      if (url.endsWith('/conversations')) return json({ conversationId: state.conversationId }, 201)
      if (req.method() === 'GET') {
        reads++
        return json(state)
      }
      const body = req.postDataJSON()
      if (url.endsWith('/messages')) {
        messages.push(body)
        if (messages.length === 1) return route.abort()
        const draft = clone('draft')
        state.messages = [
          {
            ...draft,
            kind: 'user_text',
            role: 'user',
            messageId: body.clientMessageId,
            text: body.text,
            actions: [],
            data: {},
          },
          draft,
        ]
        state.activeDraft = draft.data
        return json(draft)
      }
      if (url.endsWith('/decision')) {
        actions.push(body)
        if (actions.length === 1) return route.abort()
        state.activeDraft = null
        state.messages.push(status)
        return route.abort()
      }
      return json({}, 404)
    })
    await page.goto(server.resolvedUrls.local[0])
    const input = page.getByRole('textbox', { name: 'Сообщение Буби' })
    await input.fill('Повтори оплату Альфе')
    await page.getByRole('button', { name: 'Отправить', exact: true }).click()
    await page.getByRole('alert').waitFor()
    await page.reload()
    assert.equal(await input.inputValue(), 'Повтори оплату Альфе')
    await page.getByRole('button', { name: 'Отправить', exact: true }).click()
    const confirm = page.getByRole('button', { name: 'Подтвердить' })
    await confirm.waitFor()
    assert.equal(messages.length, 2)
    assert.deepEqual(messages[0], messages[1])
    assert.equal(messages[0].channel, 'WEB')
    const before = reads
    await confirm.evaluate((el) => {
      el.click()
      el.click()
    })
    await page.getByRole('alert').waitFor()
    assert.equal(actions.length, 1)
    assert.ok(reads > before)
    await confirm.click()
    await page.getByText(status.text, { exact: true }).waitFor()
    assert.equal(actions.length, 2)
    assert.deepEqual(actions[0], actions[1])
    assert.equal(actions[0].decision, 'confirm')
    assert.equal(await confirm.count(), 0)
    console.log(
      'PASS · TL1 HTTP, retained clientMessageId/actionId, double click, lost acknowledgements and reconciliation',
    )
  } finally {
    await browser?.close()
    await server.close()
  }
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
