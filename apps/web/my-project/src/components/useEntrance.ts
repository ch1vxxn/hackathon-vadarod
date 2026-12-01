import { onMounted, onBeforeUnmount, type Ref } from 'vue'
import gsap from 'gsap'
export function useEntrance(root: Ref<HTMLElement | undefined>, selector?: string) {
  let motion: gsap.MatchMedia | undefined
  onMounted(() => {
    motion = gsap.matchMedia(root.value)
    motion.add('(prefers-reduced-motion: no-preference)', () => {
      const targets = selector ? root.value?.querySelectorAll(selector) : root.value
      if (!targets || ('length' in targets && !targets.length)) return
      gsap.from(targets, {
        y: 8,
        opacity: 0,
        duration: 0.35,
        stagger: 0.055,
        clearProps: 'opacity,transform',
      })
    })
  })
  onBeforeUnmount(() => motion?.revert())
}
