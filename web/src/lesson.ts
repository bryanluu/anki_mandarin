// The page's picture of the lesson, rebuilt from the server's events.
//
// `reduce` is a pure function: (state so far, one event) -> new state. React calls it through
// useReducer, and a reconnecting tab simply feeds it every event of the lesson again. Keeping it free
// of React, sockets and timers is what lets the tests run it directly.
import type { Button, GrammarData, ItemData, Job, LookupResult, PromptData, QuestionData, ResultData, ServerEvent, Slip, Span, TutorWord, WordData } from './protocol'

export interface Line {
  kind: 'line'
  spans: Span[]
  /** Said again by a result's data (the verdict lines), so not drawn. */
  hidden?: boolean
  /** Drawn in the question card while its exercise is asked (choices, pieces, a sentence with blanks). */
  card?: boolean
  /** A line the page draws from data: a question or its verdict, the Anki plan, the results. */
  part?: 'question' | 'result' | 'plan' | 'results' | 'item'
}

/** How an exercise's answer was judged, with the exercise it was for. */
export interface Result {
  kind: 'result'
  data: ResultData
  exercise: QuestionData | null
}

export interface Question {
  kind: 'question'
  id: number
  text: string
  buttons: Button[]
  /** The exercise's lines shown before this prompt, styled: the card draws choices and blanks from them. */
  shown?: Span[][]
  /** Typed patterns shown as hints, e.g. ["A-D", "choose"] or ["??question", "ask the tutor"]. */
  hints: [string, string][]
  choices: string[]
  /** Why it asks (again): an answer that couldn't be judged yet, as a translation without its word. */
  data?: PromptData | null
  /** What was answered, once it was (null: the lesson stopped it). */
  answer?: string | null
  /** How the answer was judged, from the line that came back for it (✅ 🟡 ❌), as in the terminal app. */
  verdict?: Verdict
  /** Part of an exercise whose result is shown: the result draws your answer, so this isn't drawn. */
  judged?: boolean
}

export type Verdict = 'good' | 'slip' | 'bad'
const VERDICTS: [string, Verdict][] = [['✅', 'good'], ['🟡', 'slip'], ['❌', 'bad']]

/** A new word's card, or a grammar point's note: drawn from its data, in place of its lines. */
export type Note = { kind: 'word'; data: WordData } | { kind: 'grammar'; data: GrammarData } | { kind: 'item'; data: ItemData }

/** Where an exercise begins: its page starts here. */
export interface Start {
  kind: 'start'
  exercise: QuestionData
}

export type Entry = Line | Question | Result | Note | Start

export interface TutorMessage {
  question: string
  answer: string | null
  /** The words it named, to look up. */
  words?: TutorWord[]
  /** Asked while a question was open: hints, not the answer. */
  hints?: boolean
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
  /** Where the current exercise's entries start in its section. */
  from: number
  /** A result just came: the indented lines after it (its text) are hidden. */
  quiet: boolean
  /** The current exercise's lines since its last prompt. */
  shown: Span[][]
  /** A word card or grammar note just came: its heading and indented lines (the same, as text) are hidden. */
  covering: 'heading' | 'body' | null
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
  /** The last look-up, numbered so the page can tell a new one from the same one coming back. */
  lookup: { n: number; text: string; result: LookupResult | null } | null
  /** "Make a card" ticks, by word, as last set from any tab. */
  kept: Record<string, boolean>
  help: string[] | null
  ended: { text: string; slept: boolean } | null
  /** An answer this tab sent too late (another tab answered first). */
  late: boolean
  /** The learn-time clock as last sent; `version` changes with each, so the page knows when to count from. */
  clock: { total: number; key: string | null; seconds: number; running: boolean; at?: number; version: number } | null
  /** On a break: paused by you or while the page was out of sight (`auto`), since `at` (Unix seconds). */
  paused: { auto: boolean; at: number } | null
  /** The last dictation check. */
  dictation: { text: string; slips: Slip[]; n: number } | null
  /** Seconds that count in each section, as last sent. */
  times: Record<string, number>
  /** The server's clock minus this device's, in seconds (from `replayed`): clocks count from the server's `at`. */
  skew: number
  /** Reconnected: the lesson as the server replays it, built on the side and swapped in whole at `replayed`,
   *  so the page never shows an empty lesson in between. */
  replay: LessonState | null
}

export const empty: LessonState = {
  started: false,
  plan: {},
  session: 0,
  section: null,
  entries: {},
  asking: null,
  current: null,
  from: 0,
  quiet: false,
  shown: [],
  covering: null,
  loading: null,
  material: null,
  checking: false,
  judging: null,
  notice: null,
  tutor: [],
  lookup: null,
  kept: {},
  help: null,
  ended: null,
  late: false,
  clock: null,
  paused: null,
  dictation: null,
  times: {},
  skew: 0,
  replay: null,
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

/** A server event, or `reset`: the page reconnected and the server is about to replay the lesson. `replayed`
 *  carries when it came (`received`, this device's milliseconds), so the reducer reads no clock itself. */
export type Action = Exclude<ServerEvent, { type: 'replayed' }> | { type: 'replayed'; now: number; received: number } | { type: 'reset' }

export function reduce(state: LessonState, event: Action): LessonState {
  // While the server replays, its events build the lesson on the side; the page keeps showing the old one.
  if (event.type === 'reset') return { ...state, replay: { ...empty, skew: state.skew } }
  if (event.type === 'replayed') {
    const skew = event.now - event.received / 1000
    return state.replay ? { ...state.replay, skew, replay: null } : { ...state, skew }
  }
  if (state.replay) return { ...state, replay: step(state.replay, event) }
  return step(state, event)
}

function step(state: LessonState, event: Exclude<Action, { type: 'reset' | 'replayed' }>): LessonState {
  switch (event.type) {
    case 'started':
      return { ...empty, started: true, tutor: state.tutor, skew: state.skew }
    case 'plan':
      return { ...state, plan: event.minutes, session: event.session }
    case 'section':
      return { ...state, section: event.key, help: null, quiet: false }
    case 'line': {
      const raw = event.spans.map(([, t]) => t).join('')
      // The heading line of a card (after the blank line before it), then its indented lines.
      const covered = state.covering === 'heading' || (state.covering === 'body' && /^\s+\S/.test(raw))
      if (state.covering) state = { ...state, covering: state.covering === 'heading' ? (raw.trim() ? 'body' : 'heading') : covered ? 'body' : null }
      const hidden = covered || (state.quiet && /^\s+\S/.test(raw))
      const card = !hidden && inCard(state.current, raw, event.spans)
      const entry: Line = { kind: 'line', spans: event.spans, ...(hidden ? { hidden } : {}), ...(card ? { card } : {}),
        ...(event.part ? { part: event.part } : {}) }
      let entries = append(state, where(state, event.section), entry)
      if (state.current && !hidden) {
        state = { ...state, shown: [...state.shown, event.spans] }
        entries = shownAgain(entries, where(state, event.section), state.from, raw, card)
      }
      const quiet = state.quiet && hidden   // still within a result's text
      const said = raw.trim()
      const verdict = state.judging === null ? undefined : VERDICTS.find(([mark]) => said.startsWith(mark))?.[1]
      return verdict
        ? { ...state, quiet, judging: null, entries: settle(entries, state.judging!, { verdict }) }
        : { ...state, quiet, entries }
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
        ...(state.current ? { shown: state.shown } : {}),
      }
      return { ...state, asking: question, late: false, checking: false, judging: null, quiet: false, covering: null,
        entries: append(state, where(state, event.section), question) }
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
    case 'clock': {
      const { type: _type, ...clock } = event
      return { ...state, clock: { ...clock, version: (state.clock?.version ?? 0) + 1 },
        times: event.key ? { ...state.times, [event.key]: event.seconds } : state.times }
    }
    case 'dictation':
      return { ...state, dictation: { text: event.text, slips: event.slips, n: (state.dictation?.n ?? 0) + 1 } }
    case 'loading':
      return { ...state, loading: event.job }
    case 'material':
      return { ...state, material: { done: event.done, total: event.total, jobs: event.jobs, version: (state.material?.version ?? 0) + 1 } }
    case 'notice':
      return { ...state, notice: event.text }
    case 'lookup': {
      // The result of the look-up in progress keeps its number; anything else is a new look-up.
      const last = state.lookup
      const same = last !== null && last.text === event.text && last.result === null && event.result !== null
      return { ...state, lookup: { n: same ? last.n : (last?.n ?? 0) + 1, text: event.text, result: event.result } }
    }
    case 'kept':
      return { ...state, kept: { ...state.kept, [event.word]: event.keep } }
    case 'tutor': {
      // "thinking..." (answer null) is replaced by the answer to the same question
      const last = state.tutor.at(-1)
      const message: TutorMessage = { question: event.question, answer: event.answer,
        ...(event.words?.length ? { words: event.words } : {}), ...(event.hints ? { hints: true } : {}) }
      const tutor =
        last && last.question === event.question && last.answer === null
          ? [...state.tutor.slice(0, -1), message]
          : [...state.tutor, message]
      return { ...state, tutor }
    }
    case 'question': {
      const { type: _type, ...current } = event
      const key = where(state, event.section)
      return { ...state, current, quiet: false, shown: [], from: state.entries[key]?.length ?? 0,
        entries: append(state, key, { kind: 'start', exercise: current }) }
    }
    case 'result': {
      // The exercise's prompts (and any asked again) are drawn by the result from here on.
      const key = where(state, event.section)
      const list = (state.entries[key] ?? []).map((e, i) => (i >= state.from && e.kind === 'question' ? { ...e, judged: true } : e))
      const { type: _type, section: _section, ...data } = event
      const result: Result = { kind: 'result', data, exercise: state.current }
      return { ...state, current: null, quiet: true, shown: [], entries: { ...state.entries, [key]: [...list, result] } }
    }
    case 'word': {
      const { type: _type, section, ...data } = event
      return { ...state, covering: 'heading', entries: append(state, where(state, section), { kind: 'word', data }) }
    }
    case 'grammar': {
      const { type: _type, section, ...data } = event
      return { ...state, covering: 'heading', entries: append(state, where(state, section), { kind: 'grammar', data }) }
    }
    case 'item': {
      const { type: _type, section, ...data } = event
      return { ...state, entries: append(state, where(state, section), { kind: 'item', data }) }
    }
    case 'help':
      return { ...state, help: event.lines }
    case 'pause':
      return { ...state, paused: event.paused ? { auto: !!event.auto, at: event.at ?? Date.now() / 1000 } : null }
    case 'ended':
      return { ...state, ended: { text: event.text, slept: event.slept }, paused: null, asking: null, notice: null, loading: null, checking: false,
        clock: state.clock && { ...state.clock, running: false, version: state.clock.version + 1 } }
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

/** The exercise printed a line again (showing or hiding the pinyin prints it all again): the earlier copy
 *  is hidden, so it shows once. A sentence with blanks replaces the one before, with or without its pinyin. */
function shownAgain(entries: Record<string, Entry[]>, key: string, from: number, raw: string, card: boolean): Record<string, Entry[]> {
  const list = entries[key]
  const text = (e: Line) => e.spans.map(([, t]) => t).join('')
  const blanks = card && /____/.test(raw)
  if (!raw.trim()) return entries
  const same = (e: Entry, i: number) =>
    i >= from && i < list.length - 1 && e.kind === 'line' && !e.hidden &&
    (text(e) === raw || (blanks && !!e.card && /____/.test(text(e))))
  if (!list.some(same)) return entries
  return { ...entries, [key]: list.map((e, i) => (same(e, i) ? { ...(e as Line), hidden: true } : e)) }
}

/** A line the question card draws in its own way while its exercise is asked: a choice (mcq), a piece to put
 *  in order (rearrange), or the sentence with blanks to fill in (cloze, fill). */
function inCard(current: QuestionData | null, raw: string, spans: Span[]): boolean {
  switch (current?.kind) {
    case 'mcq':
      return /^\s+[A-D]\.\s/.test(raw)
    case 'rearrange':
      return /^\s+\d+\.\s/.test(raw)
    case 'cloze':
    case 'fill':
      return spans.some(([style]) => style === 'blank')
    default:
      return false
  }
}

/** The text of a choice or piece line ("   B. 王静想去北京"), styled, without its "B. ". */
export function afterKey(spans: Span[]): Span[] {
  const at = spans.findIndex(([style]) => style === 'key')
  if (at < 0) return spans
  const rest = spans.slice(at + 1)
  return rest.length && /^\.\s*/.test(rest[0][1])
    ? [[rest[0][0], rest[0][1].replace(/^\.\s*/, '')] as Span, ...rest.slice(1)].filter(([, t]) => t)
    : rest
}

/** The sections that show one question per page, with a page at the end. (Reading keeps its questions under
 *  the dialogue they are about.) */
export const PAGED = ['warmup', 'practice']

/** One exercise's page: where it starts, its lines and prompts, and its result once it's judged. */
export interface Page {
  exercise: QuestionData
  entries: Entry[]
  result: Result | null
}

/** A section's exercises as pages. A page takes everything from its start to the next one, except lines that
 *  belong to no question or verdict (the lesson going on after it). */
export function pages(entries: Entry[]): Page[] {
  const out: Page[] = []
  for (const e of entries) {
    if (e.kind === 'start') out.push({ exercise: e.exercise, entries: [], result: null })
    else if (out.length && (e.kind !== 'line' || e.part)) {
      const page = out[out.length - 1]
      page.entries.push(e)
      if (e.kind === 'result') page.result = e
    }
  }
  return out
}

/** The sections that show one item per page: a reading text with its questions, a new word, a grammar point. */
export const ITEMS = ['reading', 'words', 'grammar']

/** One item's page: what it is (n of total, its title) and everything from its start to the next item's. */
export interface ItemPage {
  n: number
  total: number
  title: string
  entries: Entry[]
}

/** A section's items as pages. An item starts at a reading's marker, a word card or a grammar note; lines before
 *  the first one (the section's own heading) belong to no page. */
export function itemPages(entries: Entry[]): ItemPage[] {
  const out: ItemPage[] = []
  for (const e of entries) {
    const start = e.kind === 'item' ? { n: e.data.n, total: e.data.total, title: e.data.title }
      : e.kind === 'word' ? { n: e.data.n, total: e.data.total, title: e.data.word }
      : e.kind === 'grammar' ? { n: e.data.n ?? out.length + 1, total: e.data.total ?? 0, title: e.data.name }
      : null
    if (start) out.push({ ...start, entries: [e] })
    else if (out.length) out[out.length - 1].entries.push(e)
  }
  const total = Math.max(0, ...out.map((p) => p.total))
  return out.map((p) => ({ ...p, total: Math.max(p.total, total, out.length) }))
}

/** Whether a question belongs to the Anki step (its plan, the limits, the review). */
export const isAnki = (q: Question | null) => !!(q?.data?.anki || q?.data?.limits || q?.data?.review)
