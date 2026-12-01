<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'

export type VoicePhase = 'idle' | 'listening' | 'processing' | 'speaking' | 'paused' | 'error'
const props = defineProps<{ phase: VoicePhase; analyser: AnalyserNode | null }>()
const canvas = ref<HTMLCanvasElement>()
const count = 144
const directions = Array.from({ length: count }, (_, i) => {
  const angle = (i * Math.PI * 2) / count
  return { x: Math.sin(angle), y: -Math.cos(angle), fraction: (1 - Math.cos(angle)) / 2 }
})
let frame = 0,
  size = 0,
  last = 0,
  volume = 0
let ctx: CanvasRenderingContext2D | null = null
let observer: ResizeObserver
let motion: MediaQueryList
let frequency = new Uint8Array(0),
  waveform = new Uint8Array(0)
function paint(time: number) {
  const c = ctx
  if (!c || !size) return
  const reactive = props.phase === 'listening' && props.analyser
  let rms = 0
  if (reactive) {
    reactive.getByteFrequencyData(frequency)
    reactive.getByteTimeDomainData(waveform)
    for (const v of waveform) rms += ((v - 128) / 128) ** 2
    rms = Math.min(1, Math.sqrt(rms / waveform.length) * 4)
  }
  volume += (rms - volume) * 0.26
  const still = motion.matches || props.phase === 'paused' || props.phase === 'error'
  const t = still ? 0 : time * 0.001
  const radius = size * 0.318
  const pulse = still ? 0 : volume * size * 0.021
  c.clearRect(-size / 2, -size / 2, size, size)
  c.lineCap = 'round'
  for (const r of [size * 0.258, radius + pulse]) {
    c.beginPath()
    c.arc(0, 0, r, 0, Math.PI * 2)
    c.shadowColor = '#36d69b'
    c.shadowBlur = 8
    c.strokeStyle = '#68bd99'
    c.lineWidth = 1.4
    c.stroke()
  }
  c.shadowBlur = 0
  const ink = c.createLinearGradient(-radius, -radius, radius, radius)
  ink.addColorStop(0, '#148a64')
  ink.addColorStop(0.4, '#78e2b5')
  ink.addColorStop(0.56, '#d9fbe9')
  ink.addColorStop(1, '#159771')
  c.strokeStyle = ink
  c.lineWidth = size * 0.005
  const start = radius + pulse + size * 0.021
  c.beginPath()
  for (const { x, y, fraction } of directions) {
    const hz = 70 * 75 ** fraction
    const bin = reactive
      ? Math.min(
          frequency.length - 1,
          Math.round((hz * reactive.fftSize) / reactive.context.sampleRate),
        )
      : 0
    const energy = reactive && !still ? (frequency[bin] ?? 0) / 255 : 0
    const drift =
      0.5 + 0.5 * Math.sin(fraction * 13 - t * (props.phase === 'processing' ? 2.6 : 1.1))
    const end =
      start +
      size * (0.006 + drift * (props.phase === 'speaking' ? 0.035 : 0.012) + energy ** 1.6 * 0.103)
    c.moveTo(x * start, y * start)
    c.lineTo(x * end, y * end)
  }
  c.stroke()
}
function loop(time: number) {
  if (time - last >= 30) {
    paint(time)
    last = time
  }
  frame = requestAnimationFrame(loop)
}
function refresh() {
  cancelAnimationFrame(frame)
  if (!ctx || document.hidden) return
  paint(performance.now())
  if (!motion.matches && !['paused', 'error'].includes(props.phase))
    frame = requestAnimationFrame(loop)
}
watch(
  () => props.analyser,
  (a) => {
    frequency = new Uint8Array(a?.frequencyBinCount ?? 0)
    waveform = new Uint8Array(a?.fftSize ?? 0)
    volume = 0
    refresh()
  },
  { immediate: true },
)
watch(() => props.phase, refresh)
onMounted(() => {
  const el = canvas.value!
  ctx = el.getContext('2d')
  motion = matchMedia('(prefers-reduced-motion: reduce)')
  observer = new ResizeObserver(() => {
    size = el.clientWidth
    const pixels = Math.round(size * Math.min(devicePixelRatio, 2))
    el.width = el.height = pixels
    if (size) ctx?.setTransform(pixels / size, 0, 0, pixels / size, pixels / 2, pixels / 2)
    refresh()
  })
  observer.observe(el)
  motion.addEventListener('change', refresh)
  document.addEventListener('visibilitychange', refresh)
})
onBeforeUnmount(() => {
  observer.disconnect()
  cancelAnimationFrame(frame)
  motion.removeEventListener('change', refresh)
  document.removeEventListener('visibilitychange', refresh)
})
</script>
<template>
  <div class="audio-stage"><canvas ref="canvas" aria-hidden="true"></canvas><slot /></div>
</template>
<style scoped>
.audio-stage {
  width: min(87vw, 43dvh, 390px);
  aspect-ratio: 1;
  position: relative;
  display: grid;
  place-items: center;
  margin: auto;
  background: radial-gradient(circle, #8bf3bb32 12%, #69e5aa17 43%, transparent 67%);
}
canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.audio-stage :deep(.orb) {
  --orb: 100%;
  width: 100%;
  height: 100%;
}
.audio-stage :deep(.orbit) {
  display: none;
}
</style>
