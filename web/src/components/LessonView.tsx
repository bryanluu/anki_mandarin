import { useEffect, useRef, useState } from 'react'
import { bag, type Entry, type LessonState } from '../lesson'
import { SECTIONS } from '../protocol'
import { Elapsed } from './Elapsed'
import { Line } from './Line'
import { QuestionCard } from './QuestionCard'
import { Writing } from './Writing'

interface Props {
  state: LessonState
  onAnswer: (id: number, text: string) => void
  onHere: () => void
  onGone: () => void
  onStop: () => void
  onStart: () => void
}

function Answered({ entry }: { entry: Extract<Entry, { kind: 'question' }> }) {
  const said = entry.answer === null ? 'stopped' : entry.answer === '' ? '⏎' : entry.answer
  return (
    <div className="answered">
      <span className="answered-q">{entry.text}</span>{' '}
      <span className={`answered-a ${entry.verdict ?? ''}`}>▶ {said ?? '…'}</span>
    </div>
  )
}

export function LessonView({ state, onAnswer, onHere, onGone, onStop, onStart }: Props) {
  // null: follow the lesson's own section. A tab you pick stays until you pick "back".
  const [picked, setPicked] = useState<string | null>(null)
  const shown = picked ?? state.section ?? 'intro'
  const entries = state.entries[shown] ?? []
  const end = useRef<HTMLDivElement>(null)
  const following = picked === null || picked === state.section

  useEffect(() => {
    if (following) end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [entries.length, state.asking?.id, following])

  if (!state.started) {
    return (
      <div className="empty-state">
        <p>No lesson is running.</p>
        <button className="primary" onClick={onStart}>Start today's lesson</button>
      </div>
    )
  }

  const lines = entries.filter((e) => e.kind === 'line')
  const lastBag = [...lines].reverse().map(bag).find((b) => b !== null) ?? null
  const asking = state.asking && following ? state.asking : null
  const job = (key: string) => state.material?.jobs.find((j) => j.key === key)
  const waitingFor = state.loading ? job(state.loading.key) : undefined

  return (
    <div className="lesson">
      <nav className="tabs" aria-label="Sections">
        {SECTIONS.filter((s) => s.key in state.plan || state.entries[s.key]?.length || s.key === state.section).map((s) => (
          <button
            key={s.key}
            className={`tab ${s.key === shown ? 'active' : ''} ${s.key === state.section ? 'current' : ''}`}
            aria-current={s.key === shown ? 'page' : undefined}
            disabled={!state.entries[s.key]?.length && s.key !== state.section}
            onClick={() => setPicked(s.key === state.section ? null : s.key)}
          >
            <span aria-hidden="true">{s.emoji}</span> {s.title}
            {state.plan[s.key] ? <small> {state.plan[s.key]}′</small> : null}
            {/* Its part of the lesson, while Qwen writes it (like the terminal app's overview). */}
            {job(s.key)?.state === 'writing' && <span className="spinner small" role="img" aria-label="being written" />}
            {job(s.key)?.state === 'trouble' && <span role="img" aria-label="had a problem"> ⚠️</span>}
          </button>
        ))}
      </nav>

      {state.notice && (
        <div className="banner notice" role="alert">
          <span>{state.notice}</span>
          <button onClick={onHere}>👋 I'm here</button>
          <button className="danger" onClick={onGone}>⏹ Stop the lesson</button>
        </div>
      )}
      {state.loading && (
        <div className="banner loading" role="status">
          <span>
            <span className="spinner" aria-hidden="true" /> Qwen is still writing {state.loading.emoji} {state.loading.title}
            {waitingFor && ` (${waitingFor.done}/${waitingFor.steps})`}… It opens by itself; this wait isn't counted.
            <Elapsed key={state.loading.key} />
          </span>
        </div>
      )}

      {state.material && !state.ended && <Writing material={state.material} />}

      <article className="transcript" aria-live="polite">
        {entries.map((entry, i) =>
          entry.kind === 'line' ? (
            <Line key={i} line={entry} />
          ) : entry.answer !== undefined ? (
            <Answered key={i} entry={entry} />
          ) : null,
        )}
        <div ref={end} />
      </article>

      {!following && (
        <button className="back" onClick={() => setPicked(null)}>
          ↩ Back to {SECTIONS.find((s) => s.key === state.section)?.title ?? 'the lesson'}
        </button>
      )}
      {asking && <QuestionCard key={asking.id} question={asking} bag={lastBag} late={state.late} onAnswer={(t) => onAnswer(asking.id, t)} />}

      {state.ended && (
        <div className="banner ended" role="status">
          <span>{state.ended.text}</span>
          <button className="primary" onClick={onStart}>{state.ended.slept ? '▶️ Continue' : 'Start a lesson'}</button>
        </div>
      )}
      {!state.ended && !asking && following && !state.loading && (
        <p className="working" role="status">
          <span className="spinner" aria-hidden="true" /> {state.checking ? 'Checking your answer…' : 'Working…'}
          <Elapsed />
        </p>
      )}
      {!state.ended && (
        <button className="stop-lesson" onClick={onStop} title="Stop like :q; your place is saved">
          ⏹ Stop
        </button>
      )}
    </div>
  )
}
