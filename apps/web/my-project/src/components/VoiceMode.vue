<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, nextTick } from 'vue'
import gsap from 'gsap'
import { Keyboard, Pause, Play, Square } from 'lucide-vue-next'
import BubiOrb from './BubiOrb.vue'
interface Recognition {
  processLocally: boolean
  lang: string
  start(): void
  abort(): void
  onstart: (() => void) | null
  onend: (() => void) | null
  onerror: ((e: { error: string }) => void) | null
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
}
const props = defineProps<{ submit: (text: string) => Promise<string> }>()
const emit = defineEmits<{ close: [] }>()
const state = ref<'listening' | 'processing' | 'speaking' | 'paused' | 'error'>('paused'),
  note = ref(''),
  root = ref<HTMLElement>()
const labels = {
  listening: 'Слушаю вас',
  processing: 'Обрабатываю запрос',
  speaking: 'Отвечаю',
  paused: 'Пауза',
  error: 'Голосовой ввод недоступен',
}
let recognition: Recognition | undefined,
  alive = true,
  motion: gsap.MatchMedia | undefined,
  utterance: SpeechSynthesisUtterance | undefined
function waves() {
  if (!alive) return
  motion?.revert()
  motion = gsap.matchMedia(root.value)
  if (state.value === 'listening' || state.value === 'speaking')
    motion.add('(prefers-reduced-motion: no-preference)', () => {
      gsap.to('.wave i', { scaleY: 0.32, duration: 0.4, repeat: -1, yoyo: true, stagger: 0.045 })
      gsap.to('.voice-signal', {
        scaleY: 0.68,
        duration: 0.85,
        repeat: -1,
        yoyo: true,
        ease: 'sine.inOut',
      })
      gsap.to('.ring', {
        scale: 1.13,
        opacity: 0.3,
        duration: 1.4,
        repeat: -1,
        yoyo: true,
        stagger: 0.2,
      })
    })
}
function set(s: typeof state.value) {
  state.value = s
  void nextTick(waves)
}
function stop() {
  recognition?.abort()
  if (utterance) window.speechSynthesis?.cancel()
  set('paused')
}
function start() {
  const w = window as typeof window & {
    SpeechRecognition?: new () => Recognition
    webkitSpeechRecognition?: new () => Recognition
  }
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition
  if (!Ctor) {
    note.value = 'В этом браузере нет локального распознавания. Продолжите в текстовом чате.'
    set('error')
    return
  }
  const r = new Ctor()
  if (!('processLocally' in r)) {
    note.value = 'Для этой сессии требуется локальное распознавание речи. Доступен текстовый чат.'
    set('error')
    return
  }
  recognition = r
  r.processLocally = true
  r.lang = 'ru-RU'
  r.onstart = () => {
    if (alive) {
      note.value = 'Произнесите запрос'
      set('listening')
    }
  }
  r.onerror = (e) => {
    if (alive && e.error !== 'aborted') {
      note.value = 'Проверьте доступ к микрофону и локальный русский языковой пакет.'
      set('error')
    }
  }
  r.onend = () => {
    if (alive && state.value === 'listening') set('paused')
  }
  r.onresult = async (e) => {
    const text = e.results[0]?.[0]?.transcript
    if (!text || !alive) return
    note.value = text
    set('processing')
    try {
      const reply = await props.submit(text)
      if (!alive) return
      note.value = reply
      const voice = window.speechSynthesis
        ?.getVoices()
        .find((v) => v.localService && v.lang.startsWith('ru'))
      if (!voice) {
        set('paused')
        return
      }
      utterance = new SpeechSynthesisUtterance(reply)
      utterance.voice = voice
      utterance.onstart = () => {
        if (alive) set('speaking')
      }
      utterance.onend = () => {
        if (alive) set('paused')
      }
      utterance.onerror = () => {
        if (alive) set('paused')
      }
      speechSynthesis.speak(utterance)
    } catch {
      if (alive) {
        note.value = 'Не удалось получить ответ. Запрос сохранён в чате.'
        set('error')
      }
    }
  }
  try {
    r.start()
  } catch {
    note.value = 'Микрофон недоступен. Продолжите текстом.'
    set('error')
  }
}
onMounted(start)
onBeforeUnmount(() => {
  alive = false
  recognition?.abort()
  if (utterance) window.speechSynthesis?.cancel()
  motion?.revert()
})
</script>
<template>
  <section ref="root" class="voice">
    <div class="voice-art">
      <svg class="voice-signal" viewBox="0 0 640 110" aria-hidden="true">
        <path
          v-for="n in 13"
          :key="n"
          :d="
            'M0 55 C60 55 88 ' +
            4 * n +
            ' 147 ' +
            3 * n +
            ' S235 100 320 55 S392 ' +
            3 * n +
            ' 456 ' +
            7 * n +
            ' S567 55 640 55'
          "
          fill="none"
          stroke="currentColor"
          stroke-width=".85"
        />
      </svg>
      <i class="ring"></i><i class="ring inner"></i
      ><BubiOrb
        :state="state === 'processing' ? 'thinking' : state === 'paused' ? 'idle' : state"
      />
    </div>
    <h1>{{ labels[state] }}</h1>
    <p role="status">{{ note }}</p>
    <div class="wave" aria-hidden="true">
      <i
        v-for="n in 19"
        :key="n"
        :style="{ height: 8 + 24 * (1 - Math.abs(10 - n) / 10) + 'px' }"
      ></i>
    </div>
    <div class="voice-buttons">
      <button aria-label="Текстовый ввод" @click="emit('close')"><Keyboard /></button
      ><button class="primary" aria-label="Остановить голосовой режим" @click="emit('close')">
        <Square /></button
      ><button
        :disabled="state === 'error' || state === 'processing'"
        :aria-label="state === 'paused' ? 'Продолжить' : 'Пауза'"
        @click="state === 'paused' ? start() : stop()"
      >
        <Play v-if="state === 'paused'" /><Pause v-else />
      </button>
    </div>
  </section>
</template>
