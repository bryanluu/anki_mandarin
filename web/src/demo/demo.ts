// The Backend for the GitHub Pages demo: no server, no LLM. It replays a lesson recorded by
// `python scripts/study/web_demo.py --record` (the real lesson code, run offline, skipping every
// question) and checks answers against the recorded expected answer, exactly.
//
// The React app can't tell this from the live backend: it gets the same events, in the same order.
import type { Backend } from '../backend'
import type { ClientMessage, ServerEvent, Span } from '../protocol'
import recorded from './lesson.json'

/** A recorded event, with the marks web_demo.recording() adds. */
export type Recorded = ServerEvent & { expected?: string; skipped?: number; feedback?: boolean; result?: boolean; drop?: boolean }

const plain = (spans: Span[]) => spans.map(([, t]) => t).join('')
const line = (text: string, style = ''): ServerEvent => ({ type: 'line', section: null, spans: [[style, text]] })

/** Spaces and the closing punctuation don't count: 我很好 = 我很好。 */
export const normalise = (s: string) => s.replace(/\s+/g, '').replace(/[。．.！!？?]+$/, '').toUpperCase()

/** The sentence an answer like "3 1 2 4" makes from the numbered pieces shown before the question. */
export function ordered(answer: string, before: Recorded[]): string | null {
  if (!/^\d+(\s+\d+)+$/.test(answer.trim())) return null
  const pieces = new Map<string, string>()
  for (const e of before) {
    const m = e.type === 'line' ? plain(e.spans).match(/^\s+(\d+)\. (.+)$/) : null
    if (m) pieces.set(m[1], m[2].trim())
  }
  const words = answer.trim().split(/\s+/).map((n) => pieces.get(n))
  return words.every(Boolean) ? words.join('') : null
}

export type Verdict = 'skipped' | 'right' | 'wrong'

export function check(answer: string, expected: string, before: Recorded[] = []): Verdict {
  if (!answer.trim()) return 'skipped'
  const said = ordered(answer, before) ?? answer
  return normalise(said) === normalise(expected) ? 'right' : 'wrong'
}

const NOT_HERE: Record<string, string> = {
  '?': '💡 The pinyin toggle needs the real app (it asks the lesson to show the question again).',
  '!': '🚩 Flagged. (The real app logs it and leaves the item out of the score.)',
}

export function demo(events: Recorded[] = recorded.events as Recorded[]): Backend {
  let listeners: ((e: ServerEvent) => void)[] = []
  let shown: ServerEvent[] = [] // for a page that connects later, like the server's replay
  let pos = 0
  let asking: Recorded | null = null
  let nextId = 1
  let score = { right: 0, total: 0 }
  let running = false

  const emit = (e: ServerEvent) => {
    shown.push(e)
    listeners.forEach((l) => l(e))
  }

  const ask = (prompt: Recorded) => {
    asking = prompt
    const { expected: _e, skipped: _s, ...event } = prompt as Recorded & { type: 'prompt' }
    void _e
    void _s
    emit({ ...event, id: nextId++ } as ServerEvent)
  }

  /** Play the recording up to the next question (or the end). */
  const advance = () => {
    while (pos < events.length) {
      const e = events[pos++]
      if (e.type === 'line' && e.feedback) continue // shown, or replaced, when the question was answered
      if (e.type === 'result') continue // the recording's verdict (skipped): the demo sends its own
      if (e.drop) continue // the recording's own timing (all 0 min) and sync note
      if (e.type === 'line' && e.result) {
        if (!events[pos - 2]?.result) {
          emit(line(`🎯 Result: ${score.right}/${score.total} correct`, 'title'))
          emit(line('   (demo: only exact answers count; the real app asks a local LLM to judge the rest)', 'quiet'))
        }
        continue
      }
      if (e.type === 'prompt') return ask(e)
      emit(e)
    }
    running = false
    asking = null
    emit({ type: 'ended', text: '🏁 That was the demo lesson. Thanks for trying it!', slept: false })
  }

  const answer = (id: number, text: string) => {
    const prompt = asking as (Recorded & { type: 'prompt' }) | null
    if (!prompt || id !== nextId - 1) return
    emit({ type: 'answered', id, text })
    const t = text.trim()
    if (t === ':q') {
      running = false
      asking = null
      emit({ type: 'ended', text: '⏹ Demo stopped.', slept: false })
      return
    }
    if (NOT_HERE[t]) {
      emit(line(NOT_HERE[t], 'quiet'))
      return ask(prompt)
    }
    if (prompt.expected !== undefined) {
      const before = events.slice(Math.max(0, pos - 12), pos)
      const verdict = check(text, prompt.expected, before)
      // The recorded result (right after the question) has the full answer; the page draws the verdict from it.
      const result = events[pos]?.type === 'result' ? (events[pos] as Recorded & { type: 'result' }) : null
      if (result) {
        const { feedback: _f, ...recordedResult } = result
        void _f
        emit(verdict === 'skipped' ? recordedResult : {
          ...recordedResult, verdict: verdict === 'right' ? 'good' : 'bad', how: 'exact', yours: ordered(t, before) ?? t,
          reason: verdict === 'wrong' ? 'The demo only accepts the expected answer. The real app asks a local LLM, which also accepts other correct answers.' : '',
        })
      }
      score.total += 1
      if (verdict === 'right') {
        score.right += 1
        emit(line('   ✅ Correct.', 'good'))
      } else if (verdict === 'wrong') {
        emit(line(`   ❌ Not the expected answer. Answer: ${prompt.expected}`, 'bad'))
        emit(line('   (the real app asks a local LLM, which also accepts other correct answers)', 'quiet'))
      } else {
        emit(events[prompt.skipped!] as ServerEvent) // "⏭️ Skipped. Answer: ..."
      }
    }
    advance()
  }

  return {
    demo: true,
    connect(onEvent, onOpen) {
      onOpen()
      shown.forEach(onEvent)
      onEvent({ type: 'replayed', now: Date.now() / 1000 })
      listeners.push(onEvent)
      return () => {
        listeners = listeners.filter((l) => l !== onEvent)
      }
    },
    send(message: ClientMessage) {
      if (message.type === 'answer') answer(message.id, message.text)
      else if (message.type === 'stop' && running) answer(nextId - 1, ':q')
      else if (message.type === 'lookup')
        emit({ type: 'lookup', text: message.text, result: { kind: 'none', text: message.text,
          note: 'Look-up asks your Anki deck and a local LLM (Qwen) on my computer, so it isn\'t in the demo. In the real app it shows the pinyin and meaning here, and you can tick a word to make a card of it.' } })
      else if (message.type === 'dictation')
        emit({ type: 'dictation', text: message.text, slips: [] }) // needs the HSK word list's sounds, on the computer
      else if ((message.type === 'pause' || message.type === 'resume') && running) {
        // The recording's clock stands still or runs on again, as the real one does.
        const paused = message.type === 'pause'
        emit(paused ? { type: 'pause', paused, auto: !!message.auto, at: Date.now() / 1000 - (message.ago ?? 0) } : { type: 'pause', paused })
        const clock = shown.findLast((e) => e.type === 'clock')
        if (clock?.type === 'clock') emit({ ...clock, running: !paused })
      } else if (message.type === 'tutor')
        emit({ type: 'tutor', question: message.question,
          answer: 'The tutor is a local LLM (Qwen) on my computer, so it isn\'t in the demo. In the real app it answers here, knowing the day\'s texts and what\'s on the screen.' })
    },
    status: async () => ({ running: null, here: running, anki: false, ollama: false, version: null }),
    history: async () => [],
    ignore: async () => 'History is kept on my computer; it isn\'t in the demo.',
    async start() {
      shown = []
      pos = 0
      nextId = 1
      score = { right: 0, total: 0 }
      running = true
      emit({ type: 'started' })
      advance()
      return null
    },
    async stop() {
      if (running) answer(nextId - 1, ':q')
      return null
    },
  }
}
