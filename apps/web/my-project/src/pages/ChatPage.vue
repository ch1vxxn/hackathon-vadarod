<script setup lang="ts">
import { computed, ref, nextTick, watch, onMounted, onBeforeUnmount } from 'vue'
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
} from 'lucide-vue-next'
import BubiOrb from '../components/BubiOrb.vue'
import ResponseCard from '../components/ResponseCard.vue'
import DraftCard from '../components/cards/DraftCard.vue'
import VoiceMode from '../components/VoiceMode.vue'
import { useChat } from '../stores/chat'
import { useEntrance } from '../components/useEntrance'
const chat = useChat(),
  voice = ref(false),
  input = ref<HTMLTextAreaElement>(),
  list = ref<HTMLElement>(),
  root = ref<HTMLElement>(),
  attach = ref<HTMLInputElement>(),
  file = ref<File>(),
  hint = ref('')
const greeting = ref(true)
let timer: ReturnType<typeof setTimeout>
onMounted(() => {
  timer = setTimeout(() => (greeting.value = false), 1300)
})
onBeforeUnmount(() => clearTimeout(timer))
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
const empty = computed(() => !chat.messages.length && !chat.conversation?.activeDraft)
const activeIndex = computed(() =>
  chat.messages.findLastIndex(
    (m) => m.kind === 'draft' && m.data.draftId === chat.conversation?.activeDraft?.draftId,
  ),
)
watch(
  () => [chat.messages.length, chat.busy, chat.explanation],
  async () => {
    await nextTick()
    list.value?.scrollTo({ top: list.value.scrollHeight })
  },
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
function fill(text: string) {
  chat.input = text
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
async function send() {
  if (file.value) {
    hint.value = 'Уберите вложение, чтобы отправить текст.'
    return
  }
  chat.explanation = null
  await chat.send()
}
async function spoken(text: string) {
  chat.input = text
  await send()
  if (chat.error) throw new Error(chat.error)
  return chat.messages.at(-1)?.text || ''
}
function retry(i: number) {
  const previous = chat.messages.slice(0, i).findLast((m) => m.role === 'user')
  if (previous) fill(previous.text)
}
function removeAttachment() {
  file.value = undefined
  hint.value = ''
}
</script>
<template>
  <main ref="root" class="chat-page">
    <VoiceMode v-if="voice" :submit="spoken" @close="voice = false" />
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
        <ResponseCard
          v-for="(m, i) in chat.messages"
          :key="m.messageId"
          :m="m"
          :active="i === activeIndex ? chat.conversation?.activeDraft : null"
          :busy="chat.busy"
          @decision="chat.decide"
          @explain="chat.explain"
          @retry="retry(i)"
        />
        <DraftCard
          v-if="activeIndex < 0 && chat.conversation?.activeDraft"
          :data="chat.conversation.activeDraft"
        />
        <ResponseCard v-if="chat.explanation" :m="chat.explanation" :busy="chat.busy" />
      </div>
      <div class="composer-wrap">
        <div v-if="!empty" class="assistant-presence">
          <BubiOrb :state="lastState" /><span>{{ chat.busy ? 'Буби думает…' : 'Буби' }}</span>
        </div>
        <p v-if="chat.busy" role="status" class="feedback">Буби обрабатывает запрос…</p>
        <p v-if="chat.error" role="alert" class="notice">{{ chat.error }}</p>
        <div v-if="file" class="attachment">
          {{ file.name }}
          <button aria-label="Убрать вложение" @click="removeAttachment">
            <X :size="14" />
          </button>
        </div>
        <p v-if="hint" class="feedback">{{ hint }}</p>
        <form class="composer" @submit.prevent="send">
          <textarea
            ref="input"
            v-model="chat.input"
            rows="1"
            aria-label="Сообщение Буби"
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
                @click="voice = true"
              >
                <Mic /></button
              ><button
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
