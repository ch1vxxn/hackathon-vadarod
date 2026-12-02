// A fetch chunk can end anywhere, including inside a UTF-8 character or CRLF.
export async function* readEvents(body: ReadableStream<Uint8Array>) {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let event = ''
  let data: string[] = []
  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      while (true) {
        const end = buffer.search(/[\r\n]/)
        if (end === -1 || (!done && end === buffer.length - 1 && buffer[end] === '\r')) break
        const line = buffer.slice(0, end)
        const crlf = buffer[end] === '\r' && buffer[end + 1] === '\n'
        buffer = buffer.slice(end + (crlf ? 2 : 1))
        if (!line) {
          if (data.length) yield { event, data: data.join('\n') }
          event = ''
          data = []
        } else if (line.startsWith('event:')) {
          event = line.slice(6).replace(/^ /, '')
        } else if (line.startsWith('data:')) {
          data.push(line.slice(5).replace(/^ /, ''))
        }
      }
      if (done) return
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
