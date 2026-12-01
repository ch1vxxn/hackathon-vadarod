import { nextTick, onBeforeUnmount, ref } from 'vue'
import gsap from 'gsap'

type Point = { x: number; y: number }
const samples = 32
const angles = Array.from({ length: samples }, (_, index) => (index * 2 * Math.PI) / samples)

function waterline(origin: Point, radius: number, time: number, offset = 0) {
  const points = angles.map((angle) => {
    const swell =
      Math.min(radius * 0.28, 27) *
      (0.63 * Math.sin(angle * 3 + time * 4.2) + 0.37 * Math.sin(angle * 5 - time * 2.7))
    const edge = Math.max(0.1, radius + swell + offset)
    return { x: origin.x + edge * Math.cos(angle), y: origin.y + edge * Math.sin(angle) }
  })
  const point = (index: number) => points[(index + samples) % samples]!
  const pair = (x: number, y: number) => x.toFixed(1) + ' ' + y.toFixed(1)
  let path = 'M' + pair(point(0).x, point(0).y)
  for (let i = 0; i < samples; i++) {
    const a = point(i - 1),
      b = point(i),
      c = point(i + 1),
      d = point(i + 2)
    path +=
      'C' +
      pair(b.x + (c.x - a.x) / 6, b.y + (c.y - a.y) / 6) +
      ' ' +
      pair(c.x - (d.x - b.x) / 6, c.y - (d.y - b.y) / 6) +
      ' ' +
      pair(c.x, c.y)
  }
  return path + 'Z'
}

export function useThemeWave() {
  const root = document.documentElement
  const dark = ref(localStorage.getItem('bubi-theme') === 'dark')
  const switching = ref(false)
  const preference = matchMedia('(prefers-reduced-motion: reduce)')
  let animation: gsap.core.Timeline | undefined
  let transition: ViewTransition | undefined
  let fallback: ReturnType<typeof setTimeout> | undefined
  let finishAnimation: (() => void) | undefined

  function applyTheme(value: boolean) {
    dark.value = value
    root.dataset.theme = value ? 'dark' : 'light'
  }
  applyTheme(dark.value)

  function reset() {
    clearTimeout(fallback)
    delete root.dataset.themeMotion
    for (const property of ['--theme-wave-clip', '--theme-wave-rim', '--theme-wave-glow']) {
      root.style.removeProperty(property)
    }
    switching.value = false
  }
  function skip() {
    animation?.kill()
    finishAnimation?.()
    if (transition) transition.skipTransition()
    else reset()
  }
  preference.addEventListener('change', skip)
  onBeforeUnmount(() => {
    preference.removeEventListener('change', skip)
    skip()
  })

  async function toggleTheme(event: MouseEvent) {
    if (switching.value) return
    const next = !dark.value
    const setTheme = () => {
      applyTheme(next)
      localStorage.setItem('bubi-theme', root.dataset.theme!)
    }
    if (preference.matches) {
      setTheme()
      return
    }
    switching.value = true
    if (!document.startViewTransition) {
      root.dataset.themeMotion = 'fallback'
      setTheme()
      fallback = setTimeout(reset, 260)
      return
    }

    const button = (event.currentTarget as HTMLElement).getBoundingClientRect()
    const origin = event.detail
      ? { x: event.clientX, y: event.clientY }
      : { x: button.left + button.width / 2, y: button.top + button.height / 2 }
    const extent =
      Math.hypot(
        Math.max(origin.x, innerWidth - origin.x),
        Math.max(origin.y, innerHeight - origin.y),
      ) + 34
    const wave = { progress: 0, glow: 0 }
    const paint = () => {
      const radius = wave.progress * extent
      const edge = waterline(origin, radius, wave.progress)
      root.style.setProperty('--theme-wave-clip', 'path("' + edge + '")')
      root.style.setProperty(
        '--theme-wave-rim',
        'path(evenodd, "' + waterline(origin, radius, wave.progress, 7) + edge + '")',
      )
      root.style.setProperty('--theme-wave-glow', String(wave.glow))
    }
    root.dataset.themeMotion = 'wave'
    paint()
    try {
      const active = document.startViewTransition(async () => {
        setTheme()
        await nextTick()
      })
      transition = active
      void active.finished.catch(() => {})
      await active.ready
      if (transition !== active || preference.matches) return
      await new Promise<void>((resolve) => {
        finishAnimation = resolve
        animation = gsap
          .timeline({ onUpdate: paint, onComplete: resolve })
          .to(wave, { progress: 1, duration: 0.65, ease: 'power2.inOut' }, 0)
          .to(wave, { glow: 0.72, duration: 0.18, ease: 'sine.out' }, 0)
          .to(wave, { glow: 0, duration: 0.28, ease: 'sine.in' }, 0.37)
      })
    } catch {
      // Browsers can skip snapshots, for example when a tab becomes hidden.
      if (dark.value !== next) setTheme()
    } finally {
      transition?.skipTransition()
      finishAnimation = undefined
      transition = undefined
      animation = undefined
      reset()
    }
  }
  return { dark, switching, toggleTheme }
}
