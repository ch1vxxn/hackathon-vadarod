import fixtures from './fixtures.json'
import { scope } from './client'
import { ApiError, uid, type Adapter, type Conversation, type Kind, type Message, type Operation, type SmsChallenge } from './types'
interface Demo extends Conversation {
  replies: Record<string, Message>
  executionTimes?: Record<string, string>
}
const key = 'bubi:fixture-db:'
const read = (id: string): Demo => {
  const raw = localStorage.getItem(key + id)
  if (!raw) throw new ApiError(404, 'Демо-диалог недоступен.')
  return JSON.parse(raw)
}
const save = (c: Demo) => localStorage.setItem(key + c.conversationId, JSON.stringify(c))
function sample<K extends Kind>(kind: K, index = 0): Message<K> {
  const value = structuredClone(fixtures.filter((f) => f.kind === kind)[index]) as Message<K>
  return { ...value, messageId: uid(), traceId: uid() }
}
function findConversation(test: (c: Demo) => boolean) {
  for (const k of Object.keys(localStorage).filter((k) => k.startsWith(key))) {
    const c = read(k.slice(key.length))
    if (test(c)) return c
  }
  throw new ApiError(404, 'Данные не найдены.')
}
function recordedOperations(): Operation[] {
  const sentTimes: Record<string, string> = JSON.parse(localStorage.getItem(scope + 'sentTimes') ?? '{}')
  const operations: Operation[] = []
  for (const storageKey of Object.keys(localStorage).filter((value) => value.startsWith(key))) {
    const conversation = read(storageKey.slice(key.length))
    for (const message of conversation.messages) {
      if (message.kind !== 'payment_status' || message.data.status !== 'accepted') continue
      const { documentId, draftId } = message.data
      const executedAt = conversation.executionTimes?.[message.messageId] ?? sentTimes[message.messageId]
      const draft = conversation.messages.findLast((item) => item.kind === 'draft' && item.data.draftId === draftId)
      if (!documentId || !executedAt || draft?.kind !== 'draft') continue
      const { amount, currency, recipientName, purpose } = draft.data
      operations.push({ documentId, executedAt, amount, currency, recipientName, purpose })
    }
  }
  return operations
}
const demoCodes = new Map<string, SmsChallenge & { version: number }>()
export const adapter: Adapter = {
  async recentOperations() {
    const now = Date.now()
    const cutoff = now - 48 * 60 * 60 * 1000
    return recordedOperations()
      .filter(({ executedAt }) => {
        const time = Date.parse(executedAt)
        return cutoff <= time && time <= now
      })
      .sort((a, b) => Date.parse(b.executedAt) - Date.parse(a.executedAt) || b.documentId - a.documentId)
      .slice(0, 20)
  },
  async requestSms(id, version) {
    findConversation((c) => c.activeDraft?.draftId === id && c.activeDraft.version === version)
    const previous = demoCodes.get(id)
    const now = Date.now()
    if (previous?.version === version && Date.parse(previous.resendAt) > now)
      throw new ApiError(429, 'Подождите 30 секунд перед повторной отправкой.')
    const challenge = {
      version, challengeId: uid(), maskedPhone: '•••• 0138', demo: true,
      expiresAt: new Date(now + 180_000).toISOString(),
      resendAt: new Date(now + 30_000).toISOString(),
    }
    demoCodes.set(id, challenge)
    return challenge
  },
  async create() {
    const conversationId = uid()
    save({ conversationId, messages: [], activeDraft: null, replies: {} })
    return { conversationId }
  },
  async read(id) {
    return read(id)
  },
  async send(id, clientMessageId, text, _inputMode, _draftRef, stream) {
    const c = read(id)
    stream?.accepted()
    if (c.replies[clientMessageId]) return c.replies[clientMessageId]
    const user: Message<'user_text'> = {
      messageId: clientMessageId,
      traceId: '',
      role: 'user',
      kind: 'user_text',
      data: {},
      actions: [],
      text,
    }
    c.messages.push(user)
    let answer: Message
    if (/ошибка 500/i.test(text))
      throw new ApiError(
        500,
        'Демо-сервис временно недоступен. Измените запрос или повторите позже.',
      )
    if (/справк/i.test(text) && /получ|выда|закаж|офор|официальн/i.test(text)) {
      answer = sample('error')
      answer.data = { code: 'UNSUPPORTED_OPERATION' }
      answer.text = 'Буби пока не выдаёт официальные справки.'
      answer.actions = []
    } else if (/-\d/.test(text)) {
      answer = sample('clarification')
      answer.text = 'Введите положительную сумму.'
    } else if (/прогноз|остаток|хватит|аналитик/i.test(text)) answer = sample('forecast')
    else if (/деклараци|правов/i.test(text))
      answer = sample('legal_answer', /2020/.test(text) ? 1 : 0)
    else if (/не найден|пустой/i.test(text)) {
      answer = sample('search_result')
      answer.data.items = []
      answer.text = 'Операций нет. Уточните период или контрагента.'
    } else if (/найди|найти|покажи последн/i.test(text)) {
      answer = sample('search_result')
      if (!/альф/i.test(text)) {
        answer.data.items = []
        answer.text = 'Уточните контрагента. В демо есть история оплаты Альфе.'
      }
    } else if (/альф/i.test(text) && /повтор/i.test(text)) {
      c.messages.push(sample('search_result'))
      answer = sample('draft')
      answer.data.draftId = uid()
      c.activeDraft = answer.data
    } else {
      answer = sample('clarification')
      answer.text = /зарплат|перевести себе|уплатить налог/i.test(text)
        ? 'В демо доступны повтор оплаты поставщику, прогноз и налоговая справка. Какой сценарий открыть?'
        : answer.text
    }
    c.messages.push(answer)
    c.replies[clientMessageId] = answer
    save(c)
    return answer
  },
  async decide(id, actionId, version, decision, proof) {
    const c = findConversation(
      (c) =>
        Boolean(c.replies[actionId]) ||
        c.messages.some((m) => m.kind === 'draft' && m.data.draftId === id),
    )
    if (c.replies[actionId]) return c.replies[actionId]
    if (!c.activeDraft || c.activeDraft.version !== version || c.activeDraft.draftId !== id)
      throw new ApiError(
        409,
        'Черновик изменён. Проверьте актуальное состояние.',
        c.activeDraft ?? undefined,
      )
    if (decision === 'confirm') {
      const current = demoCodes.get(id)
      if (!current || current.version !== version || current.challengeId !== proof?.challengeId ||
          Date.parse(current.expiresAt) <= Date.now())
        throw new ApiError(410, 'Код больше не действует. Запросите новый.', undefined, undefined, 'SMS_EXPIRED')
      if (proof.code !== '123456')
        throw new ApiError(400, 'Неверный код.', undefined, undefined, 'SMS_INVALID')
    }
    demoCodes.delete(id)
    const answer = sample('payment_status')
    answer.data.draftId = id
    if (decision === 'cancel') {
      answer.data.status = 'cancelled'
      delete answer.data.documentId
      answer.text = 'Вы отменили черновик.'
    } else {
      answer.data.documentId = recordedOperations().reduce(
        (next, operation) => Math.max(next, operation.documentId + 1),
        answer.data.documentId ?? 20096001,
      )
      c.executionTimes ??= {}
      c.executionTimes[answer.messageId] = new Date().toISOString()
    }
    c.messages.push(answer)
    c.activeDraft = null
    c.replies[actionId] = answer
    save(c)
    return answer
  },
  async explain(traceId) {
    const c = findConversation((c) => c.messages.some((m) => m.traceId === traceId))
    const m = c.messages.find((m) => m.traceId === traceId)!
    const a = sample('explanation')
    a.traceId = traceId
    if (m.kind !== 'forecast') {
      a.text = 'Основание ответа в демо-сценарии'
      a.data = {
        steps: [m.text],
        sources: [
          m.kind === 'legal_answer'
            ? m.data.citations.map((s) => s.title).join(', ') || 'Проверенный источник отсутствует'
            : 'Фикстура ' + m.kind,
        ],
        assumptions: ['Синтетические данные'],
      }
    }
    return a
  },
}
