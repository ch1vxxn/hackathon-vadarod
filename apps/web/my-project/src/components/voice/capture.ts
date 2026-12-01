import pcmWorklet from './pcm-worklet.js?url&no-inline'

export type VoicePhase =
  | 'idle'
  | 'requesting_permission'
  | 'listening'
  | 'transcribing'
  | 'processing'
  | 'speaking'
  | 'paused'
  | 'error'

export function requestVoiceCapture() {
  let context: AudioContext | undefined
  let stream: MediaStream | undefined
  let cancelled = false
  function close() {
    if (cancelled) return
    cancelled = true
    stream?.getTracks().forEach((track) => {
      track.onended = null
      track.stop()
    })
    if (context && context.state !== 'closed') void context.close().catch(() => {})
  }
  const ready = (async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('Откройте Буби через HTTPS или localhost для доступа к микрофону.')
    }
    const audio = new AudioContext()
    context = audio
    const resume = audio.resume()
    void resume.catch(() => {})
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    })
    if (cancelled) {
      stream.getTracks().forEach((track) => track.stop())
      throw new DOMException('Capture cancelled', 'AbortError')
    }
    await resume
    await audio.audioWorklet.addModule(pcmWorklet)
    return { audio, stream }
  })()
  // Permission may be denied before the voice view finishes mounting.
  void ready.catch(close)
  return { ready, close }
}

export type PendingCapture = ReturnType<typeof requestVoiceCapture>

export async function toSpeechAudio(chunks: Float32Array[], sampleRate: number) {
  const length = chunks.reduce((sum, chunk) => sum + chunk.length, 0)
  const playbackRate = 16000
  const audio = new OfflineAudioContext(
    1,
    Math.ceil((length * playbackRate) / sampleRate),
    playbackRate,
  )
  const buffer = audio.createBuffer(1, length, sampleRate)
  const channel = buffer.getChannelData(0)
  let offset = 0
  for (const chunk of chunks) {
    channel.set(chunk, offset)
    offset += chunk.length
  }
  const source = audio.createBufferSource()
  source.buffer = buffer
  source.connect(audio.destination)
  source.start()
  return (await audio.startRendering()).getChannelData(0)
}
