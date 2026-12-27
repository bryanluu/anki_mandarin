import { useEffect, useRef, useState } from 'react'
import { bag, pauseLabel, type Entry, type LessonState } from '../lesson'
import { SECTIONS, type Job } from '../protocol'
import { Elapsed } from './Elapsed'
import { Feedback } from './Feedback'
import { LookupCard } from './LookupCard'
import { SelectionLookup } from './SelectionLookup'
import type { Anchor } from './Popover'
import { GrammarNote, WordCard } from './Notes'
import { Line } from './Line'
import { QuestionCard } from './QuestionCard'

interface Props {
  state: LessonState
  onAnswer: (id: number, text: string) => void
  onHere: () => void
  onGone: () => void
  onStop: () => void
  onStart: () => void
  onLookup: (text: string) => void
  onKeep: (word: string, keep: boolean) => void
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

/** How far the part being waited for is: "1 of 2 written · 40 s", so a slow wait can be told from a stuck one.
 *  The seconds come from the server's count (sent on each change, and again to a page that reconnects). */
function WritingProgress({ job, version }: { job: Job | undefined; version: number }) {
  if (!job) return null
  if (job.state === 'waiting') return <span className="writing-progress">Waiting for the parts before it</span>
  return (
    <span className="writing-progress">
      {job.steps > 1 && `${job.done} of ${job.steps} written${job.state === 'writing' ? ' ·' : ''}`}
      {job.state === 'writing' && <Elapsed key={version} from={job.seconds} after={0} />}
    </span>
  )
}

export function LessonView({ state, onAnswer, onHere, onGone, onStop, onStart, onLookup, onKeep }: Props) {
  const area = useRef<HTMLDivElement>(null)
  const looking = state.started && !state.ended // look-up works during a lesson
  // Where the text being looked up is selected: the card sits by it (a typed look-up has no place).
  const [anchor, setAnchor] = useState<{ text: string; at: Anchor } | null>(null)
  const lookUp = (text: string, at?: Anchor) => {
    const by = at ?? anchor?.at // a word of a looked-up phrase: by the same text
    setAnchor(by ? { text, at: by } : null)
    onLookup(text)
  }
  // null: follow the lesson's own section. A tab you pick stays until you pick "back".
  const [picked, setPicked] = useState<string | null>(null)
  const shown = picked ?? state.section ?? 'intro'
  const entries = state.entries[shown] ?? []
  // The exercise being asked draws its choices, pieces or blanks in its card; afterwards they're back in place.
  const live = state.current && shown === state.section ? state.from : Infinity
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

  const asking = state.asking && following ? state.asking : null
  const job = (key: string) => state.material?.jobs.find((j) => j.key === key)
  // Not written yet: greyed out until Qwen has written it, with a spinner while it's being written.
  const unwritten = (key: string) => ['waiting', 'writing'].includes(job(key)?.state ?? '')

  return (
    <div className="lesson" ref={area}>
      {looking && <SelectionLookup area={area} onLookup={lookUp} />}
      {state.lookup && (
        <LookupCard key="lookup" lookup={state.lookup} kept={state.kept} onKeep={onKeep} onLookup={(text) => lookUp(text)}
          anchor={anchor?.text === state.lookup.text ? anchor.at : null} />
      )}
      <nav className="tabs" aria-label="Sections">
        {SECTIONS.filter((s) => s.key in state.plan || state.entries[s.key]?.length || s.key === state.section).map((s) => (
          <button
            key={s.key}
            className={`tab ${s.key === shown ? 'active' : ''} ${s.key === state.section ? 'current' : ''} ${unwritten(s.key) ? 'unwritten' : ''}`}
            aria-current={s.key === shown ? 'page' : undefined}
            disabled={s.key !== state.section && (!state.entries[s.key]?.length || unwritten(s.key))}
            onClick={() => setPicked(s.key === state.section ? null : s.key)}
          >
            <span aria-hidden="true">{s.emoji}</span> {s.title}
            {state.plan[s.key] ? <small> {state.plan[s.key]}′</small> : null}
            {/* Its part of the lesson, while Qwen writes it. */}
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
      <article className="transcript" aria-live="polite" hidden={entries.length === 0}>
        {entries.map((entry, i) =>
          entry.kind === 'line' ? (
            bag(entry) || entry.hidden || (entry.card && i >= live) ? null : <Line key={i} line={entry} />   // the bag is in the card
          ) : entry.kind === 'result' ? (
            <Feedback key={i} result={entry.data} exercise={entry.exercise} />
          ) : entry.kind === 'word' ? (
            <WordCard key={i} data={entry.data} />
          ) : entry.kind === 'grammar' ? (
            <GrammarNote key={i} data={entry.data} />
          ) : entry.answer !== undefined && !entry.judged && !(pauseLabel(entry.text) && entry.answer === '') ? (
            <Answered key={i} entry={entry} />
          ) : null,
        )}
        <div ref={end} />
      </article>

      {state.loading && following && (
        <div className="writing-wait" role="status">
          <span className="spinner big" aria-hidden="true" />
          <strong>Qwen is still writing {state.loading.title}</strong>
          <WritingProgress job={state.material?.jobs.find((j) => j.key === state.loading?.key)} version={state.material?.version ?? 0} />
          <span>It opens by itself. This wait isn't counted.</span>
        </div>
      )}

      {!following && (
        <button className="back" onClick={() => setPicked(null)}>
          ↩ Back to {SECTIONS.find((s) => s.key === state.section)?.title ?? 'the lesson'}
        </button>
      )}
      {asking && <QuestionCard key={asking.id} question={asking} exercise={state.current} draft={`${state.section}:${state.from}`} late={state.late} onAnswer={(t) => onAnswer(asking.id, t)} />}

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
      {!state.ended && !state.asking?.buttons.some((b) => b.send === ':q') && (   // a card has its own Stop
        <button className="stop-lesson" onClick={onStop} title="Stop like :q; your place is saved">
          ⏹ Stop
        </button>
      )}
    </div>
  )
}
