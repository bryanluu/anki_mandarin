import { useEffect, useRef, useState } from 'react'
import { bag, PAGED, pages, pauseLabel, text, type Entry, type LessonState, type Page } from '../lesson'
import { SECTIONS, type Job } from '../protocol'
import { VerdictIcon } from './VerdictIcon'
import { Elapsed } from './Elapsed'
import { Feedback } from './Feedback'
import { LookupCard } from './LookupCard'
import { SelectionLookup } from './SelectionLookup'
import type { Anchor } from './Popover'
import { GrammarNote, WordCard } from './Notes'
import { Line } from './Line'
import { QuestionCard } from './QuestionCard'
import { SectionEnd } from './SectionEnd'
import { Stepper } from './Stepper'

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

/** The line a question starts with: "✏️ 1/7 · Fill in the blank". */
const TITLE = /^\s*\S+ \d+\/\d+ · /

export function LessonView({ state, onAnswer, onHere, onGone, onStop, onStart, onLookup, onKeep }: Props) {
  const area = useRef<HTMLDivElement>(null)
  const top = useRef<HTMLDivElement>(null)
  const looking = state.started && !state.ended // look-up works during a lesson
  // Where the text being looked up is selected: the card sits by it (a typed look-up has no place).
  const [anchor, setAnchor] = useState<{ text: string; at: Anchor } | null>(null)
  const lookUp = (text: string, at?: Anchor) => {
    const by = at ?? anchor?.at // a word of a looked-up phrase: by the same text
    setAnchor(by ? { text, at: by } : null)
    onLookup(text)
  }
  // null: follow the lesson. A step you open stays until you go back.
  const [picked, setPicked] = useState<string | null>(null)
  // You set the pace in the paged sections: how many questions you've turned past, the sections you've gone on
  // from, and a question opened again from a section's end.
  const [turned, setTurned] = useState<Record<string, number>>({})
  const [released, setReleased] = useState<string[]>([])
  const [look, setLook] = useState<{ section: string; page: number } | null>(null)

  // A paged section the lesson has moved on from, but you haven't (its last verdict or its end page): it stays.
  const held = PAGED.find((k) => k !== state.section && !released.includes(k) && pages(state.entries[k] ?? []).length > 0)
  const current = state.section ?? 'intro'
  const shown = picked ?? held ?? current
  const entries = state.entries[shown] ?? []
  const paged = PAGED.includes(shown) && pages(entries).length > 0
  const following = shown === current
  // The exercise being asked draws its choices, pieces or blanks in its card; afterwards they're back in place.
  const live = state.current && following ? state.from : Infinity
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (following && !paged && picked === null) end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [entries.length, state.asking?.id, following, paged, picked])
  const at = turned[shown] ?? 0
  useEffect(() => {
    if (paged) top.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })   // a new page starts at its top
  }, [paged, at, shown, look])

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
  const open = (key: string) => {
    setLook(null)
    if (key === state.section) {
      setReleased((r) => [...r, ...PAGED.filter((k) => k !== key)])   // back to the lesson: nothing held
      setPicked(null)
    } else setPicked(key)
  }

  const draw = (list: Entry[], card: (i: number) => boolean) =>
    list.map((entry, i) =>
      entry.kind === 'line' ? (
        bag(entry) || entry.hidden || (entry.card && card(i)) ? null : <Line key={i} line={entry} />   // the bag is in the card
      ) : entry.kind === 'result' ? (
        <Feedback key={i} result={entry.data} exercise={entry.exercise} />
      ) : entry.kind === 'word' ? (
        <WordCard key={i} data={entry.data} />
      ) : entry.kind === 'grammar' ? (
        <GrammarNote key={i} data={entry.data} />
      ) : entry.kind === 'question' && entry.answer !== undefined && !entry.judged && !(pauseLabel(entry.text) && entry.answer === '') ? (
        <Answered key={i} entry={entry} />
      ) : null,
    )

  const card = asking && (
    <QuestionCard key={asking.id} question={asking} exercise={state.current} draft={`${state.section}:${state.from}`} late={state.late}
      onAnswer={(t) => onAnswer(asking.id, t)} />
  )
  const working = !state.ended && !asking && following && !state.loading && (
    <p className="working" role="status">
      <span className="spinner" aria-hidden="true" /> {state.checking ? 'Checking your answer…' : 'Working…'}
      <Elapsed />
    </p>
  )

  /** One question on its own page: its lines, its card while it's asked, its verdict and Next once judged. */
  const page = (p: Page, n: number, again: boolean) => {
    const asked = !p.result && following
    return (
      <section key={`${shown}-${n}-${again}`} className="page-card turn" aria-label={`Question ${p.exercise.n} of ${p.exercise.total}`}>
        <header className="page-head">
          <span className="page-count">{SECTIONS.find((s) => s.key === shown)?.title} {p.exercise.n}/{p.exercise.total}</span>
          <span className="page-kind">{p.exercise.title}</span>
          <span className="page-verdict">{p.result && <VerdictIcon verdict={p.result.data.verdict} />}</span>
        </header>
        {/* The title line the lesson prints is the header above. */}
        <div className="page-body">{draw(p.entries.filter((e) => !(e.kind === 'line' && TITLE.test(text(e)))), () => asked)}</div>
        {asked && (card || working)}
        {p.result && (
          <div className="actions">
            {again
              ? <button className="primary" onClick={() => setLook(null)}>Back to the end of {SECTIONS.find((s) => s.key === shown)?.title}</button>
              : <button className="primary" onClick={() => setTurned((t) => ({ ...t, [shown]: n + 1 }))}>
                  {p.exercise.n < p.exercise.total ? 'Next question' : 'Next'}
                </button>}
          </div>
        )}
      </section>
    )
  }

  let view
  if (paged) {
    const list = pages(entries)
    const pause = asking && pauseLabel(asking.text)
    const finished = !!state.ended || state.section !== shown || !!pause
    if (look?.section === shown && list[look.page]) view = page(list[look.page], look.page, true)
    else if (at < list.length) view = page(list[at], at, false)
    else if (finished)
      view = (
        <SectionEnd section={shown} pages={list} seconds={state.times[shown]}
          next={state.ended ? null : state.section !== shown ? state.section : SECTIONS[SECTIONS.findIndex((s) => s.key === shown) + 1]?.key ?? null}
          onOpen={(n) => setLook({ section: shown, page: n })}
          onGoOn={() => {
            if (pause && asking) onAnswer(asking.id, '')
            setReleased((r) => [...r, shown])
            setPicked(null)
          }} />
      )
    else view = working
  } else {
    view = (
      <>
        <article className="transcript" aria-live="polite" hidden={entries.length === 0}>
          {draw(entries, (i) => i >= live)}
          <div ref={end} />
        </article>
        {card}
        {working}
      </>
    )
  }

  return (
    <div className="lesson" ref={area}>
      <div ref={top} className="lesson-top" />
      {looking && <SelectionLookup area={area} onLookup={lookUp} />}
      {state.lookup && (
        <LookupCard key="lookup" lookup={state.lookup} kept={state.kept} onKeep={onKeep} onLookup={(text) => lookUp(text)}
          anchor={anchor?.text === state.lookup.text ? anchor.at : null} />
      )}
      <Stepper state={state} shown={shown} unwritten={unwritten} writing={(k) => job(k)?.state === 'writing'}
        locked={(k) => k !== state.section && (!state.entries[k]?.length || unwritten(k))} onOpen={open} />

      {state.notice && (
        <div className="banner notice" role="alert">
          <span>{state.notice}</span>
          <button onClick={onHere}>👋 I'm here</button>
          <button className="danger" onClick={onGone}>⏹ Stop the lesson</button>
        </div>
      )}
      {view}

      {state.loading && following && (
        <div className="writing-wait" role="status">
          <span className="spinner big" aria-hidden="true" />
          <strong>Qwen is still writing {state.loading.title}</strong>
          <WritingProgress job={state.material?.jobs.find((j) => j.key === state.loading?.key)} version={state.material?.version ?? 0} />
        </div>
      )}

      {picked !== null && picked !== state.section && !state.ended && (
        <button className="back" onClick={() => open(state.section ?? 'intro')}>
          Back to {SECTIONS.find((s) => s.key === state.section)?.title ?? 'the lesson'}
        </button>
      )}

      {state.ended && (
        <div className="banner ended" role="status">
          <span>{state.ended.text}</span>
          <button className="primary" onClick={onStart}>{state.ended.slept ? 'Continue' : 'Start a lesson'}</button>
        </div>
      )}
      {!state.ended && !state.asking?.buttons.some((b) => b.send === ':q') && (   // a card has its own Stop
        <button className="stop-lesson" onClick={onStop} title="Stop like :q; your place is saved">
          Stop
        </button>
      )}
    </div>
  )
}
