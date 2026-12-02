import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { client, scope } from '../api/client'
import {
  ApiError,
  uid,
  type Conversation,
  type Draft,
  type DraftRef,
  type InputMode,
  type Message,
  type SmsProof,
} from '../api/types'
type Entry = { id: string; title: string }
type Attempt = {
  id: string
  text: string
  draftRef?: DraftRef
  inputMode?: InputMode
  sentAt?: string
}
type Composer = { text: string; mode: InputMode }
type Decision = { id: string; decision: 'confirm' | 'cancel' }
function cached<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(scope + key) || 'null') ?? fallback
  } catch {
    return fallback
  }
}
function readComposer(id: string): Composer {
  const saved = cached<Composer | string>('input:' + id, '')
  if (typeof saved === 'string') return { text: saved, mode: saved ? 'voice' : 'text' }
  return { text: saved.text, mode: saved.mode === 'text' ? 'text' : 'voice' }
}
export const useChat = defineStore('chat', () => {
  const history = ref(cached<Entry[]>('history', []))
  const current = ref(cached<string>('selected', ''))
  const conversation = ref<Conversation | null>(null)
  const busy = ref(false),
    error = ref(''),
    input = ref(readComposer(current.value).text)
  const inputMode = ref<InputMode>(readComposer(current.value).mode)
  const messages = computed(() => conversation.value?.messages ?? [])
  const sentTimes = ref(cached<Record<string, string>>('sentTimes', {}))
  function rememberTime(message: Message, time = new Date().toISOString()) {
    if (sentTimes.value[message.messageId]) return
    sentTimes.value[message.messageId] = time
    localStorage.setItem(scope + 'sentTimes', JSON.stringify(sentTimes.value))
  }
  const voiceMessages = ref(cached<Record<string, boolean>>('voiceMessages', {}))
  const staleVersions = ref(cached<Record<string, number>>('staleVersions', {}))
  const activeDraftMessage = computed(() => {
    const active = conversation.value?.activeDraft
    if (
      !active ||
      (active.status && active.status !== 'pending_confirmation') ||
      active.version <= (staleVersions.value[active.draftId] ?? 0)
    )
      return
    const latest = messages.value.findLast(
      (m): m is Message<'draft'> => m.kind === 'draft' && m.data.draftId === active.draftId,
    )
    if (latest?.data.version === active.version) return latest
  })
  const errorTraceId = ref('')
  function saveComposer() {
    localStorage.setItem(
      scope + 'input:' + current.value,
      JSON.stringify({ text: input.value, mode: inputMode.value }),
    )
  }
  watch(input, saveComposer, { flush: 'sync' })
  function setComposer(text: string, mode: InputMode) {
    inputMode.value = mode
    input.value = text
    saveComposer()
  }
  function select(id: string) {
    const draft = readComposer(id)
    current.value = id
    localStorage.setItem(scope + 'selected', JSON.stringify(id))
    setComposer(draft.text, draft.mode)
    conversation.value = null
    error.value = ''
  }
  function forgetUnavailable(id: string) {
    history.value = history.value.filter((entry) => entry.id !== id)
    localStorage.setItem(scope + 'history', JSON.stringify(history.value))
    if (current.value === id) {
      const draft = { text: input.value, mode: inputMode.value }
      select('')
      if (draft.text || draft.mode === 'voice') setComposer(draft.text, draft.mode)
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
      setComposer('', 'text')
      explanation.value = null
    }
  }
  function remember(id: string, title: string) {
    history.value = [{ id, title }, ...history.value.filter((h) => h.id !== id)]
    localStorage.setItem(scope + 'history', JSON.stringify(history.value))
  }
  async function send() {
    const text = input.value.trim()
    if (!text) return
    const mode = inputMode.value
    await run(async () => {
      const api = await client()
      for (let attemptNumber = 0; attemptNumber < 2; attemptNumber++) {
        const existing = current.value
        if (!existing) {
          const { conversationId } = await api.create()
          setComposer('', 'text')
          select(conversationId)
          setComposer(text, mode)
          remember(conversationId, text)
        }
        const key = 'pending:' + current.value
        const previous = cached<Attempt | null>(key, null)
        const inputMode =
          mode === 'voice' || (previous?.text === text && previous.inputMode === 'voice')
            ? 'voice'
            : 'text'
        const card = activeDraftMessage.value
        const command = text
          .toLowerCase()
          .replace(/[.!]+$/, '')
          .trim()
        const isConfirm = ['да', 'да, подтверждаю', 'подтверждаю'].includes(command)
        const isCancel = ['нет', 'нет, отменяю'].includes(command)
        const draftRef =
          inputMode === 'text' &&
          card &&
          ((isConfirm && card.actions.includes('confirm')) ||
            (isCancel && card.actions.includes('cancel')))
            ? { draftId: card.data.draftId, version: card.data.version }
            : undefined
        const attempt =
          previous?.text === text && (previous.inputMode ?? 'text') === inputMode
            ? previous
            : { text, id: uid(), inputMode, draftRef, sentAt: new Date().toISOString() }
        localStorage.setItem(scope + key, JSON.stringify(attempt))
        let reply: Message
        try {
          reply = await api.send(current.value, attempt.id, text, inputMode, attempt.draftRef)
          rememberTime(reply)
        } catch (error) {
          if (error instanceof ApiError && error.status === 409) {
            localStorage.removeItem(scope + key)
            if (attempt.draftRef) await reload()
          }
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
          rememberTime(userMessage, attempt.sentAt)
        }
        if (userMessage) {
          voiceMessages.value[userMessage.messageId] = inputMode === 'voice'
          localStorage.setItem(scope + 'voiceMessages', JSON.stringify(voiceMessages.value))
        }
        localStorage.removeItem(scope + key)
        setComposer('', 'text')
        return
      }
    })
  }
  async function decide(draft: Draft, decision: 'confirm' | 'cancel', proof?: SmsProof) {
    const isCurrent = () =>
      conversation.value?.activeDraft?.draftId === draft.draftId &&
      conversation.value.activeDraft.version === draft.version
    const allowed = () => isCurrent() && activeDraftMessage.value?.actions.includes(decision)
    if (!allowed()) return
    await run(async () => {
      const api = await client()
      const key = 'action:' + draft.draftId + ':' + draft.version
      const pending = cached<Decision | null>(key, null)
      const clear = () => localStorage.removeItem(scope + key)
      if (pending) {
        await reload()
        if (!isCurrent()) {
          if (!hasProcessingStatus(draft.draftId, draft.version)) clear()
          if (hasFinalDraftStatus(draft.draftId)) return
          throw new ApiError(409, 'Черновик изменился. Проверьте актуальные данные.')
        }
        if (!allowed())
          throw new ApiError(409, 'Действие больше недоступно. Проверьте обновлённый черновик.')
        if (pending.decision !== decision)
          throw new ApiError(409, 'Уточните результат предыдущего решения, повторив его.')
      }
      const id = pending?.id ?? uid()
      localStorage.setItem(scope + key, JSON.stringify({ id, decision }))
      try {
        const reply = await api.decide(draft.draftId, id, draft.version, decision, proof)
        rememberTime(reply)
        if (reply.kind === 'payment_status' && reply.data.status === 'processing') {
          await reload()
          return
        }
      } catch (e) {
        const refreshed = await reload().then(
          () => true,
          () => false,
        )
        if (refreshed && hasFinalDraftStatus(draft.draftId)) {
          clear()
          return
        }
        if (e instanceof ApiError && e.code?.startsWith('SMS_')) {
          clear()
          throw e
        }
        if (e instanceof ApiError && e.status === 409) {
          if (
            e.code === 'STALE_VERSION' ||
            (e.currentDraft?.draftId === draft.draftId && e.currentDraft.version > draft.version)
          ) {
            staleVersions.value[draft.draftId] = Math.max(
              staleVersions.value[draft.draftId] ?? 0,
              e.currentDraft?.draftId === draft.draftId
                ? Math.max(draft.version, e.currentDraft.version - 1)
                : draft.version,
            )
            localStorage.setItem(scope + 'staleVersions', JSON.stringify(staleVersions.value))
          }
          if (
            conversation.value?.activeDraft?.draftId === draft.draftId &&
            e.currentDraft?.draftId === draft.draftId &&
            e.currentDraft.version > conversation.value.activeDraft.version
          )
            conversation.value.activeDraft = e.currentDraft
          if (!isCurrent()) {
            clear()
            throw new ApiError(
              409,
              'Черновик изменился. Проверьте данные и выберите действие снова.',
              undefined,
              e.traceId,
            )
          }
          throw new ApiError(
            409,
            'Сервер вернул конфликт решения. Обновите диалог и проверьте историю операций.',
            undefined,
            e.traceId,
          )
        }
        if (e instanceof ApiError && [400, 403, 404, 422].includes(e.status)) clear()
        throw e
      }
      await reload()
      if (isCurrent())
        throw new ApiError(
          409,
          'Результат решения пока не появился в истории. Обновите диалог и проверьте его.',
        )
      clear()
    })
  }
  function hasProcessingStatus(id: string, version: number) {
    return messages.value.some(
      (m) =>
        m.kind === 'payment_status' &&
        m.data.draftId === id &&
        m.data.version === version &&
        m.data.status === 'processing',
    )
  }
  async function retryDecision(message: Message<'payment_status'>) {
    await run(async () => {
      await reload()
      const saved = messages.value.find((m) => m.messageId === message.messageId)
      if (
        saved?.kind !== 'payment_status' ||
        saved.data.status !== 'processing' ||
        !saved.actions.includes('retry')
      )
        return
      const { draftId, version } = saved.data
      if (version === undefined) throw new ApiError(409, 'В истории отсутствует версия решения.')
      const key = 'action:' + draftId + ':' + version
      const original = cached<Decision | null>(key, null)
      if (!original)
        throw new ApiError(409, 'Исходное кнопочное решение недоступно. Проверьте статус операции.')
      try {
        const reply = await (
          await client()
        ).decide(draftId, original.id, version, original.decision)
        rememberTime(reply)
        await reload()
        if (reply.kind === 'payment_status' && reply.data.status !== 'processing')
          localStorage.removeItem(scope + key)
      } catch (error) {
        await reload().catch(() => {})
        if (hasFinalDraftStatus(draftId)) {
          localStorage.removeItem(scope + key)
          return
        }
        throw error
      }
    })
  }
  function hasFinalDraftStatus(draftId: string) {
    return (
      conversation.value?.activeDraft?.draftId !== draftId &&
      messages.value.some(
        (message) =>
          message.kind === 'payment_status' &&
          message.data.draftId === draftId &&
          message.data.status !== 'processing',
      )
    )
  }
  const explanation = ref<{ messageId: string; reply: Message<'explanation'> } | null>(null)
  async function explain(message: Message) {
    await run(async () => {
      if (explanation.value?.messageId === message.messageId) {
        explanation.value = null
        return
      }
      explanation.value = null
      const api = await client()
      explanation.value = {
        messageId: message.messageId,
        reply: await api.explain(message.traceId),
      }
    })
  }
  return {
    history,
    current,
    conversation,
    activeDraftMessage,
    messages,
    sentTimes,
    voiceMessages,
    input,
    inputMode,
    busy,
    error,
    errorTraceId,
    open,
    fresh,
    setComposer,
    send,
    decide,
    retryDecision,
    explain,
    explanation,
  }
})
