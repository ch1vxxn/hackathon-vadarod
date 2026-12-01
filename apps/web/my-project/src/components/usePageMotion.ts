import { nextTick, onBeforeUnmount, onMounted, watch, type Ref } from 'vue'
import gsap from 'gsap'

export function usePageMotion(
  nav: Ref<HTMLElement | undefined>,
  indicator: Ref<HTMLElement | undefined>,
  path: () => string,
) {
  const preference = matchMedia('(prefers-reduced-motion: reduce)')
  let page: gsap.Context | undefined
  let navigation: gsap.core.Tween | undefined
  let observer: ResizeObserver | undefined

  function position(animate = false) {
    const container = nav.value
    const marker = indicator.value
    const selected = container?.querySelector('.router-link-exact-active')
    if (!container || !marker || !selected) return
    const area = container.getBoundingClientRect()
    const item = selected.getBoundingClientRect()
    const bounds = {
      x: item.left - area.left + container.scrollLeft,
      y: item.top - area.top + container.scrollTop,
      width: item.width,
      height: item.height,
    }
    navigation?.kill()
    if (animate && !preference.matches && marker.dataset.ready === 'true') {
      navigation = gsap.to(marker, { ...bounds, duration: 0.28, ease: 'power3.out' })
    } else gsap.set(marker, bounds)
    marker.dataset.ready = 'true'
  }
  watch(path, async () => {
    await nextTick()
    position(true)
  })
  onMounted(() => {
    position()
    observer = new ResizeObserver(() => position())
    if (nav.value) observer.observe(nav.value)
  })
  function cancelPage() {
    page?.revert()
    page = undefined
  }
  preference.addEventListener('change', cancelPage)
  onBeforeUnmount(() => {
    observer?.disconnect()
    navigation?.kill()
    preference.removeEventListener('change', cancelPage)
    cancelPage()
  })
  function enterPage(element: Element) {
    cancelPage()
    if (preference.matches) return
    page = gsap.context(() => {
      const layer = element.firstElementChild
      if (!layer) return
      gsap.from(layer, {
        y: 9,
        opacity: 0.5,
        duration: 0.27,
        ease: 'power2.out',
        clearProps: 'opacity,transform',
      })
      const children = element.querySelectorAll('[data-page-reveal]')
      if (!children.length) return
      gsap.from(children, {
        y: 7,
        opacity: 0.15,
        duration: 0.27,
        stagger: { amount: 0.12 },
        delay: 0.025,
        ease: 'power2.out',
        clearProps: 'opacity,transform',
      })
    }, element)
  }
  return { enterPage }
}
