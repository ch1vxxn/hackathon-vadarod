<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import gsap from 'gsap'
import { Keyboard, Pause, Play, Square } from 'lucide-vue-next'
import BubiOrb from './BubiOrb.vue'
import BubiAudioVisualizer, { type VoicePhase } from './BubiAudioVisualizer.vue'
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
const props = defineProps<{ origin?: DOMRect; submit: (text: string) => Promise<string> }>()
const emit = defineEmits<{ close: [] }>()
const state = ref<VoicePhase>('idle'),
  note = ref(''),
  root = ref<HTMLElement>()
const labels = {
  idle: 'Подключаю микрофон',
  listening: 'Слушаю вас',
  processing: 'Обрабатываю запрос',
  speaking: 'Отвечаю',
  paused: 'Пауза',
  error: 'Голосовой ввод недоступен',
}
const recognitionErrors: Record<string, string> = {
  'not-allowed':
    'Доступ к микрофону запрещён. Разрешите микрофон для этого сайта в браузере и проверьте разрешение в системе.',
  'audio-capture':
    'Браузер не получил звук. Проверьте, подключён ли микрофон и выбран ли он как устройство ввода.',
  'language-not-supported':
    'Локальное распознавание русского языка недоступно. Проверьте наличие русского речевого пакета в браузере.',
  'no-speech': 'Не услышал речь. Нажмите «Повторить» и произнесите запрос.',
  'service-not-allowed': 'Браузер заблокировал службу распознавания речи для этой страницы.',
}
let recognition: Recognition | undefined,
  alive = true,
  motion: gsap.MatchMedia | undefined,
  utterance: SpeechSynthesisUtterance | undefined
const analyser = shallowRef<AnalyserNode | null>(null)
const traveler = ref<HTMLElement>()
let stream: MediaStream | undefined,
  context: AudioContext | undefined,
  source: MediaStreamAudioSourceNode | undefined
let generation = 0
function release() {
  generation++
  if (recognition) {
    recognition.onend = recognition.onerror = recognition.onstart = recognition.onresult = null
    recognition.abort()
    recognition = undefined
  }
  stream?.getTracks().forEach((track) => {
    track.onended = null
    track.stop()
  })
  stream = undefined
  source?.disconnect()
  source = undefined
  analyser.value?.disconnect()
  analyser.value = null
  if (context && context.state !== 'closed') void context.close().catch(() => {})
  context = undefined
}
function set(s: VoicePhase) {
  state.value = s
}
function stop() {
  release()
  if (utterance) window.speechSynthesis?.cancel()
  note.value = ''
  set('paused')
}
async function start() {
  release()
  const ticket = generation
  set('idle')
  note.value = 'Разрешите доступ к микрофону для этого сайта.'
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('SecureContext')
    const audio = new AudioContext()
    context = audio
    const resume = audio.resume()
    void resume.catch(() => {})
    const captured = await navigator.mediaDevices.getUserMedia({ audio: true })
    if (!alive || ticket !== generation) {
      captured.getTracks().forEach((t) => t.stop())
      return
    }
    stream = captured
    await resume
    if (!alive || ticket !== generation) return
    const node = audio.createAnalyser()
    node.fftSize = 2048
    node.smoothingTimeConstant = 0.74
    source = audio.createMediaStreamSource(captured)
    source.connect(node)
    analyser.value = node
    for (const track of captured.getAudioTracks())
      track.onended = () => {
        release()
        note.value = 'Микрофон отключён. Проверьте устройство и повторите.'
        set('error')
      }
    set('listening')
    note.value = 'Произнесите запрос'
  } catch (e) {
    if (!alive || ticket !== generation) return
    release()
    note.value =
      e instanceof Error && e.name === 'NotAllowedError'
        ? recognitionErrors['not-allowed']!
        : 'Микрофон недоступен. Проверьте устройство, разрешения и подключение через HTTPS или localhost.'
    set('error')
    return
  }
  const visualOnly = () => {
    note.value =
      'Микрофон активен. Кольцо реагирует на звук. Для отправки запроса используйте текстовый чат.'
  }
  const w = window as typeof window & {
    SpeechRecognition?: new () => Recognition
    webkitSpeechRecognition?: new () => Recognition
  }
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition
  if (!Ctor) {
    visualOnly()
    return
  }
  const r = new Ctor()
  if (!('processLocally' in r)) {
    visualOnly()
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
      if (e.error === 'language-not-supported' || e.error === 'service-not-allowed') {
        r.onend = null
        visualOnly()
        return
      }
      release()
      note.value =
        recognitionErrors[e.error] ??
        'Не удалось запустить распознавание речи (' +
          e.error +
          '). Можно повторить попытку или перейти к тексту.'
      set('error')
    }
  }
  r.onend = () => {
    if (alive && state.value === 'listening') stop()
  }
  r.onresult = async (e) => {
    const text = e.results[0]?.[0]?.transcript
    if (!text || !alive) return
    release()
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
    visualOnly()
  }
}
onMounted(() => {
  const el = traveler.value
  if (el && props.origin) {
    const from = props.origin,
      to = el.getBoundingClientRect()
    motion = gsap.matchMedia(root.value)
    motion.add('(prefers-reduced-motion: no-preference)', () => {
      gsap.from(el, {
        x: from.x + from.width / 2 - to.x - to.width / 2,
        y: from.y + from.height / 2 - to.y - to.height / 2,
        scale: from.width / to.width,
        duration: 0.72,
        ease: 'power3.inOut',
        clearProps: 'transform',
      })
      gsap.from('canvas', { opacity: 0, scale: 0.83, delay: 0.18, duration: 0.55 })
    })
  }
  void start()
})
onBeforeUnmount(() => {
  alive = false
  release()
  if (utterance) window.speechSynthesis?.cancel()
  motion?.revert()
})
</script>
<template>
  <section ref="root" class="voice">
    <BubiAudioVisualizer :phase="state" :analyser="analyser"
      ><div ref="traveler" class="voice-traveler">
        <BubiOrb
          :state="state === 'processing' ? 'thinking' : state === 'paused' ? 'idle' : state"
        /></div
    ></BubiAudioVisualizer>
    <h1>{{ labels[state] }}</h1>
    <p role="status">{{ note }}</p>

    <div class="voice-buttons">
      <button aria-label="Текстовый ввод" @click="emit('close')"><Keyboard /></button
      ><button class="primary" aria-label="Остановить голосовой режим" @click="emit('close')">
        <Square /></button
      ><button
        :disabled="state === 'processing' || state === 'idle'"
        :aria-label="state === 'error' ? 'Повторить' : state === 'paused' ? 'Продолжить' : 'Пауза'"
        @click="state === 'paused' || state === 'error' ? start() : stop()"
      >
        <Play v-if="state === 'paused' || state === 'error'" /><Pause v-else />
      </button>
    </div>
  </section>
</template>

<style scoped>
.voice {
  width: min(100%, 600px);
}
.voice-traveler {
  position: relative;
  width: 36%;
  aspect-ratio: 1;
}
.voice p {
  min-height: 2.8em;
}
</style>
