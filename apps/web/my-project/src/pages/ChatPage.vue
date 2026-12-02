<script setup lang="ts">
import { computed, ref, shallowRef, nextTick, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRouter, useRoute, onBeforeRouteUpdate } from 'vue-router'
import gsap from 'gsap'
import {
  ArrowUp,
  ArrowUpRight,
  FileText,
  Landmark,
  UsersRound,
  ArrowLeftRight,
  Mic,
  Paperclip,
  X,
  ChartNoAxesCombined,
  Scale,
  Square,
} from 'lucide-vue-next'
import BubiOrb from '../components/BubiOrb.vue'
import ResponseCard from '../components/ResponseCard.vue'
import DraftCard from '../components/cards/DraftCard.vue'
import VoiceMode from '../components/VoiceMode.vue'
import { requestVoiceCapture, type PendingCapture } from '../components/voice/capture'
import { useChat } from '../stores/chat'
import { useEntrance } from '../components/useEntrance'
const router = useRouter(),
  route = useRoute()
const voice = computed(() => route.query.voice === '1')
const chat = useChat(),
  input = ref<HTMLTextAreaElement>(),
  list = ref<HTMLElement>(),
  root = ref<HTMLElement>(),
  attach = ref<HTMLInputElement>(),
  file = ref<File>(),
  hint = ref('')
const origin = ref<DOMRect>()
const pendingVoice = shallowRef<PendingCapture>()
const voiceMode = ref<InstanceType<typeof VoiceMode>>()
let closingVoice = false
let departure: DOMRect | undefined
let returnMotion: gsap.MatchMedia | undefined
async function openVoice() {
  if (voice.value || pendingVoice.value) return
  origin.value = root.value?.querySelector('.orb')?.getBoundingClientRect()
  returnMotion?.revert()
  const pending = requestVoiceCapture()
  pendingVoice.value = pending
  try {
    await router.push({
      path: route.path,
      query: { ...route.query, voice: '1' },
      state: { fromTextChat: true },
    })
  } finally {
    if (!voice.value && pendingVoice.value === pending) {
      pending.close()
      pendingVoice.value = undefined
    }
  }
}
function closeVoice(draft?: string) {
  if (closingVoice) return
  closingVoice = true
  voiceMode.value?.stop()
  if (draft?.trim()) {
    const previous = chat.input.trimEnd()
    chat.setComposer(previous.trim() ? previous + '\n' + draft : draft, 'voice')
  }
  if (window.history.state?.fromTextChat) {
    router.back()
    return
  }
  const query = { ...route.query }
  delete query.voice
  void router.replace({ path: route.path, query })
}
onBeforeRouteUpdate((to, from) => {
  if (from.query.voice === '1' && to.query.voice !== '1') {
    voiceMode.value?.stop()
    departure = root.value?.querySelector('.voice-traveler')?.getBoundingClientRect()
  }
})
watch(voice, async (active) => {
  if (active) return
  closingVoice = false
  pendingVoice.value?.close()
  pendingVoice.value = undefined
  await nextTick()
  input.value?.focus({ preventScroll: true })
  const target = root.value?.querySelector<HTMLElement>('.orb')
  const from = departure
  departure = undefined
  if (!target || !from) return
  const to = target.getBoundingClientRect()
  if (!to.width) return
  returnMotion?.revert()
  returnMotion = gsap.matchMedia()
  returnMotion.add('(prefers-reduced-motion: no-preference)', () => {
    // The welcome card clips its contents. Use a fixed flight layer until the mascot lands.
    const flyer = target.cloneNode(true) as HTMLElement
    Object.assign(flyer.style, {
      position: 'fixed',
      left: to.left + 'px',
      top: to.top + 'px',
      width: to.width + 'px',
      height: to.height + 'px',
      margin: '0',
      pointerEvents: 'none',
      zIndex: '8',
    })
    document.body.appendChild(flyer)
    target.style.visibility = 'hidden'
    const land = () => {
      flyer.remove()
      target.style.removeProperty('visibility')
    }
    gsap.from(flyer, {
      x: from.left + from.width / 2 - to.left - to.width / 2,
      y: from.top + from.height / 2 - to.top - to.height / 2,
      scale: from.width / to.width,
      duration: 0.66,
      ease: 'power3.inOut',
      onComplete: land,
    })
    return land
  })
})
function escapeVoice(e: KeyboardEvent) {
  if (voice.value && e.key === 'Escape' && !e.repeat && !e.defaultPrevented && !e.isComposing) {
    e.preventDefault()
    closeVoice()
  }
}
const greeting = ref(true)
let timer: ReturnType<typeof setTimeout>
onMounted(() => {
  window.addEventListener('keydown', escapeVoice)
  timer = setTimeout(() => (greeting.value = false), 1300)
})
onBeforeUnmount(() => {
  pendingVoice.value?.close()
  clearTimeout(timer)
  returnMotion?.revert()
  window.removeEventListener('keydown', escapeVoice)
})
useEntrance(root, '.enter')
const quick = [
  { label: 'Оплатить счёт', icon: FileText, text: 'Повтори последнюю оплату Альфе на 1 000 BYN' },
  { label: 'Уплатить налоги', icon: Landmark, text: 'Хочу уплатить налоги' },
  { label: 'Выплатить зарплату', icon: UsersRound, text: 'Хочу выплатить зарплату' },
  { label: 'Перевести себе', icon: ArrowLeftRight, text: 'Хочу перевести себе деньги' },
]
const suggestions = [
  {
    label: 'Финансовый прогноз',
    icon: ChartNoAxesCombined,
    text: 'Хватит ли денег на оплату и аренду?',
  },
  { label: 'Правовая справка', icon: Scale, text: 'Когда подавать декларацию?' },
]
const empty = computed(() => !chat.transcript.length && !chat.conversation?.activeDraft)
watch(
  () => [chat.current, chat.transcript.length, chat.generationPhase],
  async () => {
    await nextTick()
    list.value?.scrollTo({ top: list.value.scrollHeight })
  },
)
watch(
  () => chat.transcript.at(-1),
  async (item) => {
    const transcript = list.value
    if (!transcript || !item || !('turn' in item)) return
    const remaining = transcript.scrollHeight - transcript.scrollTop - transcript.clientHeight
    if (remaining > 80) return
    await nextTick()
    transcript.scrollTo({ top: transcript.scrollHeight })
  },
  { deep: true },
)
watch(
  () => chat.current,
  () => {
    file.value = undefined
    hint.value = ''
    chat.explanation = null
  },
)
const lastState = computed(() => {
  const m = chat.messages.at(-1)
  if (chat.busy) return 'thinking'
  if (chat.error || m?.kind === 'error' || m?.kind === 'clarification') return 'error'
  if (m?.kind === 'payment_status' && ['accepted', 'executed'].includes(m.data.status))
    return 'success'
  return 'idle'
})
function fill(text: string, messageId?: string) {
  if (chat.busy) return
  if (messageId && chat.voiceMessages[messageId] !== false) chat.setComposer(text, 'voice')
  else chat.input = text
  input.value?.focus()
}
function selected(e: Event) {
  const target = e.target as HTMLInputElement
  file.value = target.files?.[0]
  target.value = ''
  hint.value = file.value
    ? 'Документ выбран локально. В TL1 пока доступна отправка только текста.'
    : ''
}
const composerRevision = ref(0)
async function send() {
  if (chat.busy || !chat.input.trim()) return
  if (file.value) {
    hint.value = 'Уберите вложение, чтобы отправить текст.'
    return
  }
  chat.explanation = null
  await chat.send()
  if (!chat.error && !chat.input) {
    composerRevision.value++
    await nextTick()
    input.value?.focus({ preventScroll: true })
  }
}
function retry(i: number) {
  const message = chat.messages[i]
  if (message?.kind === 'payment_status') {
    void chat.retryDecision(message)
    return
  }
  const previous = chat.messages.slice(0, i).findLast((m) => m.role === 'user')
  if (previous) fill(previous.text, previous.messageId)
}
function removeAttachment() {
  file.value = undefined
  hint.value = ''
}
</script>
<template>
  <main ref="root" class="chat-page">
    <VoiceMode
      v-if="voice"
      ref="voiceMode"
      :origin="origin"
      :pending="pendingVoice"
      @close="closeVoice"
    />
    <template v-else>
      <div v-if="empty" class="welcome">
        <section class="hero enter">
          <div class="hero-copy">
            <div class="brand-kicker"><i></i>BUBI ASSISTANT</div>
            <h1>Чем помочь<br />вашему бизнесу<span>?</span></h1>
            <p>Платежи, документы и финансы в одном чате.</p>
          </div>
          <BubiOrb
            :state="chat.busy ? 'thinking' : chat.error ? 'error' : greeting ? 'greeting' : 'idle'"
          />
        </section>
        <div class="quick-title enter"><h2>Быстрые действия</h2></div>
        <div class="quick-grid">
          <button v-for="q in quick" :key="q.label" class="quick enter" @click="fill(q.text)">
            <span class="quick-icon"><component :is="q.icon" /></span
            ><ArrowUpRight class="corner" /><strong>{{ q.label }}</strong>
          </button>
        </div>
      </div>
      <div v-else ref="list" class="transcript">
        <template v-for="item in chat.transcript" :key="item.id">
          <ResponseCard
            v-if="'message' in item"
            :m="item.message"
            :sent-at="chat.sentTimes[item.id]"
            :active="
              item.id === chat.activeDraftMessage?.messageId ? chat.conversation?.activeDraft : null
            "
            :busy="chat.busy"
            :can-choose="item.index === chat.messages.length - 1"
            :explanation="chat.explanation?.messageId === item.id ? chat.explanation.reply : null"
            @decision="chat.decide"
            @explain="chat.explain(item.message)"
            @retry="retry(item.index)"
            @edit="fill($event, item.message.role === 'user' ? item.id : undefined)"
          />
          <template v-else>
            <article v-if="item.showPrompt" class="response mine">
              <p class="message-bubble">{{ item.turn.text }}</p>
            </article>
            <details class="thinking-block response" open>
              <summary>
                Thinking
                <small v-if="item.turn.stopped && item.showAnswer">Остановлено</small>
                <small v-else-if="item.turn.phase === 'completed' || !item.showAnswer"
                  >Завершено</small
                >
                <small v-else-if="item.turn.phase === 'stopping'">Остановка…</small>
                <small v-else-if="item.turn.phase === 'error'">Прервано</small>
              </summary>
              <p v-if="item.turn.summary" aria-live="polite">{{ item.turn.summary }}</p>
            </details>
            <article v-if="item.showAnswer && item.turn.answer" class="response streamed-answer">
              <small class="byline"><i></i>BUBI</small>
              <p>{{ item.turn.answer }}</p>
            </article>
          </template>
        </template>
        <DraftCard
          v-if="!chat.activeDraftMessage && chat.conversation?.activeDraft"
          :data="chat.conversation.activeDraft"
        />
      </div>
      <div class="composer-wrap">
        <div v-if="!empty" class="assistant-presence">
          <BubiOrb :state="lastState" /><span>{{ chat.busy ? 'Буби думает…' : 'Буби' }}</span>
        </div>
        <p v-if="chat.busy && chat.generationPhase === 'idle'" role="status" class="feedback">
          Буби обрабатывает запрос…
        </p>
        <p v-if="chat.error" role="alert" class="notice">
          {{ chat.error }}
          <small v-if="chat.errorTraceId">Trace ID · {{ chat.errorTraceId }}</small>
        </p>
        <div v-if="file" class="attachment">
          {{ file.name }}
          <button aria-label="Убрать вложение" @click="removeAttachment">
            <X :size="14" />
          </button>
        </div>
        <p v-if="hint" class="feedback">{{ hint }}</p>
        <p v-if="chat.inputMode === 'voice'" id="voice-draft-hint" class="feedback">
          Проверьте расшифровку перед отправкой. Для подтверждения платежа используйте кнопку в
          черновике.
        </p>
        <form class="composer" @submit.prevent="send()">
          <textarea
            :key="chat.current + ':' + composerRevision"
            ref="input"
            v-model="chat.input"
            rows="1"
            aria-label="Сообщение Буби"
            :aria-describedby="chat.inputMode === 'voice' ? 'voice-draft-hint' : undefined"
            placeholder="Спросите Буби…"
            :disabled="chat.busy"
            @keydown.enter.exact="
              (e) => {
                if (!e.isComposing) {
                  e.preventDefault()
                  send()
                }
              }
            "
          ></textarea>
          <div class="composer-tools">
            <input ref="attach" type="file" hidden @change="selected" /><button
              type="button"
              aria-label="Прикрепить документ"
              @click="attach?.click()"
            >
              <Paperclip />
            </button>
            <div>
              <button
                type="button"
                :disabled="chat.busy || !!file"
                aria-label="Голосовой режим"
                @click="openVoice"
              >
                <Mic /></button
              ><button
                v-if="chat.canStop || chat.generationPhase === 'stopping'"
                type="button"
                class="send stop"
                :disabled="chat.generationPhase === 'stopping'"
                aria-label="Остановить генерацию"
                @click="chat.stop"
              >
                <Square fill="currentColor" />
              </button><button
                v-else
                type="submit"
                class="send"
                :disabled="!chat.input.trim() || chat.busy"
                aria-label="Отправить"
              >
                <ArrowUp />
              </button>
            </div>
          </div>
        </form>
        <div class="suggestions">
          <button v-for="s in suggestions" :key="s.label" @click="fill(s.text)">
            <component :is="s.icon" :size="14" />{{ s.label }}
          </button>
        </div>
      </div></template
    >
  </main>
</template>
