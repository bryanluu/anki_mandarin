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
}

/** The end of a section: how it went, a row per question that opens it, and a button to go on. Shown after the
 *  last question too, so its verdict is seen before moving on. */
export function SectionEnd({ section, pages, seconds, next, onOpen, onGoOn }: Props) {
  const title = SECTIONS.find((s) => s.key === section)?.title ?? 'Section'
  const judged = pages.filter((p) => p.result && p.result.data.verdict !== 'flagged')
  const right = judged.filter((p) => ['good', 'slip'].includes(p.result!.data.verdict)).length
  const flagged = pages.length - judged.length
  const to = SECTIONS.find((s) => s.key === next)?.title
  return (
    <section className="section-end turn" aria-label={`${title} done`}>
      <div className="end-head">
        <h2>{title} done</h2>
        <span className="end-score">{right} of {judged.length} right</span>
        {flagged > 0 && <span className="end-flagged">{flagged} flagged</span>}
        {seconds !== undefined && <span className="end-time">{minutes(seconds)}</span>}
      </div>
      <ul className="end-rows">
        {pages.map((p, i) => (
          <li key={i}>
            <button className="row-link" onClick={() => onOpen(i)}
              aria-label={`${p.exercise.title} ${word(p)}: ${VERDICT_LABELS[p.result?.data.verdict ?? 'skipped'].toLowerCase()}`}>
              <VerdictIcon verdict={p.result?.data.verdict ?? 'skipped'} size={20} />
              <span className="row-kind">{p.exercise.title}</span>
              <span className="row-word" lang="zh">{word(p)}</span>
              <svg className="chevron" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
            </button>
          </li>
        ))}
      </ul>
      <div className="actions">
        <button className="primary" autoFocus data-key="Enter" onClick={onGoOn}>{to ? `Go on to ${to}` : 'Go on'} <Key k="Enter" /></button>
      </div>
    </section>
  )
}
