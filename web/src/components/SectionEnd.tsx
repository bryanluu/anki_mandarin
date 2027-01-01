import { Key } from './Key'
import type { Page } from '../lesson'
import { SECTIONS } from '../protocol'
import { VERDICT_LABELS } from '../verdicts'
import { VerdictIcon } from './VerdictIcon'

/** The word a question practised, to tell the rows apart: its word, or — when it has none (a rearrangement's
 *  pieces, a comprehension question's choices) — the answer's first characters. */
function word(page: Page): string {
  const { exercise, result } = page
  if (exercise.word) return exercise.word
  if (!result?.data.answer) return ''
  if (exercise.kind === 'fill' || exercise.kind === 'cloze') return result.data.answer
  // A choice's answer is "A. 切菜的时候": its letter says nothing on its own.
  const answer = exercise.kind === 'mcq' ? result.data.answer.replace(/^[A-D]\.\s*/, '') : result.data.answer
  const chars = [...answer]
  return chars.length > 6 ? `${chars.slice(0, 6).join('')}…` : answer
}

const minutes = (seconds: number) => (seconds >= 60 ? `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s` : `${Math.round(seconds)} s`)

interface Props {
  section: string
  pages: Page[]
  seconds: number | undefined
  /** Where the lesson goes next, or null while it isn't known yet. */
  next: string | null
  onOpen: (page: number) => void
  onGoOn: () => void
  /** A section of texts (Reading): its questions by text, each text on its own line with its score. */
  texts?: { n: number; total: number; pages: Page[] }[]
}

/** Right out of judged: a flagged question isn't counted either way. */
function score(pages: Page[]) {
  const judged = pages.filter((p) => p.result && p.result.data.verdict !== 'flagged')
  return { right: judged.filter((p) => ['good', 'slip'].includes(p.result!.data.verdict)).length, judged: judged.length }
}

/** The end of a section: how it went, a row per question that opens it, and a button to go on. Shown after the
 *  last question too, so its verdict is seen before moving on. */
export function SectionEnd({ section, pages, seconds, next, onOpen, onGoOn, texts }: Props) {
  const name = SECTIONS.find((s) => s.key === section)?.title ?? 'Section'
  // "Readings done" when there were several texts; the score beside it then needs no name of its own.
  const title = texts?.length && texts[0].total > 1 ? `${name}s` : name
  const { right, judged } = score(pages)
  const flagged = pages.filter((p) => p.result?.data.verdict === 'flagged').length
  // Texts done (every question answered) out of all the texts: "Readings: 2/2 complete".
  const done = texts?.filter((t) => t.pages.every((p) => p.result)).length ?? 0
  const to = SECTIONS.find((s) => s.key === next)?.title
  const row = (p: Page) => {
    const i = pages.indexOf(p)
    return (
      <li key={i}>
        <button className="row-link" onClick={() => onOpen(i)}
          aria-label={`${p.exercise.title} ${word(p)}: ${VERDICT_LABELS[p.result?.data.verdict ?? 'skipped'].toLowerCase()}`}>
          <VerdictIcon verdict={p.result?.data.verdict ?? 'skipped'} size={20} />
          <span className="row-kind">{p.exercise.title}</span>
          <span className="row-word" lang="zh">{word(p)}</span>
          <svg className="chevron" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
        </button>
      </li>
    )
  }
  return (
    <section className="section-end turn" aria-label={`${title} done`}>
      <div className="end-head">
        <h2>{title} done</h2>
        <span className="end-score">{texts?.length ? `${done}/${texts[0].total} complete` : `${right} of ${judged} right`}</span>
        {flagged > 0 && <span className="end-flagged">{flagged} flagged</span>}
        {seconds !== undefined && <span className="end-time">{minutes(seconds)}</span>}
      </div>
      <ul className="end-rows">
        {texts?.length
          // Each text's line carries its score (right out of its questions), its questions under it.
          ? texts.filter((t) => t.pages.length).map((t) => [
              <li key={`text-${t.n}`} className="end-group">
                <span className="row-kind">{name} {t.n}</span>
                <span className="end-group-score">{score(t.pages).right}/{score(t.pages).judged}</span>
              </li>,
              ...t.pages.map(row),
            ])
          : pages.map(row)}
      </ul>
      <div className="actions">
        <button className="primary" autoFocus data-key="Enter" onClick={onGoOn}>{to ? `Go on to ${to}` : 'Go on'} <Key k="Enter" /></button>
      </div>
    </section>
  )
}
