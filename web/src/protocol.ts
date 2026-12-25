// The messages between the page and the lesson. They mirror scripts/study/web_screen.py:
// the server sends ServerEvents on the WebSocket, and the page sends ClientMessages back.

/** A piece of a line in one style: ["who0", "王静："]. The style is "" for plain text. */
export type Span = [style: string, text: string]

export interface Button {
  label: string
  /** What pressing it answers: "" for Enter, "y", ":q"... */
  send: string
  key: string
}

/** One part of the lesson that Qwen writes in the background (generation.Job). */
export interface Job {
  key: string
  emoji: string
  title: string
  state: 'waiting' | 'writing' | 'ready' | 'trouble'
  done: number
  steps: number
  /** Time spent writing it when this was sent; the page counts on from there while it's writing. */
  seconds: number
  problems: string[]
}

export type ServerEvent =
  | { type: 'started' }
  | { type: 'plan'; minutes: Record<string, number>; session: number }
  | { type: 'section'; key: string }
  | { type: 'line'; section: string | null; spans: Span[] }
  | {
      type: 'prompt'
      id: number
      section: string | null
      text: string
      actions: [string, string][]
      buttons: Button[]
      choices: string[]
    }
  | { type: 'answered'; id: number; text: string | null }
  | { type: 'late'; id: number }
  | { type: 'loading'; job: { key: string; emoji: string; title: string } | null }
  | { type: 'material'; done: number; total: number; jobs: Job[] }
  | { type: 'notice'; text: string | null }
  | { type: 'tutor'; question: string; answer: string | null }
  | { type: 'help'; lines: string[] }
  | { type: 'ended'; text: string; slept: boolean }

export type ClientMessage =
  | { type: 'answer'; id: number; text: string }
  | { type: 'here' }
  | { type: 'gone' }
  | { type: 'stop' }
  | { type: 'tutor'; question: string }

export interface Status {
  running: string | null
  here: boolean
  anki: boolean
  ollama: boolean
}

export interface Part {
  key: string
  emoji: string
  title: string
  minutes: number
  away: number
  ignored: boolean
}

export interface Run {
  day: string
  index: number
  started: string
  plan: number | null
  lesson_minutes: number
  parts: Part[]
}

/** The lesson's parts, in order, as in lesson_flow.PLAN. */
export const SECTIONS: { key: string; emoji: string; title: string }[] = [
  { key: 'intro', emoji: '🎓', title: 'Intro' },
  { key: 'warmup', emoji: '🔥', title: 'Warm-up' },
  { key: 'reading', emoji: '📖', title: 'Reading' },
  { key: 'words', emoji: '🆕', title: 'New words' },
  { key: 'grammar', emoji: '📐', title: 'Grammar' },
  { key: 'practice', emoji: '✏️', title: 'Practice' },
  { key: 'anki', emoji: '🗂️', title: 'Anki review' },
  { key: 'finish', emoji: '🏁', title: 'Results' },
]
