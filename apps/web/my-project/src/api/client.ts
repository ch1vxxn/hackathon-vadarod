import {
  ApiError,
  type Action,
  type Adapter,
  type Conversation,
  type Draft,
  type GenerationStream,
  type Message,
  type Operation,
} from './types'
import { readEvents } from './sse'

export const baseURL = (import.meta.env.VITE_API_BASE_URL || '/bubi/v1').replace(/\/+$/, '')
export const demo = import.meta.env.VITE_BUBI_MODE === 'demo'
const storageURL = baseURL === '/bubi/v1' ? 'http://localhost:8000/bubi/v1' : baseURL
export const scope = 'bubi:' + (demo ? 'fixtures-v1' : storageURL) + ':'

const errors: Record<number, string> = {
  400: 'Сервер не смог принять запрос. Проверьте сообщение и повторите.',
  401: 'Демо-сессия недоступна. Проверьте подключение сервера Буби.',
  403: 'У этой сессии нет доступа к диалогу.',
  404: 'Диалог недоступен. Проверьте его ID или начните новый.',
  409: 'Параметры запроса изменились. Повторите отправку сообщения.',
  422: 'Проверьте текст сообщения и ID диалога.',
}

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

const actions: readonly Action[] = ['confirm', 'cancel', 'explain', 'retry']
const string = (value: unknown): value is string => typeof value === 'string'
const nonEmpty = (value: unknown): value is string => string(value) && value.length > 0
const integer = (value: unknown): value is number => Number.isSafeInteger(value)
const decimalAmount = (value: unknown): value is string =>
  string(value) && /^-?\d+(?:\.\d{1,2})?$/.test(value)

function arrayOf<T>(value: unknown, item: (value: unknown) => value is T): value is T[] {
  return Array.isArray(value) && value.every(item)
}

function optional(value: unknown, check: (value: unknown) => boolean): boolean {
  return value === undefined || check(value)
}

function nullable(value: unknown, check: (value: unknown) => boolean): boolean {
  return value === null || check(value)
}

function isDraft(value: unknown): value is Draft {
  return (
    object(value) &&
    nonEmpty(value.draftId) &&
    integer(value.version) &&
    value.version >= 1 &&
    decimalAmount(value.amount) &&
    nonEmpty(value.currency) &&
    nonEmpty(value.payerAccount) &&
    nonEmpty(value.recipientName) &&
    nonEmpty(value.recipientAccount) &&
    string(value.purpose) &&
    nullable(value.commission, decimalAmount) &&
    optional(value.recipientUnp, string) &&
    optional(value.recipientBic, string) &&
    (value.sourceDocumentId === null || optional(value.sourceDocumentId, integer)) &&
    optional(value.availableBalance, decimalAmount)
  )
}

function isSearchItem(value: unknown): value is Message<'search_result'>['data']['items'][number] {
  return (
    object(value) &&
    integer(value.documentId) &&
    nonEmpty(value.date) &&
    decimalAmount(value.amount) &&
    nonEmpty(value.currency) &&
    string(value.purpose) &&
    nonEmpty(value.status) &&
    optional(value.recipientName, string)
  )
}

function isCandidate(value: unknown): value is { name: string; unp: string } {
  return object(value) && nonEmpty(value.name) && nonEmpty(value.unp)
}

function isForecastItem(value: unknown): value is Message<'forecast'>['data']['items'][number] {
  return (
    object(value) &&
    nonEmpty(value.date) &&
    decimalAmount(value.amount) &&
    nonEmpty(value.source) &&
    optional(value.label, string) &&
    optional(value.estimated, (item) => typeof item === 'boolean')
  )
}

function isDeficit(value: unknown): boolean {
  return object(value) && nonEmpty(value.date) && decimalAmount(value.amount)
}

function isIncomeScenario(value: unknown): boolean {
  return (
    object(value) &&
    arrayOf(value.items, isForecastItem) &&
    decimalAmount(value.remaining) &&
    nullable(value.firstDeficit, isDeficit)
  )
}

function isForecast(value: Record<string, unknown>): boolean {
  return (
    nonEmpty(value.asOf) &&
    nonEmpty(value.until) &&
    nonEmpty(value.currency) &&
    decimalAmount(value.balance) &&
    decimalAmount(value.remaining) &&
    arrayOf(value.items, isForecastItem) &&
    nullable(value.commission, decimalAmount) &&
    optional(value.account, nonEmpty) &&
    optional(value.assumptions, (item) => arrayOf(item, string)) &&
    optional(value.unknownExpenses, (item) => arrayOf(item, string)) &&
    optional(value.firstDeficit, (item) => nullable(item, isDeficit)) &&
    optional(value.incomeScenario, (item) => nullable(item, isIncomeScenario))
  )
}

function isLegalClaim(value: unknown): value is Message<'legal_answer'>['data']['claims'][number] {
  return object(value) && nonEmpty(value.text) && arrayOf(value.sourceIds, nonEmpty)
}

function isLegalCitation(
  value: unknown,
): value is Message<'legal_answer'>['data']['citations'][number] {
  return (
    object(value) &&
    nonEmpty(value.id) &&
    nonEmpty(value.title) &&
    nonEmpty(value.locator) &&
    nonEmpty(value.asOf) &&
    string(value.url) &&
    string(value.excerpt)
  )
}

function isLiveMessage(value: unknown): value is Message {
  if (
    !object(value) ||
    !nonEmpty(value.messageId) ||
    !nonEmpty(value.traceId) ||
    !string(value.text) ||
    !arrayOf(value.actions, (item): item is Action => actions.some((action) => action === item)) ||
    !object(value.data)
  )
    return false
  if (value.role === 'user') return value.kind === 'user_text'
  if (value.role !== 'assistant') return false
  const data = value.data
  switch (value.kind) {
    case 'assistant_text':
      return true
    case 'clarification':
      return (
        arrayOf(data.missing, string) &&
        optional(data.accounts, (item) => arrayOf(item, nonEmpty)) &&
        optional(data.suggestedAccount, (item) => nullable(item, nonEmpty)) &&
        optional(data.candidates, (item) => arrayOf(item, isCandidate)) &&
        optional(data.items, (item) => arrayOf(item, isSearchItem)) &&
        optional(data.sourceDocumentId, (item) => nullable(item, integer)) &&
        optional(data.deficit, decimalAmount) &&
        optional(data.currency, nonEmpty)
      )
    case 'error':
      return nonEmpty(data.code) && optional(data.currentDraft, isDraft)
    case 'search_result':
      return arrayOf(data.items, isSearchItem)
    case 'draft':
      return isDraft(data)
    case 'forecast':
      return isForecast(data)
    case 'payment_status':
      return (
        nonEmpty(data.draftId) &&
        nonEmpty(data.status) &&
        optional(data.version, integer) &&
        optional(data.documentId, (id) => nullable(id, integer))
      )
    case 'explanation':
      return (
        arrayOf(data.steps, string) &&
        arrayOf(data.sources, string) &&
        arrayOf(data.assumptions, string)
      )
    case 'legal_answer':
      return (
        ['supported', 'needs_context', 'insufficient_sources'].some(
          (status) => status === data.status,
        ) &&
        nonEmpty(data.asOf) &&
        arrayOf(data.claims, isLegalClaim) &&
        arrayOf(data.citations, isLegalCitation) &&
        optional(data.forecast, (f) => object(f) && isForecast(f))
      )
    default:
      return false
  }
}

function invalidResponse(): never {
  throw new ApiError(0, 'Сервер вернул пустой или некорректный ответ. Повторите запрос.')
}

function parseJSON(raw: string): unknown {
  try {
    return JSON.parse(raw)
  } catch {
    return null
  }
}

async function readResponse(res: Response, missingMessage?: string): Promise<unknown> {
  const data = parseJSON(await res.text())
  if (!res.ok) {
    const error = isLiveMessage(data) && data.kind === 'error' ? data : undefined

    throw new ApiError(
      res.status,
      (res.status === 404 ? missingMessage : undefined) ??
        (error?.data.code.startsWith('SMS_') ? error.text : undefined) ??
        errors[res.status] ??
        'Сервис временно недоступен. Повторите запрос.',
      error?.data.currentDraft,
      error?.traceId,
      error?.data.code,
    )
  }
  return data
}

async function readGeneration(
  res: Response,
  stream: GenerationStream,
  refreshTimeout: () => void,
): Promise<Message> {
  const traceId = res.headers.get('X-Bubi-Trace-Id')
  if (!res.body || !traceId) invalidResponse()
  stream.start(traceId)
  for await (const frame of readEvents(res.body)) {
    stream.signal.throwIfAborted()
    if (!['thinking_summary', 'token', 'done', 'error'].includes(frame.event)) continue
    refreshTimeout()
    const data = parseJSON(frame.data)
    if (!object(data)) invalidResponse()
    switch (frame.event) {
      case 'thinking_summary':
        if (!string(data.text) || (data.mode !== 'append' && data.mode !== 'replace'))
          invalidResponse()
        stream.update({ type: 'thinking_summary', text: data.text, mode: data.mode })
        break
      case 'token':
        if (!string(data.text)) invalidResponse()
        stream.update({ type: 'token', text: data.text })
        break
      case 'done':
        if (
          !isLiveMessage(data.message) ||
          data.message.role !== 'assistant' ||
          data.message.traceId !== traceId
        )
          invalidResponse()
        return data.message
      case 'error':
        throw new ApiError(
          0,
          'Не удалось завершить генерацию. Повторите запрос.',
          undefined,
          traceId,
        )
    }
  }
  throw new ApiError(0, 'Поток ответа прервался. Повторите запрос.', undefined, traceId)
}

async function request(
  path: string,
  body?: unknown,
  missingMessage?: string,
  stream?: GenerationStream,
): Promise<unknown> {
  const deadline = new AbortController()
  let timeout = AbortSignal.timeout(20000)
  const expire = () => deadline.abort(timeout.reason)
  timeout.addEventListener('abort', expire, { once: true })
  const refreshTimeout = () => {
    timeout.removeEventListener('abort', expire)
    timeout = AbortSignal.timeout(20000)
    timeout.addEventListener('abort', expire, { once: true })
  }
  const signal = stream ? AbortSignal.any([stream.signal, deadline.signal]) : deadline.signal
  try {
    const pending = fetch(baseURL + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: {
        Accept: stream ? 'text/event-stream, application/json;q=0.9' : 'application/json',
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
    stream?.accepted()
    const res = await pending
    stream?.signal.throwIfAborted()
    const mediaType = res.headers.get('Content-Type')?.split(';')[0]?.trim().toLowerCase()
    if (stream && res.ok && mediaType === 'text/event-stream') {
      refreshTimeout()
      try {
        return await readGeneration(res, stream, refreshTimeout)
      } catch (error) {
        deadline.abort()
        throw error
      }
    }
    return await readResponse(res, missingMessage)
  } catch (e) {
    stream?.signal.throwIfAborted()
    if (e instanceof ApiError) throw e
    throw new ApiError(
      0,
      deadline.signal.aborted
        ? 'Сервер отвечает слишком долго. Повторите запрос.'
        : 'Нет связи с сервером Буби. Проверьте подключение и повторите.',
    )
  } finally {
    timeout.removeEventListener('abort', expire)
  }
}

const id = encodeURIComponent
const live: Adapter = {
  async recentOperations() {
    const value = await request('/operations', undefined, 'История операций недоступна.')
    if (!arrayOf(value, isOperation)) invalidResponse()
    return value
  },
  async create() {
    const value = await request('/conversations', {})
    if (!object(value) || typeof value.conversationId !== 'string' || !value.conversationId)
      invalidResponse()
    return { conversationId: value.conversationId }
  },
  async read(key): Promise<Conversation> {
    const value = await request('/conversations/' + id(key))
    if (
      !object(value) ||
      value.conversationId !== key ||
      !Array.isArray(value.messages) ||
      !value.messages.every(isLiveMessage) ||
      (value.activeDraft !== null && !isDraft(value.activeDraft))
    )
      invalidResponse()
    return { conversationId: key, messages: value.messages, activeDraft: value.activeDraft }
  },
  async send(key, clientMessageId, text, inputMode, draftRef, stream) {
    const value = await request(
      '/conversations/' + id(key) + '/messages',
      { clientMessageId, text, channel: 'WEB', inputMode, draftRef },
      undefined,
      stream,
    )
    if (!isLiveMessage(value) || value.role !== 'assistant') invalidResponse()
    return value
  },
  async requestSms(draftId, version) {
    const value = await request('/drafts/' + id(draftId) + '/sms', { version })
    if (
      !object(value) ||
      !nonEmpty(value.challengeId) ||
      !nonEmpty(value.maskedPhone) ||
      !string(value.expiresAt) || !Number.isFinite(Date.parse(value.expiresAt)) ||
      !string(value.resendAt) || !Number.isFinite(Date.parse(value.resendAt)) ||
      typeof value.demo !== 'boolean'
    ) invalidResponse()
    return {
      challengeId: value.challengeId, maskedPhone: value.maskedPhone,
      expiresAt: value.expiresAt, resendAt: value.resendAt, demo: value.demo,
    }
  },
  async decide(draftId, actionId, version, decision, proof) {
    const value = await request(
      '/drafts/' + id(draftId) + '/decision',
      { actionId, version, decision, channel: 'WEB', ...proof },
      'Решение по этому черновику недоступно. Обновите диалог и проверьте черновик.',
    )
    if (!isLiveMessage(value) || value.kind !== 'payment_status' || value.data.draftId !== draftId)
      invalidResponse()
    return value
  },
  async explain(traceId) {
    const value = await request(
      '/traces/' + id(traceId) + '/explanation',
      undefined,
      'Для этого ответа объяснение недоступно.',
    )
    if (!isLiveMessage(value) || value.kind !== 'explanation' || value.traceId !== traceId)
      invalidResponse()
    return value
  },
}
export interface BankDocument {
  id: number
  status: { name: string }
  attributes: { enumName: string; value: string | null }[]
}

function isOperation(value: unknown): value is Operation {
  return (
    object(value) &&
    integer(value.documentId) &&
    string(value.executedAt) &&
    Number.isFinite(Date.parse(value.executedAt)) &&
    decimalAmount(value.amount) &&
    nullable(value.currency, string) &&
    nullable(value.recipientName, string) &&
    nullable(value.purpose, string)
  )
}

function isBankDocument(value: unknown): value is BankDocument {
  return (
    object(value) &&
    integer(value.id) &&
    object(value.status) &&
    nonEmpty(value.status.name) &&
    arrayOf(value.attributes, (item): item is BankDocument['attributes'][number] =>
      object(item) && nonEmpty(item.enumName) && nullable(item.value, string),
    )
  )
}

export async function readBankDocuments(offset: number, limit: number): Promise<BankDocument[]> {
  const value = await request(
    '/documents?' + new URLSearchParams({ offset: String(offset), limit: String(limit) }),
    undefined,
    'Документы недоступны. Повторите запрос.',
  )
  if (!arrayOf(value, isBankDocument)) invalidResponse()
  return value
}

export async function client(): Promise<Adapter> {
  return demo ? (await import('./mock')).adapter : live
}
