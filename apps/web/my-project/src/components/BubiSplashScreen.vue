<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
import gsap from 'gsap'
import BubiWakeUpAnimation from './BubiWakeUpAnimation.vue'
defineProps<{ ready: boolean }>()
const emit = defineEmits<{ complete: [] }>()
const screen = ref<HTMLElement>()
let transition: gsap.MatchMedia | undefined
function reveal() {
  transition = gsap.matchMedia(screen.value)
  transition.add(
    {
      normal: '(prefers-reduced-motion:no-preference)',
      reduced: '(prefers-reduced-motion:reduce)',
    },
    (ctx) => {
      if (ctx.conditions?.reduced) {
        emit('complete')
        return
      }
      gsap.to(screen.value!, {
        opacity: 0,
        duration: 0.36,
        ease: 'power2.inOut',
        onComplete: () => emit('complete'),
      })
    },
  )
}
onBeforeUnmount(() => transition?.revert())
</script>
<template>
  <div ref="screen" class="splash" role="status" aria-label="Загрузка Буби">
    <BubiWakeUpAnimation :ready="ready" @awake="reveal" />
  </div>
</template>
<style scoped>
.splash {
  position: fixed;
  z-index: 100;
  inset: 0;
  display: grid;
  place-items: center;
  isolation: isolate;
  background: radial-gradient(
    ellipse at 48% 45%,
    #157457 0%,
    #0b4a38 33%,
    #05372d 64%,
    #032820 100%
  );
}
.splash::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: linear-gradient(123deg, transparent 29%, #82f9b708 41%, transparent 56%);
}
</style>
