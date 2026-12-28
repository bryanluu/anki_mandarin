import type { LessonState } from '../lesson'
import { SECTIONS, type QuestionData, type ResultData } from '../protocol'
import { clock } from '../ticking'
import { VerdictIcon } from './VerdictIcon'

const MARKED = ['warmup', 'reading', 'practice']

interface Marked {
  exercise: QuestionData | null
  data: ResultData
}

/** Each section's marked questions, in order. */
function marked(state: LessonState, key: string): Marked[] {
  const found: Marked[] = []
  for (const e of state.entries[key] ?? []) if (e.kind === 'result') found.push({ exercise: e.exercise ?? null, data: e.data })
  return found
}

/** A step's time, as the section-end page says it. */
const minutes = (seconds?: number) => (seconds === undefined ? '' : seconds < 60 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 60)} min`)

const counted = (list: Marked[]) => list.filter((m) => m.data.verdict !== 'flagged')
const right = (list: Marked[]) => list.filter((m) => m.data.verdict === 'good' || m.data.verdict === 'slip').length

function Chevron() {
  return <svg className="chevron" width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
}

interface Props {
  state: LessonState
  /** Opens a section, or one of its questions (by its place among the section's questions). */
  onOpen: (section: string, question?: number) => void
}

/** The lesson's results: a row per section that opens it, a bar with one segment per question, and the flagged ones. */
export function Results({ state, onOpen }: Props) {
  const rows = MARKED.map((key) => ({ key, title: SECTIONS.find((s) => s.key === key)!.title, list: marked(state, key) }))
    .filter((r) => r.list.length > 0)
  const all = rows.flatMap((r) => r.list)
  const flagged = rows.flatMap((r) => r.list.map((m, i) => ({ ...m, key: r.key, title: r.title, i })).filter((m) => m.data.verdict === 'flagged'))
  const learned = state.clock?.total ?? 0
  return (
    <section className="results turn" aria-label="Results">
      <header className="end-head">
        <h2>Results</h2>
        <span className="end-score">{right(all)} of {counted(all).length} right</span>
        {learned > 0 && <span className="end-time">{clock(learned)} learned</span>}
      </header>
      <div className="results-table" role="list">
        <div className="results-row results-labels" aria-hidden="true">
          <span>Step</span><span>Questions</span><span className="num">Right</span><span className="num">Answered</span><span className="num">Time</span><span />
        </div>
        {rows.map((r) => {
          const answered = r.list.filter((m) => !['skipped', 'flagged'].includes(m.data.verdict)).length
          return (
            <div role="listitem" key={r.key}>
              <button className="row-link results-row" onClick={() => onOpen(r.key)}
                aria-label={`${r.title}: ${right(r.list)} of ${counted(r.list).length} right, ${answered} answered${state.times[r.key] !== undefined ? `, ${minutes(state.times[r.key])}` : ''}`}>
                <span className="results-name">{r.title}</span>
                <span className="results-bar" aria-hidden="true">
                  {r.list.map((m, i) => <i key={i} className={`seg ${m.data.verdict}`} />)}
                </span>
                <span className="num">{right(r.list)}/{counted(r.list).length}</span>
                <span className="num">{answered}</span>
                <span className="num">{minutes(state.times[r.key])}</span>
                <Chevron />
              </button>
            </div>
          )
        })}
      </div>
      {flagged.length > 0 && (
        <div className="flagged">
          <h3>Flagged</h3>
          <ul className="end-rows">
            {flagged.map((m) => (
              <li key={`${m.key}-${m.i}`}>
                <button className="row-link" onClick={() => onOpen(m.key, m.i)}>
                  <VerdictIcon verdict="flagged" />
                  <span className="row-kind">{m.title}, question {m.i + 1}</span>
                  <span className="row-word">{m.exercise?.title}</span>
                  <Chevron />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
