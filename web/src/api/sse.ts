import { ApiError } from './errors'
import type { AgentEvent } from './types'

/**
 * Читает тело text/event-stream: блоки, разделённые пустой строкой, строки `data: {...}`.
 * Вызывает onEvent на каждое событие и завершается на событии `done`.
 */
export async function readEventStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (e: AgentEvent) => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const handleBlock = (block: string): boolean => {
    const data = block
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).replace(/^ /, ''))
      .join('\n')
    if (!data) return false
    let event: AgentEvent
    try {
      event = JSON.parse(data) as AgentEvent
    } catch {
      throw new ApiError('BAD_STREAM', 'Агент прислал непонятный ответ. Попробуйте ещё раз.')
    }
    onEvent(event)
    return event.type === 'done'
  }

  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (value) buffer += decoder.decode(value, { stream: true })
      if (done) buffer += decoder.decode()
      buffer = buffer.replace(/\r\n?/g, '\n')

      let sep: number
      while ((sep = buffer.indexOf('\n\n')) !== -1) {
        const block = buffer.slice(0, sep)
        buffer = buffer.slice(sep + 2)
        if (handleBlock(block)) return
      }
      if (done) {
        if (buffer.trim() && handleBlock(buffer)) return
        throw new ApiError('STREAM_CLOSED', 'Связь с агентом прервалась до конца ответа. Попробуйте ещё раз.')
      }
    }
  } finally {
    reader.cancel().catch(() => {})
  }
}
