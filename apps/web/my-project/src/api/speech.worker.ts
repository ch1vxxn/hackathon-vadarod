import { env, pipeline } from '@huggingface/transformers'

env.allowLocalModels = false
// Single-threaded WASM also runs without cross-origin isolation.
if (env.backends.onnx.wasm) {
  env.backends.onnx.wasm.numThreads = 1
  env.backends.onnx.wasm.proxy = false
}

self.onmessage = async ({ data }: MessageEvent<Float32Array>) => {
  try {
    const transcribe = await pipeline('automatic-speech-recognition', 'Xenova/whisper-tiny', {
      device: 'wasm',
      dtype: 'q8',
    })
    const result = await transcribe(data, { language: 'russian', task: 'transcribe' })
    const item = Array.isArray(result) ? result[0] : result
    self.postMessage({ text: item?.text.trim() ?? '' })
  } catch {
    self.postMessage({ failed: true })
  }
}
