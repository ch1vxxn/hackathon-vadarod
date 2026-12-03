// Run against the built frontend with Playwright and a local Chromium browser.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
;(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, headless: true })
  try {
    const page = await browser.newPage({
      viewport: { width: 1360, height: 850 },
      reducedMotion: 'reduce',
    })
    page.setDefaultTimeout(7000)
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text())
    })
    await page.goto(process.env.TEST_URL || 'http://127.0.0.1:4183')
    const btn = (name) => page.getByRole('button', { name, exact: true })
    const input = page.getByRole('textbox', { name: 'Сообщение Буби' })
    const send = async (text) => {
      await input.fill(text)
      await btn('Отправить').click()
    }
    await btn('Оплатить счёт').click()
    await btn('Отправить').click()
    await page.getByText('Уточните сумму и получателя.', { exact: true }).waitFor()
    await send('Повтори оплату Альфе')
    await btn('Подтвердить по SMS').waitFor()
    assert.match(await page.locator('.transcript').innerText(), /840,50/)
    await page.reload()
    await btn('Подтвердить по SMS').click()
    const otp = page.getByRole('textbox', { name: /Код на номер/ })
    await otp.fill('123456')
    await page.evaluate(() => {
      const k = Object.keys(localStorage).find((k) => k.startsWith('bubi:fixture-db:'))
      const c = JSON.parse(localStorage[k])
      c.activeDraft.version++
      c.activeDraft.amount = '1100.00'
      const previous = c.messages.findLast((m) => m.kind === 'draft')
      c.messages.push({
        ...previous,
        messageId: crypto.randomUUID(),
        data: c.activeDraft,
        actions: ['confirm'],
      })
      localStorage[k] = JSON.stringify(c)
    })
    await btn('Подтвердить платёж').click()
    await page.getByRole('alert').waitFor()
    assert.match(await page.locator('.transcript').innerText(), /1\s100,00/)
    await btn('Подтвердить по SMS').click()
    await otp.fill('123456')
    await btn('Подтвердить платёж').click()
    await page.getByText('Принят банком.', { exact: true }).waitFor()
    assert.equal(await btn('Подтвердить по SMS').count(), 0)
    await send('Хватит ли денег до конца месяца?')
    await page.getByText('Ожидаемый остаток', { exact: true }).waitFor()
    await btn('Почему?').last().click()
    await page.getByText('Основание ответа', { exact: true }).waitFor()
    await send('Когда подавать декларацию?')
    await page.locator('summary').last().click()
    assert.match(
      await page.getByRole('link', { name: 'Открыть источник' }).getAttribute('href'),
      /^https:/,
    )
    await send('Повтори оплату Альфе')
    await btn('Отменить').click()
    await page.getByText('Вы отменили черновик.').waitFor()
    await send('ошибка 500')
    await page.getByRole('alert').waitFor()
    assert.equal(await input.inputValue(), 'ошибка 500')
    await send('пустой поиск')
    await page.getByText(/Операций нет/).waitFor()
    await send('-100')
    await page.getByText('Введите положительную сумму.').waitFor()
    assert.equal(await page.getByRole('link', { name: 'Аналитика' }).count(), 0)
    await page.getByText('Ожидаемый остаток', { exact: true }).waitFor()
    await page.getByRole('link', { name: 'Документы' }).click()
    await page.getByLabel('Поиск документов').fill('xyz')
    await page.getByText('Совпадений нет').waitFor()
    await page.getByRole('link', { name: 'Настройки' }).click()
    await btn('Включить тёмную тему').click()
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
    await btn('Новый диалог').click()
    await btn('История операций').click()
    const operation = page.getByRole('navigation').getByRole('listitem').filter({ hasText: 'ООО Альфа' })
    await operation.waitFor()
    assert.match(await operation.innerText(), /1\s100,00 BYN/)
    await btn('История операций').click()
    await btn('История диалогов').click()
    assert.equal(await btn('История диалогов').getAttribute('aria-expanded'), 'true')
    await btn('История диалогов').press('Enter')
    assert.equal(await btn('История диалогов').getAttribute('aria-expanded'), 'false')
    for (const width of [360, 768, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    }
    await page.evaluate(() => {
      navigator.mediaDevices.getUserMedia = () =>
        Promise.reject(new DOMException('Denied', 'NotAllowedError'))
    })
    await btn('Голосовой режим').click()
    await page.getByRole('heading', { name: 'Голосовой ввод недоступен' }).waitFor()
    await btn('Текстовый ввод').click()
    assert.deepEqual(errors, [])
    console.log(
      'PASS · demo lifecycle, stale version, confirm/cancel, forecast, citations, errors, navigation, responsive widths, voice fallback',
    )
  } finally {
    await browser.close()
  }
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
