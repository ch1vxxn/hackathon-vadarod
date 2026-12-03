// Exercise the Web UI against responses shaped like the live chat contract.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { chromium } from 'playwright'
import fixtures from '../src/api/fixtures.json' with { type: 'json' }

const fixture = (kind) => fixtures.find((message) => message.kind === kind).data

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
    let nextReply
    let failDecision
    let staleView
    const decisions = []
    const explanationCalls = []
    const explanation = {
      messageId: randomUUID(),
      role: 'assistant',
      kind: 'explanation',
      text: 'Данные получены из банковского API.',
      data: fixture('explanation'),
      actions: [],
    }
    let browserTimeout = false
    let operationReads = 0
    await page.addInitScript(() => {
      const timeout = AbortSignal.timeout.bind(AbortSignal)
      AbortSignal.timeout = (ms) => timeout(window.testShortTimeout ? 50 : ms)
    })
    await page.route('**/bubi/v1/**', async (route) => {
      const req = route.request()
      const path = new URL(req.url()).pathname
      const json = (data, status = 200) => route.fulfill({ status, json: data })
      const fail = (status, code, details = {}) =>
        json(
          {
            messageId: randomUUID(),
            traceId: errorTrace,
            role: 'assistant',
            kind: 'error',
            text: 'Internal diagnostic detail',
            data: { code, ...details },
            actions: [],
          },
          status,
        )
      assert.equal(req.headers().authorization, undefined)
      if (!authenticated) return fail(401, 'UNAUTHORIZED')
      if (path === '/bubi/v1/operations') {
        assert.equal(req.method(), 'GET')
        operationReads++
        if (operationReads === 1) return fail(503, 'UNAVAILABLE')
        return json([{
          documentId: 20096004, executedAt: new Date().toISOString(),
          amount: '67.00', currency: 'BYN', recipientName: 'ООО Бета', purpose: 'Оплата по счёту',
        }])
      }
      if (path.endsWith('/conversations')) {
        assert.deepEqual(req.postDataJSON(), {})
        creates++
        return json({ conversationId: state.conversationId }, 201)
      }
      if (path.startsWith('/bubi/v1/traces/')) {
        const trace = path.split('/').at(-2)
        assert.equal(req.method(), 'GET')
        assert.ok(state.messages.some((message) => message.traceId === trace))
        explanationCalls.push(trace)
        return json({ ...explanation, traceId: trace })
      }
      if (path.endsWith('/sms')) {
        return json({
          challengeId: randomUUID(), maskedPhone: '•••• 0138', demo: true,
          expiresAt: new Date(Date.now() + 180_000).toISOString(),
          resendAt: new Date(Date.now() + 30_000).toISOString(),
        })
      }
      if (path.startsWith('/bubi/v1/drafts/')) {
        const processing = state.messages.findLast(
          (m) => m.kind === 'payment_status' && m.data.status === 'processing',
        )
        if (processing && !state.activeDraft) {
          assert.equal(path, '/bubi/v1/drafts/' + processing.data.draftId + '/decision')
          const { challengeId, code, ...initial } = decisions.at(-1)
          assert.deepEqual(req.postDataJSON(), initial)
          decisions.push(req.postDataJSON())
          processing.data.status = 'executed'
          processing.actions = ['explain']
          return json(processing)
        }
        assert.equal(path, '/bubi/v1/drafts/' + state.activeDraft.draftId + '/decision')
        assert.equal(req.method(), 'POST')
        const body = req.postDataJSON()
        assert.equal(body.channel, 'WEB')
        assert.match(body.actionId, /^[0-9a-f-]{36}$/i)
        decisions.push(body)
        const failure = failDecision
        failDecision = undefined
        if (body.version !== state.activeDraft.version)
          return fail(409, 'STALE_VERSION', { currentDraft: state.activeDraft })
        if (failure === 'before') return route.abort()
        if (failure === 'lag') staleView = structuredClone(state)
        const reply = {
          messageId: randomUUID(),
          traceId: randomUUID(),
          role: 'assistant',
          kind: 'payment_status',
          text: body.decision === 'confirm' ? 'Симуляция принята банком.' : 'Черновик отменён.',
          data: {
            draftId: state.activeDraft.draftId,
            status: body.decision === 'confirm' ? 'accepted' : 'cancelled',
          },
          actions: ['explain'],
        }
        if (failure === 'processingLost') {
          reply.data = {
            ...reply.data,
            version: body.version,
            documentId: null,
            status: 'processing',
          }
          reply.actions = ['retry']
          state.activeDraft = null
          state.messages.push(reply)
          return route.abort()
        }
        state.activeDraft = null
        state.messages.push(reply)
        return failure === 'after' ? route.abort() : json(reply)
      }
      if (req.method() === 'GET') {
        assert.equal(path, '/bubi/v1/conversations/' + state.conversationId)
        const view = staleView ?? state
        staleView = undefined
        return json(view)
      }
      assert.equal(path, '/bubi/v1/conversations/' + state.conversationId + '/messages')
      const body = req.postDataJSON()
      attempts.push(body)
      assert.equal(body.channel, 'WEB')
      assert.equal(
        body.inputMode,
        ['да', 'Когда подавать декларацию?'].includes(body.text) ? 'voice' : 'text',
      )
      const failure = nextFailure
      nextFailure = undefined
      if (failure === 'offline') return route.abort()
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
        data: { missing: ['intent'], sourceDocumentId: null },
        actions: [],
        ...nextReply,
      }
      nextReply = undefined
      if (reply.kind === 'draft') state.activeDraft = reply.data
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

    await page.addInitScript(() => {
      const set = Storage.prototype.setItem
      Storage.prototype.setItem = function (key, value) {
        if (window.testPendingWriteFailure && key.includes(':pending:')) {
          throw new DOMException('Storage full', 'QuotaExceededError')
        }
        set.call(this, key, value)
      }
    })
    await page.goto(origin)
    const input = page.getByRole('textbox', { name: 'Сообщение Буби' })
    const submit = () => page.getByRole('button', { name: 'Отправить', exact: true }).click()
    const alert = page.getByRole('alert')
    authenticated = true
    const operationHistory = page.getByRole('button', { name: 'История операций' })
    await operationHistory.click()
    const navigation = page.getByRole('navigation')
    await navigation.getByText('Не удалось загрузить историю операций.').waitFor()
    await navigation.getByRole('button', { name: 'Повторить', exact: true }).click()
    await navigation.getByText('ООО Бета', { exact: true }).waitFor()
    assert.equal(operationReads, 2)
    assert.equal(creates, 0)
    for (const width of [390, 1280]) {
      await page.setViewportSize({ width, height: 800 })
      const item = navigation.getByText('ООО Бета', { exact: true })
      const box = await item.boundingBox()
      assert.ok(box && box.x >= 0 && box.x + box.width <= width)
      await operationHistory.click()
      await operationHistory.click()
      await item.waitFor()
    }
    await operationHistory.click()
    authenticated = false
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

    await page.evaluate(() => { window.testPendingWriteFailure = true })
    await input.fill('Текст сохранится при локальной ошибке')
    await submit()
    await alert.waitFor()
    assert.equal(await input.inputValue(), 'Текст сохранится при локальной ошибке')
    assert.equal(attempts.length, 2)
    assert.equal(await page.getByText('Буби думает', { exact: true }).count(), 0)
    await page.evaluate(() => { window.testPendingWriteFailure = false })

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
    assert.equal(await page.getByRole('button', { name: 'Подтвердить по SMS', exact: true }).count(), 0)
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

    const sendReply = async (text, kind, data, answer) => {
      nextReply = { kind, data, text: answer }
      await input.fill(text)
      await submit()
      await page.getByText(answer, { exact: true }).waitFor()
    }
    const search = fixture('search_result')
    await sendReply('Найди оплату Альфе', 'search_result', search, 'Найдена операция Альфе.')
    await page.getByText('Банковский документ № 20095193', { exact: true }).waitFor()

    const original = {
      ...fixture('draft'),
      draftId: randomUUID(),
      version: 1,
      sourceDocumentId: 20095193,
      availableBalance: '24950.00',
    }
    await sendReply(
      'Подготовь платёж',
      'clarification',
      {
        missing: ['payerAccount'],
        accounts: [original.payerAccount],
        suggestedAccount: original.payerAccount,
      },
      'Укажите счёт списания.',
    )
    const sentCount = attempts.length
    await page.getByRole('button', { name: original.payerAccount, exact: true }).click()
    assert.equal(await input.inputValue(), original.payerAccount)
    assert.equal(attempts.length, sentCount)
    await sendReply(original.payerAccount, 'draft', original, 'Черновик на 1000 BYN готов.')
    await page.getByText('Симуляция · Черновик v1', { exact: true }).waitFor()

    const updated = { ...original, version: 2, amount: '1100.00' }
    await sendReply('Измени сумму на 1100', 'draft', updated, 'Черновик на 1100 BYN готов.')
    await page.getByText('Симуляция · Черновик v2', { exact: true }).waitFor()
    assert.equal(await page.getByRole('button', { name: 'Подтвердить по SMS', exact: true }).count(), 0)

    const projection = {
      ...fixture('forecast'),
      account: original.payerAccount,
      balance: '18.00',
      items: [
        { date: '2026-12-01', amount: '72.00', source: 'user', label: 'Платёж' },
        { date: '2026-12-02', amount: '28.00', source: 'user', label: 'Обязательство' },
      ],
      remaining: '-82.00',
      firstDeficit: { date: '2026-12-01', amount: '82.00' },
      unknownExpenses: ['Аренда: укажите положительную сумму и дату.'],
      incomeScenario: {
        items: [{ date: '2026-12-03', amount: '120.00', source: 'user' }],
        remaining: '38.00',
        firstDeficit: { date: '2026-12-01', amount: '82.00' },
      },
    }
    await sendReply('Посчитай прогноз', 'forecast', projection, 'Прогноз получен.')
    await page.getByText('Неучтённые расходы', { exact: true }).waitFor()
    await page.getByText(projection.unknownExpenses[0], { exact: true }).waitFor()
    const alternate = page.getByRole('region', { name: 'Прогноз с поступлениями' })
    await alternate.getByText('38,00 BYN', { exact: true }).waitFor()
    await alternate.getByText(/Первый дефицит 2026-12-01.*82,00 BYN/).waitFor()
    await page.emulateMedia({ reducedMotion: 'no-preference' })
    await page.setViewportSize({ width: 390, height: 844 })
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      true,
    )
    await page.emulateMedia({ reducedMotion: 'reduce' })
    assert.equal(await page.getByRole('link', { name: 'Аналитика', exact: true }).count(), 0)
    await page.goto(new URL('/analytics', origin).toString())
    await page.waitForURL(new URL('/', origin).toString())
    assert.equal(new URL(page.url()).pathname, '/')
    await page.reload()
    await page.getByText('Прогноз получен.', { exact: true }).waitFor()
    await page.getByText('Симуляция · Черновик v2', { exact: true }).waitFor()

    state.activeDraft = { ...updated, version: 'two' }
    await page.reload()
    await alert.getByText(/некорректный ответ/).waitFor()
    state.activeDraft = updated
    await page.reload()
    await page.getByText('Симуляция · Черновик v2', { exact: true }).waitFor()

    const confirm = page.getByRole('button', { name: 'Подтвердить по SMS', exact: true })
    const code = page.getByRole('textbox', { name: /Код на номер/ })
    const approve = async () => {
      if (!(await code.count())) await confirm.click()
      await code.fill('123456')
      assert.equal(await code.evaluate((field) => getComputedStyle(field).borderTopWidth), '1px')
      assert.equal(await code.evaluate((field) => getComputedStyle(field).borderTopStyle), 'solid')
      await page.getByRole('button', { name: 'Подтвердить платёж', exact: true }).click()
    }
    const cancel = page.getByRole('button', { name: 'Отменить', exact: true })
    const lastDraft = state.messages.findLast((message) => message.kind === 'draft')
    lastDraft.actions = ['confirm', 'cancel', 'explain']
    await page.evaluate((id) => {
      localStorage.setItem(
        'bubi:http://localhost:8000/bubi/v1:input:' + id,
        JSON.stringify({ text: 'Первичная расшифровка', mode: 'voice' }),
      )
    }, state.conversationId)
    await page.reload()
    await input.fill('да')
    await input.press('ControlOrMeta+a')
    await input.press('Backspace')
    assert.equal(await input.inputValue(), '')
    await input.press('ControlOrMeta+z')
    assert.equal(await input.inputValue(), 'да')
    assert.equal(await input.getAttribute('aria-describedby'), 'voice-draft-hint')
    await input.press('ControlOrMeta+Shift+z')
    assert.equal(await input.inputValue(), '')
    await page.reload()
    await input.waitFor()
    assert.equal(await input.getAttribute('aria-describedby'), 'voice-draft-hint')
    await input.fill('да')
    await page.reload()
    await confirm.waitFor()
    assert.equal(await input.inputValue(), 'да')
    const beforeVoice = attempts.length
    nextFailure = 'offline'
    await submit()
    await alert.getByText(/Нет связи/).waitFor()
    await page.reload()
    await submit()
    await page.waitForFunction(() => document.querySelector('textarea')?.value === '')
    assert.deepEqual(attempts[beforeVoice], attempts[beforeVoice + 1])
    assert.equal(decisions.length, 0)
    await page
      .locator('.response.mine')
      .last()
      .getByRole('button', { name: 'Редактировать сообщение' })
      .click()
    assert.equal(await input.getAttribute('aria-describedby'), 'voice-draft-hint')
    await input.fill('')

    const explain = page.getByRole('button', { name: 'Почему?', exact: true }).last()
    const toolbar = explain.locator('..')
    assert.deepEqual(
      await toolbar
        .getByRole('button')
        .evaluateAll((buttons) =>
          buttons.map((button) => button.getAttribute('aria-label') || button.textContent.trim()),
        ),
      ['Копировать сообщение', 'Поставить лайк', 'Поставить дизлайк', 'Почему?'],
    )
    const timestamp = await toolbar.locator('time').innerText()
    assert.match(timestamp, /^\d{2}:\d{2}$/)
    await page.reload()
    assert.equal(await toolbar.locator('time').innerText(), timestamp)
    await explain.click()
    await page.getByText(explanation.data.steps[0], { exact: true }).waitFor()
    assert.equal(await explain.getAttribute('aria-expanded'), 'true')
    assert.deepEqual(explanationCalls, [lastDraft.traceId])
    await explain.click()
    assert.equal(await explain.getAttribute('aria-expanded'), 'false')

    // History may lag behind the currentDraft returned with the conflict.
    await confirm.click()
    await code.waitFor()
    staleView = structuredClone(state)
    state.activeDraft = { ...updated, version: 3, amount: '1200.00' }
    await approve()
    await alert.getByText(/Черновик изменился/).waitFor()
    await page.getByText('Симуляция · Черновик v3', { exact: true }).waitFor()
    assert.equal(decisions.length, 1)
    assert.equal(decisions[0].version, 2)
    assert.equal(await confirm.count(), 0)
    assert.equal(await cancel.count(), 0)
    const currentCard = {
      ...lastDraft,
      messageId: randomUUID(),
      traceId: randomUUID(),
      data: { ...state.activeDraft },
      actions: ['cancel'],
    }
    state.messages.push(currentCard)
    await page.reload()
    await cancel.waitFor()
    assert.equal(await confirm.count(), 0)
    currentCard.actions = ['confirm', 'cancel']
    await page.reload()

    failDecision = 'before'
    await approve()
    await alert.getByText(/Нет связи/).waitFor()
    await page.reload()
    await cancel.click()
    await alert.getByText(/предыдущего решения/).waitFor()
    assert.equal(decisions.length, 2)
    currentCard.actions = ['cancel']
    await approve()
    await alert.getByText(/Действие больше недоступно/).waitFor()
    assert.equal(await confirm.count(), 0)
    assert.equal(decisions.length, 2)
    currentCard.actions = ['confirm', 'cancel']
    await page.reload()
    await approve()
    await page.getByRole('heading', { name: 'Принят банком', exact: true }).waitFor()
    assert.equal(await page.getByRole('heading', { name: 'Исполнен', exact: true }).count(), 0)
    assert.equal(decisions[2].version, 3)
    assert.equal(decisions[1].actionId, decisions[2].actionId)
    assert.equal(decisions[2].code, "123456")
    assert.notEqual(decisions[0].actionId, decisions[1].actionId)

    await sendReply(
      'Когда подавать декларацию?',
      'legal_answer',
      fixture('legal_answer'),
      'Правовая справка получена.',
    )
    await page.locator('summary').last().click()
    await page.getByRole('link', { name: 'Открыть источник' }).waitFor()
    const legal = fixture('legal_answer')
    const unsupported = 'Тезис без подтверждения'
    nextReply = {
      kind: 'legal_answer',
      text: unsupported,
      data: {
        ...legal,
        claims: [
          ...legal.claims,
          { text: unsupported, sourceIds: [legal.citations[0].id, 'missing'] },
        ],
      },
    }
    await input.fill('Покажи источники')
    await submit()
    await page.getByText(/Для части выводов недостаточно/).waitFor()
    assert.equal(await page.getByText(unsupported, { exact: true }).count(), 0)
    assert.equal(await page.getByText(legal.claims[0].text, { exact: true }).count(), 2)
    nextReply = { kind: 'legal_answer', data: legal, text: legal.claims[0].text }
    await input.fill('Уточни норму')
    await submit()
    const legalResponse = page.locator('.response').last()
    const claimText = legalResponse.getByText(legal.claims[0].text, { exact: true })
    await claimText.waitFor()
    assert.equal(await claimText.count(), 1)
    await legalResponse.locator('summary').first().click()
    await legalResponse.getByRole('link', { name: 'Открыть источник' }).waitFor()
    await sendReply('Почему ты так решил?', 'explanation', explanation.data, explanation.data.steps[0])
    await sendReply('Привет', 'assistant_text', {}, 'Здравствуйте!')
    const anotherDraft = { ...original, draftId: randomUUID() }
    nextReply = {
      kind: 'draft',
      data: anotherDraft,
      actions: ['cancel'],
      text: 'Следующий черновик.',
    }
    await input.fill('Создай ещё черновик')
    await submit()
    failDecision = 'after'
    await cancel.click()
    await page.getByRole('heading', { name: 'Отменён', exact: true }).waitFor()
    assert.equal(decisions.length, 4)
    assert.equal(decisions[3].decision, 'cancel')
    assert.equal(await alert.count(), 0)

    nextReply = {
      kind: 'draft',
      data: { ...original, draftId: randomUUID() },
      actions: ['confirm'],
      text: 'Новый черновик готов.',
    }
    await input.fill('Подготовь новый черновик')
    await submit()
    failDecision = 'lag'
    await approve()
    await alert.getByText(/пока не появился в истории/).waitFor()
    assert.equal(decisions.length, 5)
    await approve()
    await code.waitFor({ state: 'hidden' })
    assert.equal(await page.getByRole('heading', { name: 'Принят банком', exact: true }).count(), 2)
    assert.equal(decisions.length, 5)
    const accepted = state.messages.findLast((message) => message.kind === 'payment_status')
    state.messages.push({
      ...accepted,
      messageId: randomUUID(),
      traceId: randomUUID(),
      text: 'Документ исполнен.',
      data: { ...accepted.data, status: 'executed' },
    })
    await page.reload()
    await page.getByRole('heading', { name: 'Исполнен', exact: true }).waitFor()
    assert.equal(await page.getByRole('heading', { name: 'Принят банком', exact: true }).count(), 2)
    const extra = { ...original, draftId: randomUUID() }
    nextReply = { kind: 'draft', data: extra, actions: ['confirm'], text: 'Карточка для сверки.' }
    await input.fill('Подготовь новый платёж')
    await submit()
    failDecision = 'processingLost'
    await approve()
    await alert.getByText(/Нет связи/).waitFor()
    await page.reload()
    const messageCount = attempts.length
    const decisionCount = decisions.length
    await page.getByRole('button', { name: 'Повторить запрос' }).last().click()
    await page.waitForFunction(() => !document.querySelector('.actions button:disabled'))
    await page.waitForFunction(
      () =>
        [...document.querySelectorAll('h3')].filter((el) => el.textContent === 'Исполнен')
          .length === 2,
    )
    assert.equal(attempts.length, messageCount)
    assert.equal(decisions.length, decisionCount + 1)

    const transcript = page.locator('.transcript')
    await transcript.evaluate((node) => { node.scrollTop = 120 })
    await page.waitForFunction(() => document.querySelector('.transcript').scrollTop === 120)
    await navigation.getByRole('link', { name: 'Настройки' }).click()
    await navigation.getByRole('button', { name: 'История диалогов' }).click()
    await navigation.getByRole('button', { name: 'Привет из Web' }).click()
    await transcript.waitFor()
    assert.equal(await transcript.evaluate((node) => node.scrollTop), 120)
    assert.equal(await navigation.getByRole('button', { name: 'Привет из Web' })
      .getAttribute('aria-current'), 'true')

    await page.emulateMedia({ reducedMotion: 'no-preference' })
    const animated = 'Хорошо, могу найти прошлый платёж и проверить остаток на вашем счёте.'
    nextReply = { kind: 'assistant_text', data: {}, text: animated }
    await input.fill('Чем можешь помочь?')
    await submit()
    const tail = page.locator('.typing-tail')
    await tail.waitFor()
    assert.ok((await tail.textContent()).length < animated.length)
    assert.equal(await tail.evaluate((node) => getComputedStyle(node).color), 'rgba(0, 0, 0, 0)')
    assert.equal(await page.getByRole('button', { name: 'Остановить генерацию' }).count(), 0)
    await tail.waitFor({ state: 'detached', timeout: 2500 })
    await page.getByText(animated, { exact: true }).waitFor()
    await page.reload()
    await page.getByText(animated, { exact: true }).waitFor()
    assert.equal(await tail.count(), 0, 'Opening history must not replay typing')

    await sendReply(
      'Хочу перевести себе деньги',
      'clarification',
      { missing: ['amount'] },
      'Укажите сумму перевода на личный счёт в BYN.',
    )
    await page.locator('.question .typing-tail').waitFor()
    await tail.waitFor({ state: 'detached', timeout: 2500 })

    const npd = 'НПД — отдельный режим. Базовая ставка составляет 10%, в отдельных случаях применяется 20%.'
    await sendReply(
      'Какая ставка налога на профессиональный доход?',
      'legal_answer',
      fixture('legal_answer'),
      npd,
    )
    const npdCard = page.locator('.response').last()
    await npdCard.locator('.message-text .typing-tail').waitFor()
    await npdCard.getByRole('heading', { name: 'Источники' }).waitFor()
    await tail.waitFor({ state: 'detached', timeout: 2500 })

    await page.emulateMedia({ reducedMotion: 'reduce' })
    await sendReply('Что ещё?', 'assistant_text', {}, 'Также могу объяснить результат прогноза.')
    assert.equal(await tail.count(), 0, 'Reduced motion should show the complete answer')

    console.log(
      'PASS · TL1 transport and recovery, history, legal citations, voice provenance and typing',
    )
  } finally {
    await browser?.close()
    await server.close()
  }
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
