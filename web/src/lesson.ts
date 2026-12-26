// The page's picture of the lesson, rebuilt from the server's events.
//
// `reduce` is a pure function: (state so far, one event) -> new state. React calls it through
// useReducer, and a reconnecting tab simply feeds it every event of the lesson again. Keeping it free
// of React, sockets and timers is what lets the tests run it directly.
import type { Button, Job, PromptData, QuestionData, ServerEvent, Span } from './protocol'

export interface Line {
  kind: 'line'
  spans: Span[]
}

export interface Question {
  kind: 'question'
  id: number
  text: string
  buttons: Button[]
  /** Typed patterns shown as hints, e.g. ["A-D", "choose"] or ["??question", "ask the tutor"]. */
  hints: [string, string][]
  choices: string[]
  /** Why it asks (again): an answer that couldn't be judged yet, as a translation without its word. */
  data?: PromptData | null
  /** What was answered, once it was (null: the lesson stopped it). */
  answer?: string | null
  /** How the answer was judged, from the line that came back for it (✅ 🟡 ❌), as in the terminal app. */
  verdict?: Verdict
}

export type Verdict = 'good' | 'slip' | 'bad'
const VERDICTS: [string, Verdict][] = [['✅', 'good'], ['🟡', 'slip'], ['❌', 'bad']]

export type Entry = Line | Question

export interface TutorMessage {
  question: string
  answer: string | null
}

export interface LessonState {
  /** Has a lesson started since this page connected? */
  started: boolean
  plan: Record<string, number>
  session: number
  section: string | null
  /** Every section's entries, in order, so passed sections can be looked back at. */
  entries: Record<string, Entry[]>
  /** The question waiting for an answer, if any. */
  asking: Question | null
  /** The exercise being asked, as values (its bag, its parts), until its answer is judged. */
  current: QuestionData | null
  /** The part this section waits for, while Qwen is still writing it. */
  loading: { key: string; emoji: string; title: string } | null
  /** The lesson being written in the background: steps done of all, and each part. Null: written already. */
  material: { done: number; total: number; jobs: Job[]; version: number } | null
  /** An answer went off to be checked (by Qwen, for most questions) and the next question isn't here yet. */
  checking: boolean
  /** The question whose answer waits for its verdict: the next line starting ✅, 🟡 or ❌ is it. */
  judging: number | null
  notice: string | null
  tutor: TutorMessage[]
  help: string[] | null
  ended: { text: string; slept: boolean } | null
  /** An answer this tab sent too late (another tab answered first). */
  late: boolean
}

export const empty: LessonState = {
  started: false,
  plan: {},
  session: 0,
  section: null,
  entries: {},
  asking: null,
  current: null,
  loading: null,
  material: null,
  checking: false,
  judging: null,
  notice: null,
  tutor: [],
  help: null,
  ended: null,
  late: false,
}

/** A key that can be pressed (Enter, y, ?, :q...), as opposed to a pattern to type (A-D, 1 3, word). */
export function pressable(button: Button): boolean {
  return /^(|\S|:[a-z]+)$/.test(button.send)
}

const where = (state: LessonState, section: string | null) => section ?? state.section ?? 'intro'

function append(state: LessonState, section: string, entry: Entry): Record<string, Entry[]> {
  return { ...state.entries, [section]: [...(state.entries[section] ?? []), entry] }
}

/** The same question with `change` made (its answer, its verdict), in whichever section it is. */
function settle(entries: Record<string, Entry[]>, id: number, change: Partial<Question>): Record<string, Entry[]> {
  const out: Record<string, Entry[]> = {}
  for (const [key, list] of Object.entries(entries)) {
    out[key] = list.map((e) => (e.kind === 'question' && e.id === id ? { ...e, ...change } : e))
  }
  return out
}

/** A server event, or `reset`: the page reconnected and the server is about to replay the lesson. */
export type Action = ServerEvent | { type: 'reset' }

export function reduce(state: LessonState, event: Action): LessonState {
  switch (event.type) {
    case 'reset':
      return empty
    case 'started':
      return { ...empty, started: true, tutor: state.tutor }
    case 'plan':
      return { ...state, plan: event.minutes, session: event.session }
    case 'section':
      return { ...state, section: event.key, help: null }
    case 'line': {
      const entries = append(state, where(state, event.section), { kind: 'line', spans: event.spans })
      const said = event.spans.map(([, t]) => t).join('').trim()
      const verdict = state.judging === null ? undefined : VERDICTS.find(([mark]) => said.startsWith(mark))?.[1]
      return verdict
        ? { ...state, judging: null, entries: settle(entries, state.judging!, { verdict }) }
        : { ...state, entries }
    }
    case 'prompt': {
      const question: Question = {
        kind: 'question',
        id: event.id,
        text: event.text,
        buttons: event.buttons.filter(pressable),
        hints: event.actions.filter(([key]) => !pressable({ send: key, key, label: '' }) && key !== 'Enter'),
        choices: event.choices,
        data: event.data ?? null,
      }
      return { ...state, asking: question, late: false, checking: false, judging: null, entries: append(state, where(state, event.section), question) }
    }
    case 'answered': {
      // A graded question (one with "!" for a bad item) is checked, unless it was skipped or a command.
      const graded = state.asking?.id === event.id && state.asking.buttons.some((b) => b.send === '!')
      const said = (event.text ?? '').trim()
      return {
        ...state,
        checking: graded && said !== '' && !/^[:?!]/.test(said),
        judging: said ? event.id : null,
        asking: state.asking?.id === event.id ? null : state.asking,
        entries: settle(state.entries, event.id, { answer: event.text }),
      }
    }
    case 'late':
      return { ...state, late: true }
    case 'loading':
      return { ...state, loading: event.job }
    case 'material':
      return { ...state, material: { done: event.done, total: event.total, jobs: event.jobs, version: (state.material?.version ?? 0) + 1 } }
    case 'notice':
      return { ...state, notice: event.text }
    case 'tutor': {
      // "thinking..." (answer null) is replaced by the answer to the same question
      const last = state.tutor.at(-1)
      const tutor =
        last && last.question === event.question && last.answer === null
          ? [...state.tutor.slice(0, -1), { question: event.question, answer: event.answer }]
          : [...state.tutor, { question: event.question, answer: event.answer }]
      return { ...state, tutor }
    }
    case 'question': {
      const { type: _type, ...current } = event
      return { ...state, current }
    }
    case 'result':
      return { ...state, current: null }
    case 'help':
      return { ...state, help: event.lines }
    case 'ended':
      return { ...state, ended: { text: event.text, slept: event.slept }, asking: null, notice: null, loading: null, checking: false }
  }
}

/** The plain text of a line. */
export const text = (line: Line) => line.spans.map(([, t]) => t).join('')

/** The words of a word bag line ("🎒 认为 · 觉得 · 以为"), or null if it isn't one. */
export function bag(line: Line): string[] | null {
  const t = text(line).trim()
  return t.startsWith('🎒') ? t.slice(2).split('·').map((w) => w.trim()).filter(Boolean) : null
}

/** "Press Enter for the next word" -> "Next word": a pause, shown as a button rather than a box to type in. */
export function pauseLabel(text: string): string | null {
  const m = /^Press Enter\b(?:\s+(?:for|to)\s+(?:the\s+)?(.*?))?[.…:]*$/i.exec(text.trim())
  if (!m) return null
  const what = m[1] || 'continue'
  return what[0].toUpperCase() + what.slice(1)
}
