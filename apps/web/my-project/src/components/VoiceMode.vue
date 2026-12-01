<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import gsap from 'gsap'
import { Keyboard, Mic, Pause, Play, Square } from 'lucide-vue-next'
import BubiOrb from './BubiOrb.vue'
import BubiAudioVisualizer from './BubiAudioVisualizer.vue'
import {
  requestVoiceCapture,
  toSpeechAudio,
  type PendingCapture,
  type VoicePhase,
} from './voice/capture'
import { createLocalSpeechToText } from '../api/speech'

const props = defineProps<{
  origin?: DOMRect
  pending?: PendingCapture
  submit: (text: string) => Promise<string>
}>()
const emit = defineEmits<{ close: [draft?: string] }>()
const state = ref<VoicePhase>('idle')
const note = ref('')
const speech = createLocalSpeechToText(() => {
  if (state.value === 'transcribing') note.value = 'Распознаю запись на устройстве.'
})
const transcript = ref('')
const review = ref(false)
const root = ref<HTMLElement>()
const traveler = ref<HTMLElement>()
const analyser = shallowRef<AnalyserNode | null>(null)
const labels: Record<VoicePhase, string> = {
  idle: 'Голосовой режим',
  requesting_permission: 'Подключаю микрофон',
  listening: 'Слушаю вас',
  transcribing: 'Распознаю речь',
  processing: 'Обрабатываю запрос',
  speaking: 'Отвечаю',
  paused: 'Пауза',
  error: 'Голосовой ввод недоступен',
}
const mascot = computed(() => {
  if (state.value === 'transcribing' || state.value === 'processing') return 'thinking'
  if (state.value === 'listening' || state.value === 'speaking' || state.value === 'error')
    return state.value
  return 'idle'
})
let motion: gsap.MatchMedia | undefined
let capture: PendingCapture | undefined
let source: MediaStreamAudioSourceNode | undefined
let worklet: AudioWorkletNode | undefined
let transcription: AbortController | undefined
let utterance: SpeechSynthesisUtterance | undefined
let speechTimer: ReturnType<typeof setTimeout> | undefined
let chunks: Float32Array[] = []
let sampleRate = 0
let elapsed = 0
let spoken = 0
let lastSound = 0
let alive = true

function releaseCapture() {
  if (worklet) {
    worklet.port.onmessage = null
    worklet.port.close()
    worklet.disconnect()
  }
  worklet = undefined
  source?.disconnect()
  source = undefined
  analyser.value?.disconnect()
  analyser.value = null
  capture?.close()
  capture = undefined
  chunks = []
}
function fail(message: string) {
  releaseCapture()
  note.value = message
  state.value = 'error'
}
function microphoneError(error: unknown) {
  if (error instanceof DOMException) {
    if (error.name === 'NotAllowedError' || error.name === 'SecurityError')
      return 'Разрешите доступ к микрофону в настройках сайта и системы.'
    if (error.name === 'NotFoundError')
      return 'Микрофон не найден. Подключите устройство и повторите.'
    if (error.name === 'NotReadableError')
      return 'Микрофон занят или недоступен. Проверьте выбранное устройство.'
  }
  return 'Не удалось запустить микрофон. Проверьте устройство и откройте сайт через HTTPS или localhost.'
}
async function start(pending = requestVoiceCapture()) {
  releaseCapture()
  capture = pending
  review.value = false
  transcript.value = ''
  state.value = 'requesting_permission'
  note.value = 'Разрешите доступ к микрофону для этого сайта.'
  try {
    const { audio, stream } = await pending.ready
    if (!alive || capture !== pending) return
    sampleRate = audio.sampleRate
    elapsed = spoken = lastSound = 0
    source = audio.createMediaStreamSource(stream)
    const meter = audio.createAnalyser()
    meter.fftSize = 2048
    meter.smoothingTimeConstant = 0.74
    source.connect(meter)
    analyser.value = meter
    worklet = new AudioWorkletNode(audio, 'bubi-pcm-capture', {
      channelCount: 1,
      channelCountMode: 'explicit',
    })
    worklet.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
      if (state.value !== 'listening') return
      chunks.push(data)
      const seconds = data.length / sampleRate
      elapsed += seconds
      let power = 0
      for (const value of data) power += value * value
      if (Math.sqrt(power / data.length) >= 0.009) {
        spoken += seconds
        lastSound = elapsed
      }
      if (
        elapsed >= 25 ||
        (spoken < 0.16 && elapsed >= 8) ||
        (spoken >= 0.16 && elapsed - lastSound >= 1.5)
      )
        void finishRecording()
    }
    source.connect(worklet)
    // The processor writes no output. Connection keeps the audio graph active.
    worklet.connect(audio.destination)
    for (const track of stream.getAudioTracks()) {
      track.onended = () => fail('Микрофон отключён. Проверьте устройство и повторите.')
    }
    state.value = 'listening'
    note.value = 'Говорите. Буби завершит запись после паузы.'
    // Warm the model while audio is being recorded.
    try {
      speech.prepare()
    } catch {
      /* Transcription reports worker startup errors on demand. */
    }
  } catch (error) {
    if (alive && capture === pending) fail(microphoneError(error))
  }
}
async function finishRecording() {
  if (state.value !== 'listening') return
  const recorded = chunks
  releaseCapture()
  if (spoken < 0.16) {
    state.value = 'paused'
    note.value = 'Речь не обнаружена. Нажмите «Продолжить» и повторите.'
    return
  }
  state.value = 'transcribing'
  note.value = 'При первом использовании браузер загружает модель. Запись остаётся на устройстве.'
  const controller = new AbortController()
  transcription = controller
  const deadline = setTimeout(
    () => controller.abort(new DOMException('Timeout', 'TimeoutError')),
    240000,
  )
  try {
    const audio = await toSpeechAudio(recorded, sampleRate)
    const text = await speech.transcribe(audio, controller.signal)
    if (!alive || controller.signal.aborted) return
    transcript.value = text
    review.value = Boolean(text)
    state.value = 'paused'
    note.value = text
      ? 'Проверьте текст перед отправкой.'
      : 'Речь не распознана. Попробуйте ещё раз.'
  } catch (error) {
    if (alive && controller.signal.reason?.name !== 'AbortError') {
      fail(
        error instanceof Error && error.name !== 'TimeoutError'
          ? error.message
          : 'Распознавание заняло слишком много времени. Попробуйте ещё раз.',
      )
    }
  } finally {
    clearTimeout(deadline)
    if (transcription === controller) transcription = undefined
  }
}
function pause() {
  releaseCapture()
  note.value = 'Запись приостановлена. Нажмите «Продолжить», чтобы начать новую запись.'
  state.value = 'paused'
}
async function sendTranscript() {
  const text = transcript.value.trim()
  if (!text || state.value !== 'paused') return
  state.value = 'processing'
  note.value = 'Отправляю запрос Буби.'
  try {
    const reply = await props.submit(text)
    if (!alive) return
    transcript.value = ''
    const voice = window.speechSynthesis
      ?.getVoices()
      .find((item) => item.localService && item.lang.startsWith('ru'))
    if (!voice || !reply) {
      emit('close')
      return
    }
    note.value = reply
    utterance = new SpeechSynthesisUtterance(reply)
    utterance.voice = voice
    utterance.onstart = () => {
      if (alive) state.value = 'speaking'
    }
    let completed = false
    const finishSpeaking = () => {
      if (!alive || completed) return
      completed = true
      clearTimeout(speechTimer)
      emit('close')
    }
    utterance.onend = utterance.onerror = finishSpeaking
    speechTimer = setTimeout(finishSpeaking, 15000)
    window.speechSynthesis.speak(utterance)
  } catch {
    if (!alive) return
    state.value = 'paused'
    note.value = 'Буби не ответил. Повторите отправку или вернитесь в чат.'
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
  if (props.pending) void start(props.pending)
})
onBeforeUnmount(() => {
  alive = false
  releaseCapture()
  transcription?.abort()
  speech.dispose()
  clearTimeout(speechTimer)
  if (utterance) window.speechSynthesis?.cancel()
  motion?.revert()
})
</script>

<template>
  <section ref="root" class="voice">
    <BubiAudioVisualizer :phase="state" :analyser="analyser">
      <div ref="traveler" class="voice-traveler"><BubiOrb :state="mascot" /></div>
    </BubiAudioVisualizer>
    <h1>{{ review && state === 'paused' ? 'Проверьте расшифровку' : labels[state] }}</h1>
    <p role="status">{{ note }}</p>
    <form
      v-if="review && state !== 'speaking'"
      class="voice-transcript composer"
      @submit.prevent="sendTranscript"
    >
      <textarea
        v-model="transcript"
        rows="2"
        aria-label="Распознанный текст"
        :disabled="state === 'processing'"
      />
      <button type="submit" class="primary" :disabled="state !== 'paused' || !transcript.trim()">
        Отправить текст
      </button>
    </form>
    <div class="voice-buttons">
      <button
        type="button"
        aria-label="Текстовый ввод"
        @click="emit('close', transcript || undefined)"
      >
        <Keyboard />
      </button>
      <button
        v-if="state === 'listening'"
        type="button"
        class="primary"
        aria-label="Остановить запись"
        @click="finishRecording"
      >
        <Square />
      </button>
      <button
        v-else-if="state === 'idle' || state === 'error' || state === 'paused'"
        class="primary"
        type="button"
        :aria-label="
          state === 'idle' ? 'Включить микрофон' : state === 'paused' ? 'Продолжить' : 'Повторить'
        "
        @click="start()"
      >
        <Mic v-if="state === 'idle'" /><Play v-else />
      </button>
      <button
        v-else
        type="button"
        class="primary"
        aria-label="Остановить голосовой режим"
        @click="emit('close', transcript || undefined)"
      >
        <Square />
      </button>
      <button v-if="state === 'listening'" type="button" aria-label="Пауза" @click="pause">
        <Pause />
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
.voice-transcript {
  text-align: left;
}
.voice-transcript button {
  border-radius: 9px;
  padding: 7px 12px;
  margin-top: 8px;
}
</style>
