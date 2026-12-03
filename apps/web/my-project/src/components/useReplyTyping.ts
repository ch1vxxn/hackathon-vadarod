import { onScopeDispose, ref, watch, type Ref } from 'vue'

export type ReplyToType = { id: string; key: string; text: string; streaming: boolean }

export function useReplyTyping(target: Ref<ReplyToType | undefined>) {
  const visibleUntil = ref<number>()
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
  const segmenter = new Intl.Segmenter()
  let current: ReplyToType | undefined
  let boundaries: number[] = []
  let shown = 0
  let deadline = 0
  let lastFrame = 0
  let credit = 0
  let frame: number | undefined

  function stopFrame() {
    if (frame !== undefined) cancelAnimationFrame(frame)
    frame = undefined
  }

  function render() {
    visibleUntil.value = shown < boundaries.length ? (boundaries[shown - 1] ?? 0) : undefined
  }

  function tick(now: number) {
    frame = undefined
    const remaining = boundaries.length - shown
    if (reducedMotion.matches || (!current?.streaming && now >= deadline)) {
      shown = boundaries.length
    } else {
      // Catch up with incoming chunks without restarting the clock on every token.
      const runway = current?.streaming ? 650 : Math.max(1, deadline - lastFrame)
      credit += (now - lastFrame) * Math.max(1 / 19, remaining / runway)
      const advance = Math.min(remaining, Math.floor(credit))
      shown += advance
      credit -= advance
    }
    lastFrame = now
    render()
    if (shown < boundaries.length) frame = requestAnimationFrame(tick)
  }

  watch(target, (reply) => {
    const previous = current
    current = reply
    if (!reply) {
      stopFrame()
      visibleUntil.value = undefined
      return
    }
    const sameReply = previous?.key === reply.key
    if (sameReply && previous.text === reply.text && previous.streaming === reply.streaming) return

    const lastVisible = sameReply ? (boundaries[shown - 1] ?? 0) : 0
    boundaries = Array.from(
      segmenter.segment(reply.text),
      ({ index, segment }) => index + segment.length,
    )
    const next = boundaries.findIndex((end) => end > lastVisible)
    const corrected = sameReply && !reply.text.startsWith(previous.text)
    shown = reducedMotion.matches || corrected || next === -1 ? boundaries.length : Math.max(1, next)
    render()

    if (!sameReply) stopFrame()
    if (!reply.streaming && (!sameReply || previous.streaming)) {
      deadline = performance.now() + Math.min(1700, Math.max(240, (boundaries.length - shown) * 19))
    }
    if (shown === boundaries.length) stopFrame()
    else if (frame === undefined) {
      lastFrame = performance.now()
      credit = 0
      frame = requestAnimationFrame(tick)
    }
  })
  onScopeDispose(stopFrame)

  return visibleUntil
}
