import { mkdir, readFile, rename, stat, writeFile } from 'node:fs/promises'
import { createWriteStream } from 'node:fs'
import { Readable } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { SPEECH_ASSETS, SPEECH_MODEL, SPEECH_REVISION } from '../src/api/speech-model.ts'

const assets = new URL('../public/' + SPEECH_ASSETS, import.meta.url)
const files = [
  'config.json',
  'generation_config.json',
  'preprocessor_config.json',
  'tokenizer.json',
  'tokenizer_config.json',
  'onnx/encoder_model_quantized.onnx',
  'onnx/decoder_model_merged_quantized.onnx',
]
const manifest = new URL('ready.json', assets)
const current = await readFile(manifest, 'utf8')
  .then(JSON.parse)
  .catch(() => null)

await Promise.all(
  files.map(async (file) => {
    const destination = fileURLToPath(new URL(SPEECH_MODEL + '/' + file, assets))
    if (
      current?.revision === SPEECH_REVISION &&
      (await stat(destination)
        .then((info) => info.size > 0)
        .catch(() => false))
    )
      return
    const url =
      'https://huggingface.co/' + SPEECH_MODEL + '/resolve/' + SPEECH_REVISION + '/' + file
    const response = await fetch(url, { signal: AbortSignal.timeout(360000) })
    if (!response.ok || !response.body) throw new Error(file + ' → HTTP ' + response.status)
    await mkdir(dirname(destination), { recursive: true })
    const partial = destination + '.part'
    await pipeline(Readable.fromWeb(response.body), createWriteStream(partial))
    if (file.endsWith('.onnx') && (await stat(partial)).size < 1_000_000) {
      throw new Error('Модель загрузилась не полностью: ' + file)
    }
    await rename(partial, destination)
    console.log('OK ' + file)
  }),
)
await writeFile(manifest, JSON.stringify({ revision: SPEECH_REVISION }))
console.log('Whisper готов. Используйте vite dev или пересоберите приложение для preview.')
