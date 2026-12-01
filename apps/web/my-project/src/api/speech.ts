export interface SpeechToText {
  transcribe(audio: Float32Array, signal: AbortSignal): Promise<string>
}

// The worker receives PCM in memory. Network requests fetch model assets only.
export function createLocalSpeechToText(onDecoding: () => void): SpeechToText & {
  prepare(): void
  dispose(): void
} {
  let worker: Worker | undefined
  let pending:
    | { resolve: (value: string) => void; reject: (reason: unknown) => void; cleanup: () => void }
    | undefined

  function dispose(reason = new DOMException('Распознавание отменено.', 'AbortError')) {
    worker?.terminate()
    worker = undefined
    pending?.reject(reason)
    pending?.cleanup()
    pending = undefined
  }

  function getWorker() {
    if (worker) return worker
    const instance = new Worker(new URL('./speech.worker.ts', import.meta.url), { type: 'module' })
    worker = instance
    instance.onmessage = ({ data }) => {
      if (worker !== instance) return
      if (data.type === 'decoding') onDecoding()
      if (data.type === 'result') {
        pending?.resolve(data.text)
        pending?.cleanup()
        pending = undefined
      }
      if (data.type === 'error') {
        dispose(
          new DOMException(
            'Локальная модель не загрузилась. Проверьте сеть или установите её файлы локально.',
            'NotSupportedError',
          ),
        )
      }
    }
    instance.onerror = () => {
      if (worker === instance)
        dispose(
          new DOMException(
            'Локальное распознавание недоступно в этом браузере.',
            'NotSupportedError',
          ),
        )
    }
    return instance
  }

  return {
    prepare() {
      if (!worker) getWorker().postMessage('prepare')
    },
    transcribe(audio, signal) {
      return new Promise((resolve, reject) => {
        signal.throwIfAborted()
        const instance = getWorker()
        const abort = () => dispose(signal.reason)
        signal.addEventListener('abort', abort, { once: true })
        pending = { resolve, reject, cleanup: () => signal.removeEventListener('abort', abort) }
        instance.postMessage(audio, [audio.buffer as ArrayBuffer])
      })
    },
    dispose,
  }
}
