// Run against Vite in live mode and a freshly reset BUBI demo database.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { execSync } from 'node:child_process'
import { chromium } from 'playwright'

async function rehearse() {
  const origin = process.env.TEST_URL || 'http://127.0.0.1:55173'
  const target = process.env.BUBI_RECORDING
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH })
  const viewport = { width: 1280, height: 800 }
  const context = await browser.newContext({
    viewport,
    reducedMotion: 'reduce',
    recordVideo: target ? { dir: process.env.TEMP || '.', size: viewport } : undefined,
  })
  const page = await context.newPage()
  page.setDefaultTimeout(20000)
  const button = (name) => page.getByRole('button', { name, exact: true }).last()
  const input = page.getByRole('textbox', { name: 'Сообщение Буби' })
  const transcript = page.locator('.transcript')
  const waitPost = (suffix) =>
    page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' && new URL(response.url()).pathname.endsWith(suffix),
    )
  const send = async (message) => {
    await input.fill(message)
    const [response] = await Promise.all([waitPost('/messages'), button('Отправить').click()])
    assert.equal(response.status(), 200)
    await page.waitForFunction(() => document.querySelector('textarea')?.value === '')
    return response.json()
  }

  const requestCode = async () => {
    const [sms] = await Promise.all([waitPost('/sms'), button('Подтвердить по SMS').click()])
    assert.equal(sms.status(), 200)
    const command = process.env.BUBI_SMS_INBOX_COMMAND ||
      'docker compose --project-directory ../../../backend exec -T api python -m app.cli sms-inbox 2000000020'
    const code = execSync(command, { encoding: 'utf8' }).trim().match(/[0-9]{6}$/)?.[0]
    assert.ok(code, 'No demo SMS code returned by sms-inbox.')
    await page.getByRole('textbox', { name: /Код на номер/ }).fill(code)
  }

  try {
    await page.route('**/*', (route) =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort(),
    )
    await page.goto(origin, { waitUntil: 'domcontentloaded' })
    const found = await send('Найди последнюю оплату ООО Альфа за ноябрь 2026')
    assert.equal(found.data.items[0].documentId, 20095193)
    await send('Подготовь платёж на 1 000 BYN по тому же договору')
    const draft = await send('С первого счёта')
    assert.equal(draft.data.amount, '1000.00')
    await requestCode()
    const storage = await page.evaluate(() => {
      const key = Object.keys(localStorage).find((item) => item.endsWith(':selected'))
      return key && JSON.parse(localStorage[key])
    })
    const endpoint = origin + '/bubi/v1/conversations/' + storage
    const ios = await context.request.post(endpoint + '/messages', {
      data: { clientMessageId: randomUUID(), text: 'Измени сумму на 1 100 BYN', channel: 'IOS' },
    })
    assert.equal(ios.status(), 200)
    const [conflict] = await Promise.all([waitPost('/decision'), button('Подтвердить платёж').click()])
    assert.equal(conflict.status(), 409)
    assert.equal((await conflict.json()).data.currentDraft.version, 2)
    await page.getByRole('alert').waitFor()
    assert.match(await transcript.innerText(), /1\s100,00/)

    await send('Измени сумму на 1 000 BYN')
    const forecast = await send(
      'Хватит ли денег на оплату и аренду до завтра? Аренда 900 BYN завтра',
    )
    assert.equal(forecast.data.remaining, '23050.00')
    const tracePath = '/traces/' + forecast.traceId + '/explanation'
    const [explanation] = await Promise.all([
      page.waitForResponse((response) => response.url().endsWith(tracePath)),
      button('Почему?').click(),
    ])
    assert.equal(explanation.status(), 200)
    assert.match((await explanation.json()).text, /23050.00/)
    await page.getByText('Основание ответа').waitFor()

    await requestCode()
    const [payment] = await Promise.all([waitPost('/decision'), button('Подтвердить платёж').click()])
    assert.equal(payment.status(), 200)
    const result = await payment.json()
    assert.equal(result.data.status, 'executed')
    await page.getByText('Поручение исполнено в симуляторе.', { exact: true }).waitFor()
    const history = await (await context.request.get(endpoint)).json()
    assert.equal(history.activeDraft, null)
    assert.equal(history.messages.at(-1).traceId, result.traceId)

    const legal = await send(
      'Когда платить подоходный налог ИП за 4 квартал 2026 и хватит ли денег? Налог 1000 BYN с первого счёта.',
    )
    assert.equal(legal.data.status, 'supported')
    assert.equal(legal.data.forecast.until, '2027-01-22')
    assert.equal(legal.data.forecast.balance, '23950.00')
    assert.equal(legal.data.forecast.remaining, '22950.00')
    await transcript.locator('.response').last().getByText('Ожидаемый остаток', { exact: true }).waitFor()
    await page.locator('summary').last().click()
    assert.match(
      await page
        .getByRole('link', { name: /Открыть источник/ })
        .last()
        .getAttribute('href'),
      /^https:\/\//,
    )
    if (!target) {
      await send('Найди последнюю оплату ООО Альфа за ноябрь 2026')
      await send('Подготовь платёж на 100 BYN по тому же договору')
      const manualDraft = await send('С первого счёта')
      assert.equal(manualDraft.kind, 'draft')
      await input.fill('да')
      const [blocked] = await Promise.all([waitPost('/messages'), button('Отправить').click()])
      const body = blocked.request().postDataJSON()
      assert.equal(body.inputMode, 'text')
      assert.deepEqual(body.draftRef, { draftId: manualDraft.data.draftId, version: manualDraft.data.version })
      assert.equal(blocked.status(), 422)
      assert.equal((await blocked.json()).data.code, 'SMS_REQUIRED')
      assert.equal((await (await context.request.get(endpoint)).json()).activeDraft.draftId, manualDraft.data.draftId)
    }
    if (target) await page.waitForTimeout(1800)
    console.log(
      JSON.stringify({
        paymentTraceId: result.traceId,
        documentId: result.data.documentId,
        forecastTraceId: forecast.traceId,
        legalTraceId: legal.traceId,
        conflictStatus: conflict.status(),
        forecastBeforePayment: forecast.data.remaining,
        forecastAfterPayment: legal.data.forecast.remaining,
      }),
    )
  } finally {
    const video = page.video()
    await context.close()
    if (video && target) await video.saveAs(target)
    await browser.close()
  }
}

rehearse().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
