export interface SpeechToText {
  transcribe(audio: Float32Array, signal: AbortSignal): Promise<string>
}

// The worker receives PCM in memory. Its network requests fetch model assets only.
export const localSpeechToText: SpeechToText = {
  transcribe(audio, signal) {
    return new Promise((resolve, reject) => {
      signal.throwIfAborted()
      const worker = new Worker(new URL('./speech.worker.ts', import.meta.url), { type: 'module' })
      const finish = () => {
        signal.removeEventListener('abort', abort)
        worker.terminate()
      }
      const abort = () => {
        finish()
        reject(signal.reason)
      }
      signal.addEventListener('abort', abort, { once: true })
      worker.onmessage = ({ data }) => {
        finish()
        if (typeof data.text === 'string') resolve(data.text)
        else
          reject(
            new Error(
              'Не удалось загрузить или запустить локальную модель речи. Проверьте подключение и повторите.',
            ),
          )
      }
      worker.onerror = () => {
        finish()
        reject(new Error('Локальное распознавание недоступно в этом браузере.'))
      }
      worker.postMessage(audio, [audio.buffer as ArrayBuffer])
    })
  },
}
