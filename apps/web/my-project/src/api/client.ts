import { ApiError, type Adapter, type Conversation, type Message } from './types'

export const baseURL = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/bubi/v1'
).replace(/\/+$/, '')
export const demo = import.meta.env.VITE_BUBI_MODE === 'demo'
export const scope = 'bubi:' + (demo ? 'fixtures-v1' : baseURL) + ':'

const errors: Record<number, string> = {
  400: 'Сервер не смог принять запрос. Проверьте сообщение и повторите.',
  401: 'Укажите действующий токен демо-сессии в настройках.',
  403: 'У этой сессии нет доступа к диалогу.',
  404: 'Диалог недоступен. Проверьте его ID или начните новый.',
  409: 'Параметры запроса изменились. Повторите отправку сообщения.',
  422: 'Проверьте текст сообщения и ID диалога.',
}

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isB2Message(value: unknown): value is Message<'user_text' | 'clarification' | 'error'> {
  return (
    object(value) &&
    typeof value.messageId === 'string' &&
    !!value.messageId &&
    typeof value.traceId === 'string' &&
    !!value.traceId &&
    typeof value.text === 'string' &&
    Array.isArray(value.actions) &&
    object(value.data) &&
    ((value.role === 'user' && value.kind === 'user_text') ||
      (value.role === 'assistant' && (value.kind === 'clarification' || value.kind === 'error')))
  )
}

function invalidResponse(): never {
  throw new ApiError(0, 'Сервер вернул пустой или некорректный ответ. Повторите запрос.')
}

async function request(path: string, body?: unknown): Promise<unknown> {
  const token = sessionStorage.getItem(scope + 'token')
  let res: Response
  let data: unknown
  try {
    res = await fetch(baseURL + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: {
        Accept: 'application/json',
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(12000),
    })
    const raw = await res.text()
    try {
      data = JSON.parse(raw)
    } catch {
      data = null
    }
  } catch (e) {
    throw new ApiError(
      0,
      e instanceof DOMException && e.name === 'TimeoutError'
        ? 'Сервер отвечает слишком долго. Повторите запрос.'
        : 'Нет связи с сервером Буби. Проверьте подключение и повторите.',
    )
  }
  if (!res.ok) {
    const traceId = isB2Message(data) && data.kind === 'error' ? data.traceId : undefined
    throw new ApiError(
      res.status,
      errors[res.status] ?? 'Сервис временно недоступен. Повторите запрос.',
      undefined,
      traceId,
    )
  }
  return data
}

const id = encodeURIComponent
const live: Adapter = {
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
      !value.messages.every(isB2Message) ||
      value.activeDraft !== null
    )
      invalidResponse()
    return { conversationId: key, messages: value.messages, activeDraft: value.activeDraft }
  },
  async send(key, clientMessageId, text, inputMode) {
    const value = await request('/conversations/' + id(key) + '/messages', {
      clientMessageId,
      text,
      channel: 'WEB',
      inputMode,
    })
    if (!isB2Message(value) || value.role !== 'assistant') invalidResponse()
    return value
  },
}
export async function client(): Promise<Adapter> {
  return demo ? (await import('./mock')).adapter : live
}
