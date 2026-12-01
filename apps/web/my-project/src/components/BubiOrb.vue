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
function animate() {
  media?.revert()
  if (props.still) return
  media = gsap.matchMedia(root.value)
  media.add('(prefers-reduced-motion: no-preference)', () => {
    const s = props.state
    gsap.to('.sphere', { y: -6, duration: 2.6, repeat: -1, yoyo: true, ease: 'sine.inOut' })
    if (s === 'listening')
      gsap.to('.eyes i:first-child', { scaleY: 1.34, scaleX: 1.12, duration: 0.32 })
    if (s === 'thinking')
      gsap.to('.eyes', { yPercent: -22, xPercent: 7, duration: 1.1, yoyo: true, repeat: -1 })
    if (s === 'speaking') gsap.to('.eyes', { scaleY: 0.8, duration: 0.25, yoyo: true, repeat: -1 })
    if (s === 'greeting' || s === 'success')
      gsap.from('.eyes', { rotation: -10, scaleY: 0.4, duration: 0.6, ease: 'back.out' })
    if (s === 'error') gsap.to('.eyes', { rotation: 8, scaleY: 0.65, duration: 0.3 })
  })
}
onMounted(animate)
watch(() => props.state, animate)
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
    radial-gradient(ellipse at 29% 14%, #e9ffed 0%, #acffcb 2%, transparent 10%),
    radial-gradient(ellipse at 70% 83%, #77ffa7a6, transparent 16%),
    radial-gradient(ellipse at 43% 63%, #00422e 2%, #006b43 35%, transparent 65%),
    radial-gradient(circle at 35% 22%, #6bf293, #10b76d 48%, #007d4e 72%, #20ce82 86%, #abffd5);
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
