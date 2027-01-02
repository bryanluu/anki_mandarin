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

/** A question as the lesson asks it, without its answer (exercises.question_data). */
export interface QuestionData {
  kind: 'mcq' | 'cloze' | 'fill' | 'rearrange' | 'reply' | 'translate' | 'fix'
  title: string
  n: number
  total: number
  /** The textbook text it's about (e.g. 4A-L01-T1), if any. */
  text: string | null
  warmup: boolean
  /** The word bag: the answers among a few other words. Empty when there is none. */
  bag: string[]
  q?: string
  options?: string[]
  /** cloze and fill: the text around the blanks, one more part than blanks. */
  parts?: string[]
  pinyin?: string[]
  pieces?: string[]
  lines?: { speaker: string; zh: string | null }[]
  en?: string
  /** translate, fix: the word the answer has to use, checked before it's marked ("" or absent: none). */
  word?: string
  sentence?: string
  /** The names in its texts and their style in the lesson ("who0" a speaker's colour, "name" grey). */
  names?: Record<string, string>
}

/** A new word's card (lesson_flow.word_data). */
/** Where a reading text starts: its page begins here (words and grammar points start pages by their own data). */
/** A Chinese word the tutor named in its answer: a chip that looks it up. */
export interface TutorWord {
  word: string
  pinyin: string
}

export interface ItemData {
  n: number
  total: number
  title: string
  kind: 'text'
}

export interface WordData {
  n: number
  total: number
  word: string
  pinyin: string
  meanings: { pos: string; gloss: string }[]
  structure: string
  examples: { zh: string; en: string }[]
  note: string
  context: string[]
}

/** A grammar point with its English note (lesson_flow.grammar_data). Note fields are blank without a note. */
export interface GrammarData {
  /** Which point of the day's (1 of 2); older lessons' data has none. */
  n?: number
  total?: number
  name: string
  pattern: string
  /** The textbook text it's from (4A-L04-T3). */
  text: string
  /** The pattern's words (既, 又), marked in the examples. */
  fragments: string[]
  /** A pair's other form (来不及 of 来得及/来不及): coloured apart. */
  negative?: string[]
  /** [word, pinyin] of the pattern's words, where known. */
  sounds: [string, string][]
  meaning: string
  structure: string
  usage: string[]
  /** Each example with its English, blank if the note has none. */
  examples: { zh: string; en: string }[]
  other_uses: string
}

/** How an answer was judged (exercises.result_data). */
export interface ResultData {
  verdict: 'good' | 'slip' | 'bad' | 'skipped' | 'flagged'
  how: string
  yours: string
  answer: string
  /** Qwen's corrected version of yours, when it differs from the answer. */
  better: string
  reason: string
  why: string
  clean: boolean
  claimed_clean: boolean
  /** The solution's measure word, when the answer had another one in its place (条 for 个), else "". */
  measure?: string
  /** A retell cloze's wrong blanks, each with Qwen's reason (none when it couldn't say, or for empty blanks). */
  reasons?: { blank: number; yours: string; answer: string; reason: string }[]
}

/** What a prompt is for, as values. */
export interface PromptData {
  /** The answer can't be judged yet, as a translation without its word: why, and the word. */
  retry?: string
  word?: string
  /** Before the Anki review: the plan (lesson_flow.run_lesson). */
  anki?: AnkiPlan
  /** During the Anki review: Enter is Done, p pauses; paused: Enter goes on. */
  review?: { minutes: number; paused: boolean }
  /** A y/N question to change the deck's daily limits: [now, then] of each. */
  limits?: { new: [number, number]; reviews: [number, number]; copy: boolean }
}

export interface AnkiPlan {
  /** Minutes the review gets, of the session's. */
  minutes: number
  session: number
  reviews: number
  new: number
  /** Reviews that don't fit and wait for tomorrow. */
  carried: number
  synced: boolean
  /** Seconds of the lesson so far that count. */
  learned: number
}

/** A character that may be a dictation slip (dictation.slips): where it is in the text, and what to offer. */
export interface Slip {
  at: number
  typed: string
  /** [character, pinyin], the typed one and the right one among them. */
  choices: [string, string][]
}

export type ServerEvent =
  | { type: 'started' }
  | { type: 'plan'; minutes: Record<string, number>; session: number }
  | { type: 'section'; key: string }
  /** part: the lines of a question or of its verdict, which the page draws from their data. */
  | { type: 'line'; section: string | null; spans: Span[]; part?: 'question' | 'result' | 'plan' | 'results' | 'item' }
  /** The learn-time clock: seconds that count today and in section `key`; the page counts on while running,
   *  from `at` (the server's Unix seconds when it was sent; older servers send none). */
  | { type: 'clock'; total: number; key: string | null; seconds: number; running: boolean; at?: number }
  /** The end of the replay on (re)connecting, with the server's time (Unix seconds) to set the page's clocks by. */
  | { type: 'replayed'; now: number }
  /** Possible dictation slips in typed Chinese (an answer, against its solution; else the word list). */
  | { type: 'dictation'; text: string; slips: Slip[] }
  | {
      type: 'prompt'
      id: number
      section: string | null
      text: string
      actions: [string, string][]
      buttons: Button[]
      choices: string[]
      data?: PromptData | null
    }
  | ({ type: 'question'; section: string | null } & QuestionData)
  | ({ type: 'result'; section: string | null } & ResultData)
  | ({ type: 'word'; section: string | null } & WordData)
  | ({ type: 'grammar'; section: string | null } & GrammarData)
  | ({ type: 'item'; section: string | null } & ItemData)
  | { type: 'answered'; id: number; text: string | null }
  | { type: 'late'; id: number }
  | { type: 'loading'; job: { key: string; emoji: string; title: string } | null }
  | { type: 'material'; done: number; total: number; jobs: Job[] }
  | { type: 'notice'; text: string | null }
  | { type: 'tutor'; question: string; answer: string | null; words?: TutorWord[]; hints?: boolean }
  /** Text looked up (selected on the page, or typed as ?word): result null while it's being looked up. */
  | { type: 'lookup'; text: string; result: LookupResult | null }
  /** A looked-up word's "Make a card" tick, from any tab. */
  | { type: 'kept'; word: string; keep: boolean }
  | { type: 'help'; lines: string[] }
  | { type: 'ended'; text: string; slept: boolean }
  /** Paused (from any tab, or by itself while the page was out of sight) or resumed. `at`: when it began, Unix seconds. */
  | { type: 'pause'; paused: boolean; auto?: boolean; at?: number }

/** A look-up's result (lookup.Lookup): a word, a phrase broken into words, or nothing found. */
export type LookupResult =
  | {
      kind: 'word'
      word: string
      pinyin: string
      meaning: string
      /** deck: in your deck (tagged, made due); today: one of today's new words; new: not in the deck. */
      status: 'deck' | 'today' | 'new'
      /** For a deck word: what was done (review: due today; learning: comes up anyway; suspended; unknown). */
      deck: 'review' | 'learning' | 'suspended' | 'unknown' | null
      example: { zh: string; en: string } | null
      /** For a new word: the "Make a card" tick. */
      keep: boolean | null
      note: string
    }
  | { kind: 'phrase'; text: string; translation: string; words: { word: string; pinyin: string; gloss: string; today?: boolean }[] }
  | { kind: 'none'; text: string; note: string }

export type ClientMessage =
  | { type: 'answer'; id: number; text: string }
  | { type: 'here' }
  | { type: 'gone' }
  | { type: 'stop' }
  /** Pause the lesson: `auto` when the page was hidden, which began `ago` seconds ago. */
  | { type: 'pause'; auto?: boolean; ago?: number }
  | { type: 'resume' }
  | { type: 'tutor'; question: string }
  | { type: 'lookup'; text: string }
  | { type: 'keep'; word: string; keep: boolean }
  /** Check typed Chinese for dictation slips: an answer (against its solution) or other text. */
  | { type: 'dictation'; text: string; answer: boolean }
  /** A slip fixed on the page, for the log. */
  | { type: 'slip'; typed: string; picked: string }

/** What the server runs: its branch, and its commit as a short and a full hash. */
export interface Live {
  branch: string
  commit: string
  sha: string
}

export interface Status {
  running: string | null
  here: boolean
  anki: boolean
  ollama: boolean
  /** Today's lesson is begun but not done: the Home button offers to continue it. */
  unfinished?: boolean
  /** The branch and short commit the server runs (null outside a git checkout). */
  version?: Live | null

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
