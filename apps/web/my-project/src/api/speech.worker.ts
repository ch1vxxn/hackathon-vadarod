import { env, pipeline } from '@huggingface/transformers'
import { SPEECH_ASSETS, SPEECH_MODEL, SPEECH_REVISION } from './speech-model'

if (env.backends.onnx.wasm) {
  env.backends.onnx.wasm.numThreads = 1
  env.backends.onnx.wasm.proxy = false
  env.backends.onnx.wasm.wasmPaths = {
    mjs: new URL(
      '../../node_modules/@huggingface/transformers/dist/ort-wasm-simd-threaded.jsep.mjs',
      import.meta.url,
    ).href,
    wasm: new URL(
      '../../node_modules/@huggingface/transformers/dist/ort-wasm-simd-threaded.jsep.wasm',
      import.meta.url,
    ).href,
  }
}

async function loadModel() {
  const assets = new URL(import.meta.env.BASE_URL + SPEECH_ASSETS, self.location.origin)
  const manifest = await fetch(new URL('ready.json', assets), { signal: AbortSignal.timeout(3000) })
    .then((response) => (response.ok ? response.json() : null))
    .catch(() => null)
  const installed = manifest?.revision === SPEECH_REVISION
  env.allowLocalModels = installed
  env.allowRemoteModels = !installed
  env.localModelPath = assets.href
  return pipeline('automatic-speech-recognition', SPEECH_MODEL, {
    device: 'wasm',
    dtype: 'q8',
    revision: SPEECH_REVISION,
  })
}
let model: ReturnType<typeof loadModel> | undefined

self.onmessage = async ({ data }: MessageEvent<Float32Array | 'prepare'>) => {
  try {
    model ??= loadModel()
    const transcribe = await model
    if (data === 'prepare') {
      self.postMessage({ type: 'ready' })
      return
    }
    self.postMessage({ type: 'decoding' })
    const result = await transcribe(data, { language: 'russian', task: 'transcribe' })
    const item = Array.isArray(result) ? result[0] : result
    self.postMessage({ type: 'result', text: item?.text.trim() ?? '' })
  } catch (error) {
    if (import.meta.env.DEV) console.error('Whisper worker failed', error)
    model = undefined
    self.postMessage({ type: 'error' })
  }
}
