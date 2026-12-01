<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import gsap from 'gsap'
import BubiOrb from './BubiOrb.vue'

const props = defineProps<{ ready: boolean }>()
const emit = defineEmits<{ awake: [] }>()
const stage = ref<HTMLElement>()
const sleeping = 'M 16 55 Q 50 77 84 55'
const awake = 'M 50 13 Q 50 50 50 87'
let sleep: gsap.core.Tween | undefined
let wake: gsap.core.Timeline | undefined
let context: gsap.Context | undefined
let preference: MediaQueryList
let finished = false

function finish() {
  if (!finished) {
    finished = true
    emit('awake')
  }
}
function sync() {
  if (!context || finished) return
  if (preference.matches) {
    sleep?.pause()
    if (props.ready) finish()
    return
  }
  if (!props.ready) {
    sleep?.play()
    return
  }
  if (wake) return
  sleep?.pause()
  context.add(() => {
    wake = gsap
      .timeline({ onComplete: finish })
      .to('.eyelid', { attr: { d: awake, 'stroke-width': 34 }, duration: 0.48, ease: 'sine.inOut' })
      .to('.eyelid', {
        scaleY: 0.07,
        transformOrigin: '50% 50%',
        duration: 0.085,
        repeat: 1,
        yoyo: true,
      })
      .to('.eyelid', { scaleY: 0.07, duration: 0.085, repeat: 1, yoyo: true }, '+=.10')
      .to('.halo', { opacity: 0.95, duration: 0.28 })
      .to('.sleeper', { y: -12, scale: 1, duration: 0.19, ease: 'power2.out' }, '<.08')
      .to('.sleeper', { y: 0, duration: 0.23, ease: 'sine.inOut' })
  })
}
onMounted(() => {
  preference = matchMedia('(prefers-reduced-motion: reduce)')
  context = gsap.context(() => {
    sleep = gsap.to('.sleeper', {
      y: -5,
      scale: 1.014,
      duration: 1.8,
      repeat: -1,
      yoyo: true,
      ease: 'sine.inOut',
      paused: true,
    })
  }, stage.value)
  preference.addEventListener('change', sync)
  sync()
})
watch(() => props.ready, sync)
onBeforeUnmount(() => {
  preference?.removeEventListener('change', sync)
  context?.revert()
})
</script>
<template>
  <div ref="stage" class="wake-stage" aria-hidden="true">
    <i class="halo outer"></i><i class="halo inner"></i>
    <div class="sleeper">
      <BubiOrb still
        ><template #eyes
          ><div class="sleep-eyes">
            <svg v-for="i in 2" :key="i" viewBox="0 0 100 100">
              <path
                class="eyelid"
                :d="sleeping"
                fill="none"
                stroke="#effff6"
                stroke-width="8"
                stroke-linecap="round"
              />
            </svg></div></template
      ></BubiOrb>
    </div>
  </div>
</template>
<style scoped>
.wake-stage {
  position: relative;
  display: grid;
  place-items: center;
  width: min(78vw, 58vh, 410px);
  aspect-ratio: 1;
}
.halo {
  position: absolute;
  inset: 8%;
  border-radius: 50%;
  border: 1px solid #a6ffd98c;
  opacity: 0.28;
  box-shadow:
    0 0 18px #5cffa74d,
    inset 0 0 18px #5cffa72e;
}
.halo.inner {
  inset: 17%;
}
.sleeper {
  position: relative;
  width: 45%;
  --orb: 100%;
}
.sleeper :deep(.orbit) {
  display: none;
}
.sleep-eyes {
  position: absolute;
  inset: 31% 23% 39%;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.sleep-eyes svg {
  width: 44%;
  height: 100%;
  overflow: visible;
}
</style>
