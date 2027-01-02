// How the page reaches the lesson. `Backend` is an interface so the page can't tell which one it has:
// `live` talks to web_server.py, and the GitHub Pages demo (src/demo/) replays a recorded lesson.
import type { ClientMessage, Run, ServerEvent, Status } from './protocol'

export interface Backend {
  demo: boolean
  /** Listen for events. `onOpen` runs on every (re)connection, before the server replays the lesson, which
   *  ends with a `replayed` event. Returns a function that disconnects. */
  connect(onEvent: (event: ServerEvent) => void, onOpen: () => void, onClose: () => void): () => void
  send(message: ClientMessage): void
  status(): Promise<Status>
  history(): Promise<Run[]>
  ignore(day: string, index: number, key: string): Promise<string | null>
  start(flags: string[]): Promise<string | null>
  stop(): Promise<string | null>
}

/** The error message of a JSON reply, or null if it went through. */
async function outcome(reply: Promise<Response>): Promise<string | null> {
  try {
    const response = await reply
    if (response.ok) return null
    const body = await response.json().catch(() => ({}))
    return body.error ?? `The server said ${response.status}.`
  } catch {
    return "Can't reach the computer."
  }
}

const post = (path: string, body: unknown = {}) =>
  fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export function live(): Backend {
  let socket: WebSocket | null = null
  // Sent while the socket was down (an iPad asleep), with when: a pause dated back (`ago`) is dated back
  // further by the time it waited.
  const waiting: { message: ClientMessage; at: number }[] = []
  const flush = (m: { message: ClientMessage; at: number }) =>
    JSON.stringify(m.message.type === 'pause' && m.message.ago !== undefined
      ? { ...m.message, ago: m.message.ago + Math.round((Date.now() - m.at) / 1000) } : m.message)
  return {
    demo: false,
    connect(onEvent, onOpen, onClose) {
      let closed = false
      let wait = 500
      const open = () => {
        const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`
        socket = new WebSocket(url)
        socket.onopen = () => {
          wait = 500
          onOpen()
          for (const m of waiting.splice(0)) socket?.send(flush(m))
        }
        socket.onmessage = (message) => onEvent(JSON.parse(message.data))
        socket.onclose = () => {
          onClose()
          if (!closed) setTimeout(open, (wait = Math.min(wait * 2, 10_000))) // try again, waiting longer each time
        }
      }
      open()
      return () => {
        closed = true
        socket?.close()
      }
    },
    send(message) {
      if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message))
      else waiting.push({ message, at: Date.now() })
    },
    status: () => fetch('/api/state').then((r) => r.json()),
    history: () => fetch('/api/history').then((r) => r.json()),
    ignore: (day, index, key) => outcome(post('/api/ignore', { day, index, key })),
    start: (flags) => outcome(post('/api/lesson', { flags })),
    stop: () => outcome(post('/api/stop')),
  }
}
