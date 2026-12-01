import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { client, scope } from '../api/client'
import {
  ApiError,
  uid,
  type Conversation,
  type Draft,
  type InputMode,
  type Message,
} from '../api/types'
type Entry = { id: string; title: string }
type Attempt = { id: string; text: string; inputMode?: InputMode; sentAt?: string }
function cached<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(scope + key) || 'null') ?? fallback
  } catch {
    return fallback
  }
}
export const useChat = defineStore('chat', () => {
  const history = ref(cached<Entry[]>('history', []))
  const current = ref(cached<string>('selected', ''))
  const conversation = ref<Conversation | null>(null)
  const busy = ref(false),
    error = ref(''),
    input = ref(cached<string>('input:' + current.value, ''))
  const messages = computed(() => conversation.value?.messages ?? [])
  const sentTimes = ref(cached<Record<string, string>>('sentTimes', {}))
  const errorTraceId = ref('')
  watch(
    input,
    (text) => localStorage.setItem(scope + 'input:' + current.value, JSON.stringify(text)),
    { flush: 'sync' },
  )
  function select(id: string) {
    current.value = id
    localStorage.setItem(scope + 'selected', JSON.stringify(id))
    input.value = cached('input:' + id, '')
    conversation.value = null
    error.value = ''
  }
  function forgetUnavailable(id: string) {
    history.value = history.value.filter((entry) => entry.id !== id)
    localStorage.setItem(scope + 'history', JSON.stringify(history.value))
    if (current.value === id) {
      const draft = input.value
      select('')
      if (draft) input.value = draft
    }
  }
  function isUnavailable(error: unknown) {
    return (
      error instanceof ApiError && error.status === 404 && error.code === 'CONVERSATION_NOT_FOUND'
    )
  }
  async function run(job: () => Promise<void>) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    errorTraceId.value = ''
    try {
      await job()
    } catch (e) {
      errorTraceId.value = e instanceof ApiError ? (e.traceId ?? '') : ''
      error.value =
        e instanceof ApiError
          ? e.message
          : 'Не удалось получить ответ. Проверьте связь и повторите.'
    } finally {
      busy.value = false
    }
  }
  async function reload() {
    if (current.value) conversation.value = await (await client()).read(current.value)
  }
  async function open(id: string, restoring = false) {
    await run(async () => {
      let data: Conversation
      try {
        data = await (await client()).read(id)
      } catch (error) {
        if (!isUnavailable(error)) throw error
        forgetUnavailable(id)
        if (!restoring) throw error
        return
      }
      select(id)
      conversation.value = data
      explanation.value = null
      remember(id, data.messages.find((m) => m.role === 'user')?.text || 'Новый диалог')
    })
  }
  function fresh() {
    if (!busy.value) {
      select('')
      input.value = ''
      explanation.value = null
    }
  }
  function remember(id: string, title: string) {
    history.value = [{ id, title }, ...history.value.filter((h) => h.id !== id)]
    localStorage.setItem(scope + 'history', JSON.stringify(history.value))
  }
  async function send(mode?: InputMode) {
    const text = input.value.trim()
    if (!text) return
    await run(async () => {
      const api = await client()
      for (let attemptNumber = 0; attemptNumber < 2; attemptNumber++) {
        const existing = current.value
        if (!existing) {
          const { conversationId } = await api.create()
          localStorage.removeItem(scope + 'input:')
          select(conversationId)
          input.value = text
          remember(conversationId, text)
        }
        const key = 'pending:' + current.value
        const previous = cached<Attempt | null>(key, null)
        const inputMode =
          mode ?? (previous?.text === text ? previous.inputMode : undefined) ?? 'text'
        const attempt =
          previous?.text === text && (previous.inputMode ?? 'text') === inputMode
            ? previous
            : { text, id: uid(), inputMode, sentAt: new Date().toISOString() }
        localStorage.setItem(scope + key, JSON.stringify(attempt))
        let reply: Message
        try {
          reply = await api.send(current.value, attempt.id, text, inputMode)
        } catch (error) {
          if (error instanceof ApiError && error.status === 409)
            localStorage.removeItem(scope + key)
          if (existing && attemptNumber === 0 && isUnavailable(error)) {
            forgetUnavailable(existing)
            continue
          }
          throw error
        }
        await reload()
        const userMessage = messages.value.find(
          (message) =>
            message.role === 'user' &&
            (message.traceId === reply.traceId || message.messageId === attempt.id),
        )
        if (userMessage && attempt.sentAt) {
          sentTimes.value[userMessage.messageId] = attempt.sentAt
          localStorage.setItem(scope + 'sentTimes', JSON.stringify(sentTimes.value))
        }
        localStorage.removeItem(scope + key)
        input.value = ''
        return
      }
    })
  }
  async function decide(draft: Draft, decision: 'confirm' | 'cancel') {
    if (conversation.value?.activeDraft?.draftId !== draft.draftId) return
    await run(async () => {
      const api = await client()
      if (!api.decide) return
      const key = scope + 'action:' + draft.draftId + ':' + draft.version
      const pending = JSON.parse(localStorage.getItem(key) || 'null') as {
        id: string
        decision: string
      } | null
      if (pending && pending.decision !== decision) {
        await reload()
        throw new ApiError(409, 'Уточните результат предыдущего решения, повторив его.')
      }
      const id = pending?.id ?? uid()
      localStorage.setItem(key, JSON.stringify({ id, decision }))
      try {
        await api.decide(draft.draftId, id, draft.version, decision)
        await reload()
        localStorage.removeItem(key)
      } catch (e) {
        await reload().catch(() => {})
        if (
          !(e instanceof ApiError) &&
          conversation.value?.messages.some(
            (m) => m.kind === 'payment_status' && m.data.draftId === draft.draftId,
          ) &&
          conversation.value.activeDraft?.draftId !== draft.draftId
        ) {
          localStorage.removeItem(key)
          return
        }
        if (e instanceof ApiError && e.status === 409) {
          if (conversation.value && e.currentDraft) conversation.value.activeDraft = e.currentDraft
          localStorage.removeItem(key)
        }
        throw e
      }
    })
  }
  const explanation = ref<Message | null>(null)
  async function explain(trace: string) {
    explanation.value = null
    await run(async () => {
      const api = await client()
      if (api.explain) explanation.value = await api.explain(trace)
    })
  }
  return {
    history,
    current,
    conversation,
    messages,
    sentTimes,
    input,
    busy,
    error,
    errorTraceId,
    open,
    fresh,
    send,
    decide,
    explain,
    explanation,
  }
})
