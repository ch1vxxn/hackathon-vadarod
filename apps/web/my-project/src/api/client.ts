import { ApiError, type Adapter, type Message } from './types'
export const baseURL = (import.meta.env.VITE_BUBI_BASE_URL || '/bubi/v1').replace(/\/$/, '')
export const demo = import.meta.env.VITE_BUBI_MODE !== 'live'
export const scope = 'bubi:' + (demo ? 'fixtures-v1' : baseURL) + ':'
async function request<T>(path: string, body?: unknown): Promise<T> {
  const token = sessionStorage.getItem(scope + 'token')
  const res = await fetch(baseURL + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      Accept: 'application/json',
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(20000),
  })
  const data = await res.json().catch(() => null)
  if (!res.ok)
    throw new ApiError(
      res.status,
      data?.text ||
        (res.status === 401
          ? 'Проверьте токен демо-сессии в настройках.'
          : 'Сервис временно недоступен. Повторите запрос.'),
      data?.data?.currentDraft,
    )
  if (!data) throw new Error('Сервер вернул пустой ответ.')
  return data as T
}
const id = encodeURIComponent
const live: Adapter = {
  create: () => request('/conversations', {}),
  read: (key) => request('/conversations/' + id(key)),
  send: (key, clientMessageId, text) =>
    request('/conversations/' + id(key) + '/messages', { clientMessageId, text, channel: 'WEB' }),
  decide: (key, actionId, version, decision) =>
    request('/drafts/' + id(key) + '/decision', { actionId, version, decision, channel: 'WEB' }),
  explain: (key) => request<Message>('/traces/' + id(key) + '/explanation'),
}
export async function client(): Promise<Adapter> {
  return demo ? (await import('./mock')).adapter : live
}
