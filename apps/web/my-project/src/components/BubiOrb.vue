<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import gsap from 'gsap'
const props = withDefaults(
  defineProps<{
    still?: boolean
    state?: 'idle' | 'greeting' | 'listening' | 'thinking' | 'speaking' | 'success' | 'error'
  }>(),
  { state: 'idle' },
)
const root = ref<HTMLElement>()
let media: gsap.MatchMedia | undefined
let expression: gsap.core.Timeline | undefined
let activeEyes: HTMLElement | undefined
function express() {
  const eyes = activeEyes
  const left = eyes?.querySelector('i')
  if (!eyes || !left) return
  expression?.kill()
  const state = props.state
  expression = gsap.timeline({ defaults: { duration: 0.32, ease: 'sine.inOut' } })
  expression.to(
    left,
    {
      scaleY: state === 'listening' ? 1.32 : 1,
      scaleX: state === 'listening' ? 1.1 : 1,
    },
    0,
  )
  expression.to(
    eyes,
    {
      xPercent: state === 'thinking' ? 6 : 0,
      yPercent: state === 'thinking' ? -16 : 0,
      rotation: state === 'error' ? 7 : 0,
      scaleY: state === 'error' ? 0.7 : 1,
    },
    0,
  )
  if (state === 'thinking')
    expression.to(eyes, {
      xPercent: -4,
      yPercent: -10,
      duration: 1.35,
      repeat: -1,
      yoyo: true,
    })
  if (state === 'speaking')
    expression.to(eyes, { scaleY: 0.84, duration: 0.24, repeat: -1, yoyo: true })
  if (state === 'greeting' || state === 'success' || state === 'idle') {
    const blink = gsap
      .timeline({ repeat: state === 'idle' ? -1 : 0, repeatDelay: 4.8 })
      .to(eyes, { scaleY: 0.1, duration: 0.085 })
      .to(eyes, { scaleY: 1, duration: 0.11 })
    expression.add(blink, state === 'idle' ? 3.4 : 0.16)
  }
}
onMounted(() => {
  if (props.still) return
  media = gsap.matchMedia(root.value)
  media.add('(prefers-reduced-motion: no-preference)', () => {
    const eyes = root.value?.querySelector<HTMLElement>('.eyes')
    if (!eyes) return
    activeEyes = eyes
    gsap.to('.sphere', { y: -6, duration: 2.6, repeat: -1, yoyo: true, ease: 'sine.inOut' })
    express()
    return () => {
      expression?.kill()
      activeEyes = undefined
      gsap.set([eyes, ...eyes.children], { clearProps: 'transform' })
    }
  })
})
watch(() => props.state, express)
onBeforeUnmount(() => media?.revert())
</script>
<template>
  <div ref="root" class="orb" aria-hidden="true">
    <div class="orbit"></div>
    <div class="sphere">
      <slot name="eyes"
        ><div class="eyes"><i></i><i></i></div
      ></slot>
    </div>
  </div>
</template>
<style scoped>
.orb {
  width: var(--orb, 180px);
  aspect-ratio: 1;
  position: relative;
  isolation: isolate;
  flex: none;
}
.orb:after {
  content: '';
  position: absolute;
  bottom: -6%;
  left: 13%;
  width: 75%;
  height: 12%;
  border-radius: 50%;
  background: #00874b42;
  filter: blur(8px);
  z-index: -1;
}
.sphere {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background:
    radial-gradient(ellipse at 29% 14%, var(--orb-highlight) 0%, #acffcb 2%, transparent 10%),
    radial-gradient(ellipse at 70% 83%, #77ffa7a6, transparent 16%),
    radial-gradient(ellipse at 43% 63%, var(--orb-core) 2%, #006b43 35%, transparent 65%),
    radial-gradient(
      circle at 35% 22%,
      var(--orb-light),
      #10b76d 48%,
      #007d4e 72%,
      #20ce82 86%,
      #abffd5
    );
  box-shadow:
    inset -4px -4px 10px #c2ffd880,
    inset 4px 4px 10px #bfffd770;
}
.sphere:before {
  content: '';
  position: absolute;
  left: 15%;
  top: 11%;
  width: 24%;
  height: 9%;
  border-radius: 50%;
  transform: rotate(-39deg);
  background: linear-gradient(90deg, #fff9, #fff2);
  filter: blur(2px);
}
.eyes {
  position: absolute;
  inset: 32% 28% 40%;
  display: flex;
  justify-content: space-between;
}
.eyes i {
  width: 25%;
  border-radius: 20px;
  background: linear-gradient(#fff, #d8ffe9);
  box-shadow: 0 0 8px #adffbf66;
}
.orbit {
  position: absolute;
  width: 161%;
  height: 32%;
  top: 44%;
  left: -30%;
  border: 1px solid #4bce9255;
  border-radius: 50%;
  transform: rotate(-10deg);
  box-shadow: 0 3px 1px #ffffff80;
}
</style>
