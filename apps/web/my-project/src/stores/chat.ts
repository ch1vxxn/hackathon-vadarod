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
type GenerationPhase = 'idle' | 'thinking' | 'streaming' | 'stopping' | 'completed' | 'error'
type Turn = {
  id: string
  anchor?: string
  traceId: string
  text: string
  answer: string
  phase: Exclude<GenerationPhase, 'idle'>
}
type TranscriptItem =
  | { id: string; message: Message; index: number }
  | { id: string; turn: Turn; showPrompt: boolean; showAnswer: boolean }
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
  const streamingTurn = ref<Turn>()
  const latestTextReply = ref<{ messageId: string; turnId?: string }>()
  const pendingTextTurnId = ref<string>()
  const savedTurns = ref(cached<Record<string, Turn[]>>('streamed-turns', {}))
  let streamController: AbortController | undefined
  let sending: Promise<void> | undefined
  const generationPhase = computed(() => streamingTurn.value?.phase ?? 'idle')
  const thinking = computed(
    () => generationPhase.value === 'thinking' || generationPhase.value === 'streaming',
  )
  const canStop = computed(() => thinking.value && streamController !== undefined)
  const canSwitch = computed(() => !busy.value || canStop.value)
  const transcript = computed<TranscriptItem[]>(() => {
    const items: TranscriptItem[] = messages.value.map((message, index) => ({
      id: message.messageId,
      message,
      index,
    }))
    const active = streamingTurn.value
    const turns = (savedTurns.value[current.value] ?? []).filter((turn) => turn.id !== active?.id)
    if (active) turns.push(active)
    for (const turn of turns) {
      const reply = items.findIndex(
        (item) =>
          'message' in item &&
          item.message.role === 'assistant' &&
          turn.traceId &&
          item.message.traceId === turn.traceId,
      )
      const prompt = items.findIndex(
        (item) =>
          'message' in item &&
          item.message.role === 'user' &&
          turn.traceId &&
          item.message.traceId === turn.traceId,
      )
      const anchor = items.findIndex((item) => item.id === turn.anchor)
      const index = reply >= 0 ? reply : prompt >= 0 ? prompt + 1 : anchor + 1
      items.splice(index, 0, {
        id: 'turn:' + turn.id,
        turn,
        showPrompt: prompt < 0,
        showAnswer: reply < 0 && turn.id !== pendingTextTurnId.value,
      })
    }
    return items
  })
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
    try {
      localStorage.setItem(
        scope + 'input:' + current.value,
        JSON.stringify({ text: input.value, mode: inputMode.value }),
      )
    } catch {
      // The visible draft is still available when browser storage is full.
    }
  }
  watch(input, saveComposer, { flush: 'sync' })
  function setComposer(text: string, mode: InputMode) {
    inputMode.value = mode
    input.value = text
    saveComposer()
  }
  function select(id: string, draft = readComposer(id)) {
    latestTextReply.value = undefined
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
    if (canStop.value) {
      stop()
      await sending
    }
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
  async function fresh() {
    if (canStop.value) {
      stop()
      await sending
    }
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
  function stop() {
    if (!streamingTurn.value || !canStop.value) return
    streamingTurn.value.phase = 'stopping'
    streamController?.abort()
  }
  function saveTurn(id: string, attemptId: string, turn?: Turn) {
    const turns = savedTurns.value[id] ?? []
    const index = turns.findIndex((entry) => entry.id === attemptId)
    if (index >= 0) turns.splice(index, 1, ...(turn ? [turn] : []))
    else if (turn) turns.push(turn)
    if (turns.length) savedTurns.value[id] = turns
    else delete savedTurns.value[id]
    try {
      localStorage.setItem(scope + 'streamed-turns', JSON.stringify(savedTurns.value))
    } catch {
      // A full or unavailable cache should not prevent sending another message.
    }
  }
  async function send() {
    const original = input.value
    const text = original.trim()
    if (busy.value || !text) return
    const mode = inputMode.value
    sending = run(async () => {
      const api = await client()
      for (let attemptNumber = 0; attemptNumber < 2; attemptNumber++) {
        const existing = current.value
        if (!existing) {
          const { conversationId } = await api.create()
          select(conversationId, { text: original, mode })
          remember(conversationId, text)
        }
        const id = current.value
        const key = 'pending:' + id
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
        const controller = new AbortController()
        const previousTurn = savedTurns.value[id]?.find((turn) => turn.id === attempt.id)
        const anchor = previousTurn ? previousTurn.anchor : transcript.value.at(-1)?.id
        let accepted = false
        let reply: Message
        try {
          reply = await api.send(id, attempt.id, text, inputMode, attempt.draftRef, {
            signal: controller.signal,
            accepted() {
              accepted = true
              if (!attempt.draftRef) streamController = controller
              streamingTurn.value = {
                id: attempt.id,
                anchor,
                traceId: '',
                text,
                phase: 'thinking',
                answer: '',
              }
              setComposer('', 'text')
            },
            start(traceId) {
              if (streamingTurn.value && !controller.signal.aborted)
                streamingTurn.value.traceId = traceId
            },
            update(event) {
              const turn = streamingTurn.value
              if (!turn || controller.signal.aborted || event.type !== 'token') return
              turn.phase = 'streaming'
              turn.answer += event.text
            },
          })
          controller.signal.throwIfAborted()
        } catch (error) {
          const turn = streamingTurn.value
          streamingTurn.value = undefined
          if (controller.signal.aborted) {
            if (turn) saveTurn(id, attempt.id, { ...turn, phase: 'completed' })
            localStorage.removeItem(scope + key)
            return
          }
          if (turn?.traceId) saveTurn(id, attempt.id, { ...turn, phase: 'error' })
          if (accepted) setComposer(original, mode)
          if (error instanceof ApiError && error.status === 409) {
            localStorage.removeItem(scope + key)
            if (attempt.draftRef) await reload()
          }
          if (existing && attemptNumber === 0 && isUnavailable(error)) {
            forgetUnavailable(existing)
            continue
          }
          throw error
        } finally {
          streamController = undefined
        }
        const turn = streamingTurn.value
        streamingTurn.value = undefined
        latestTextReply.value = { messageId: reply.messageId, turnId: attempt.id }
        // Suppress the temporary full-text copy while the message comes back from history.
        pendingTextTurnId.value = turn?.answer ? undefined : turn?.id
        if (turn) {
          saveTurn(id, attempt.id, {
            ...turn,
            traceId: reply.traceId,
            phase: 'completed',
            answer: reply.text,
          })
        } else if (previousTurn) {
          saveTurn(id, attempt.id)
        }
        let replyLoaded = false
        try {
          rememberTime(reply)
          await reload()
          replyLoaded = messages.value.some((message) => message.messageId === reply.messageId)
          if (replyLoaded) saveTurn(id, attempt.id)
        } finally {
          pendingTextTurnId.value = undefined
          if (!replyLoaded) latestTextReply.value = undefined
        }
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
        return
      }
    })
    try {
      await sending
    } finally {
      sending = undefined
    }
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
        latestTextReply.value = { messageId: reply.messageId }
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
        latestTextReply.value = { messageId: reply.messageId }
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
    transcript,
    latestTextReply,
    generationPhase,
    thinking,
    canStop,
    canSwitch,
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
    stop,
    decide,
    retryDecision,
    explain,
    explanation,
  }
})
