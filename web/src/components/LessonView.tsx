import { Key } from './Key'
import { useEffect, useRef, useState } from 'react'
import { bag, isAnki, itemPages, ITEMS, PAGED, pages, pauseLabel, text, type Entry, type ItemPage, type LessonState, type Page } from '../lesson'
import { SECTIONS, type Job, type QuestionData, type ResultData } from '../protocol'
import { VerdictIcon } from './VerdictIcon'
import { Elapsed } from './Elapsed'
import { LookupCard } from './LookupCard'
import { SelectionLookup } from './SelectionLookup'
import type { Anchor } from './Popover'
import { GrammarNote, WordCard } from './Notes'
import { Line } from './Line'
import { AnkiStep } from './AnkiStep'
import { ExerciseCard } from './ExerciseCard'
import { Results } from './Results'
import { QuestionCard } from './QuestionCard'
import { SectionEnd } from './SectionEnd'
import { Stepper } from './Stepper'
import { PauseCard } from './PauseCard'
import { useAutoPause } from '../pausing'
import { usePresence } from '../activity'

interface Props {
  state: LessonState
  onAnswer: (id: number, text: string) => void
  onHere: () => void
  onGone: () => void
  onStop: () => void
  /** Pause the lesson: by you, or by itself (`auto`) after the page was out of sight `ago` seconds. */
  onPause: (auto: boolean, ago: number) => void
  onResume: () => void
  onStart: () => void
  onLookup: (text: string) => void
  onKeep: (word: string, keep: boolean) => void
  onDictation: (text: string) => void
  onSlip: (typed: string, picked: string) => void
  /** Whether the page can reach the server: its clocks stand still while it can't. */
  connected?: boolean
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
// Sections of item pages that ask questions too (Reading's comprehension): they end at a summary like the paged ones.
const SUMMED = ['reading']

const PLACE = 'lesson-place'
function readPlace(lesson: string): { turned: Record<string, number>; released: string[] } | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(PLACE) ?? 'null')
    return saved?.lesson === lesson ? saved : null
  } catch {
    return null
  }
}

export function LessonView({ state, onAnswer, onHere, onGone, onStop, onPause, onResume, onStart, onLookup, onKeep, onDictation, onSlip, connected = true }: Props) {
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
  // The item page looked at in a reading, words or grammar section; none: the latest, where the lesson is.
  const [itemAt, setItemAt] = useState<Record<string, number | null>>({})
  const [released, setReleased] = useState<string[]>([])
  // A section of item pages with questions (Reading) ends at a summary too: the one open, if any.
  const [ending, setEnding] = useState<string | null>(null)
  // Kept for the tab by lesson (its first line names the day and texts), so a reload comes back to the same page.
  const first = state.entries.intro?.find((e) => e.kind === 'line' && text(e).trim())
  const lesson = first?.kind === 'line' ? text(first) : ''
  const [placed, setPlaced] = useState('')
  if (lesson && lesson !== placed) {
    setPlaced(lesson)
    const saved = readPlace(lesson)
    setTurned(saved?.turned ?? {})
    setReleased(saved?.released ?? [])
  }
  useEffect(() => {
    if (lesson) sessionStorage.setItem(PLACE, JSON.stringify({ lesson, turned, released }))
  }, [lesson, turned, released])
  const [look, setLook] = useState<{ section: string; page: number } | null>(null)
  // A measure word to make a card of (after a wrong one): looked up, then ticked if it's not in the deck.
  const [adding, setAdding] = useState<string | null>(null)
  const found = adding && state.lookup?.text === adding && state.lookup.result?.kind === 'word' ? state.lookup.result : null
  const [ticked, setTicked] = useState<string | null>(null)
  if (found && found.status === 'new' && ticked !== adding && !state.kept[adding!]) {
    setTicked(adding)
    onKeep(adding!, true)
  }
  const wordStatus = (word: string) =>
    adding !== word ? null
      : !found ? `Looking up ${word}…`
      : found.status === 'deck' ? `${word} is in your deck: ${found.deck === 'review' ? 'due today' : 'it will come up'}`
      : found.status === 'today' ? `${word} is one of today's new words`
      : state.kept[word] ? `${word} will be a new card` : `${word} won't be a card`

  // A paged section the lesson has moved on from, but you haven't (its last verdict or its end page): it stays.
  const held = PAGED.find((k) => k !== state.section && !released.includes(k) && pages(state.entries[k] ?? []).length > 0)
  const current = state.section ?? 'intro'
  const shown = picked ?? held ?? current
  const entries = state.entries[shown] ?? []
  const paged = PAGED.includes(shown) && pages(entries).length > 0
  const following = shown === current
  // Where the lesson is: a paged section waiting at its end, or the step running. Back buttons go there.
  const here = held ?? current
  const hereTitle = SECTIONS.find((s) => s.key === here)?.title ?? 'the lesson'
  const backHere = () => {
    setLook(null)
    setPicked(null)
  }
  // The exercise being asked draws its choices, pieces or blanks in its card; afterwards they're back in place.
  const live = state.current && following ? state.from : Infinity
  const end = useRef<HTMLDivElement>(null)
  // A break: Pause, or leaving the page. Stop lives on the pause screen. Not during the Anki review, which
  // counts from Start to Done while you're in the Anki app.
  const paused = state.paused && !state.ended ? state.paused : null
  const reviewing = !!state.asking?.data?.review
  useAutoPause(state.started && !!state.clock && !state.ended && !paused && !reviewing, (ago) => onPause(true, ago))
  usePresence(state.started && !state.ended && !paused, !!state.notice, onHere)

  useEffect(() => {
    if (following && !paged && picked === null) end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [entries.length, state.asking?.id, following, paged, picked])
  const at = turned[shown] ?? 0
  // A look-up belongs to the page it was made on: going to another page or question closes its card.
  const place = [shown, at, look?.section, look?.page, state.current?.n].join('|')
  const [lookedUp, setLookedUp] = useState<{ n: number; place: string } | null>(null)
  if (state.lookup && lookedUp?.n !== state.lookup.n) setLookedUp({ n: state.lookup.n, place })
  const lookupHere = state.lookup && lookedUp?.n === state.lookup.n && lookedUp.place === place
  // An item page (a new one from the lesson, or Previous and Next) starts at its top too.
  const itemCount = ITEMS.includes(shown) ? itemPages(entries).length : 0
  const itemShown = itemAt[shown] ?? -1
  useEffect(() => {
    if (itemCount) top.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [shown, itemCount, itemShown])
  useEffect(() => {
    if (paged) top.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })   // a new page starts at its top
  }, [paged, at, shown, look])

  if (!state.started) {
    return (
      <div className="empty-state">
        <p>No lesson is running.</p>
        <button className="primary" autoFocus data-key="Enter" onClick={onStart}>Start today's lesson <Key k="Enter" /></button>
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
      if (held) setReleased((r) => [...r, held])   // back to the lesson: nothing held, and no section released before it starts
      setPicked(null)
    } else setPicked(key)
  }

  const judged = (exercise: QuestionData, result: ResultData | null, key: string | number) => (
    <ExerciseCard key={key} exercise={exercise} result={result} onAddWord={(w) => { setAdding(w); lookUp(w) }} wordStatus={result?.measure ? wordStatus(result.measure) : null} />
  )
  const draw = (list: Entry[], card: (i: number) => boolean) =>
    list.map((entry, i) =>
      entry.kind === 'start' ? (
        // An exercise, drawn from its data once it's judged (while it's asked, its card is below).
        (() => {
          const next = list.findIndex((e, j) => j > i && e.kind === 'start')
          const result = list.slice(i + 1, next < 0 ? undefined : next).find((e) => e.kind === 'result')
          return result?.kind === 'result' ? judged(entry.exercise, result.data, i) : null
        })()
      ) : entry.kind === 'line' ? (
        entry.part || bag(entry) || entry.hidden || (entry.card && card(i)) ? null : <Line key={i} line={entry} />   // drawn from data
      ) : entry.kind === 'result' ? (
        null   // in its exercise's card
      ) : entry.kind === 'word' ? (
        <WordCard key={i} data={entry.data} />
      ) : entry.kind === 'grammar' ? (
        <GrammarNote key={i} data={entry.data} />
      ) : entry.kind === 'question' && entry.answer !== undefined && !entry.judged && !(pauseLabel(entry.text) && entry.answer === '') ? (
        <Answered key={i} entry={entry} />
      ) : null,
    )

  const exercise = asking && state.current && !pauseLabel(asking.text) && !isAnki(asking) ? state.current : null
  const card = asking && (isAnki(asking) ? (
    <AnkiStep key={asking.id} question={asking} time={state.clock} skew={state.skew} onAnswer={(t) => onAnswer(asking.id, t)} />
  ) : exercise ? (
    <section key={asking.id} className="question" aria-label="Question">
      <ExerciseCard exercise={exercise} question={asking} draft={`${state.section}:${state.from}`} late={state.late}
        dictation={state.dictation} onAnswer={(t) => onAnswer(asking.id, t)} onDictation={onDictation} onSlip={onSlip} />
    </section>
  ) : (
    <QuestionCard key={asking.id} question={asking} exercise={state.current} draft={`${state.section}:${state.from}`} late={state.late}
      onAnswer={(t) => onAnswer(asking.id, t)} />
  ))
  const working = !state.ended && !asking && following && !state.loading && (
    <p className="working" role="status">
      <span className="spinner" aria-hidden="true" /> {state.checking ? 'Checking your answer…' : 'Working…'}
      <Elapsed />
    </p>
  )

  /** Where a question stands: n/total of its section's questions, or in a section of texts (Reading) both counts,
   *  since each text is its own page with its own questions: "Reading 1/2, Question 2/2". */
  const count = (p: Page) => {
    const item = ITEMS.includes(shown) ? itemPages(entries).find((q) => q.entries.some((e) => e.kind === 'start' && e.exercise === p.exercise)) : null
    return item ? `${item.n}/${item.total}, Question ${p.exercise.n}/${p.exercise.total}` : `${p.exercise.n}/${p.exercise.total}`
  }
  /** One question on its own page: its lines, its card while it's asked, its verdict and Next once judged. */
  const page = (p: Page, n: number, again: boolean) => {
    const asked = !p.result && following
    return (
      <section key={`${shown}-${n}-${again}`} className="page-card turn" aria-label={`Question ${p.exercise.n} of ${p.exercise.total}`}>
        <header className="page-head">
          <span className="page-count">{SECTIONS.find((s) => s.key === shown)?.title} {count(p)}</span>
          <span className="page-kind">{p.exercise.title}</span>
          <span className="page-verdict">{p.result && <VerdictIcon verdict={p.result.data.verdict} />}</span>
        </header>
        {/* The title line the lesson prints is the header above. */}
        {asked ? (card && exercise ? card : <>{draw(p.entries.filter((e) => !(e.kind === 'line' && TITLE.test(text(e)))), () => true)}{card || working}</>)
          : judged(p.exercise, p.result?.data ?? null, 'judged')}
        {p.result && (
          <div className="actions">
            {again
              ? <button className="primary" autoFocus data-key="Enter" onClick={backHere}>Back to {hereTitle} <Key k="Enter" /></button>
              : <button className="primary" autoFocus data-key="Enter" onClick={() => setTurned((t) => ({ ...t, [shown]: n + 1 }))}>
                  {p.exercise.n < p.exercise.total ? 'Next question' : 'Next'} <Key k="Enter" />
                </button>}
          </div>
        )}
      </section>
    )
  }

  /** One reading text, word or grammar point on its own page, with Previous and Next between them. The latest
   *  page has the lesson's own card (a question, or its Press Enter to go on). */
  const itemPage = (list: ItemPage[]) => {
    const last = list.length - 1
    // Where the lesson is: the first page you haven't gone on from (grammar sends all its points at once).
    const passed = (q: ItemPage) => q.entries.some((e) => e.kind === 'question' && e.answer !== undefined && !!pauseLabel(e.text))
    const open = list.findIndex((q) => !passed(q))
    const k = Math.min(itemAt[shown] ?? (open < 0 ? last : open), last)
    const p = list[k]
    const latest = k === last && following
    const from = entries.indexOf(p.entries[0])
    const go = (n: number) => setItemAt((a) => ({ ...a, [shown]: n }))
    const title = SECTIONS.find((s) => s.key === shown)?.title
    const what = shown === 'reading' ? `text ${p.n} of ${p.total}` : `${p.n} of ${p.total}`
    const nextLabel = (q: ItemPage) => (shown === 'reading' ? `Text ${q.n}` : shown === 'words' ? `Next word: ${q.title}` : `Next: ${q.title}`)
    // The lesson's own "Press Enter to go on" is the Next button of the latest page, in the same row as Previous.
    const pause = latest && asking && !isAnki(asking) ? pauseLabel(asking.text) : null
    // The last text's Go on opens the section's summary first, when it asked questions.
    const sums = k === last && p.n >= p.total && SUMMED.includes(shown) && pages(entries).length > 0
    return (
      <section key={`${shown}-${k}`} className="page-card item-page turn" aria-label={`${title}, ${what}`}>
        <header className="page-head">
          <span className="page-count">{title} · {what}</span>
          {shown === 'reading' && <span className="page-kind">{p.title}</span>}
          <span className="item-dots" aria-hidden="true">
            {Array.from({ length: p.total }, (_, i) => <span key={i} className={i === k ? 'dot-on' : i < list.length ? 'dot-seen' : ''} />)}
          </span>
        </header>
        <div className="transcript">{draw(p.entries, (i) => latest && from + i >= live)}</div>
        {latest && !pause && card}
        {latest && working}
        <div className="actions item-nav">
          {k > 0 && <button onClick={() => go(k - 1)} lang="zh">← Previous: {list[k - 1].title}</button>}
          <span className="spacer" />
          {k < last ? (
            <button className="primary" autoFocus data-key="Enter" onClick={() => go(k + 1)} lang="zh">
              {nextLabel(list[k + 1])} → <Key k="Enter" />
            </button>
          ) : pause && asking && (
            <>
              {asking.buttons.filter((b) => b.key !== 'Enter' && b.send !== ':q').map((b) => (
                <button key={b.key} onClick={() => onAnswer(asking.id, b.send)}>{b.label.replace(/^\p{L}/u, (c) => c.toUpperCase())}</button>
              ))}
              <button className="primary" autoFocus data-key="Enter" lang="zh"
              onClick={() => { setItemAt((a) => ({ ...a, [shown]: null })); if (sums) setEnding(shown); else onAnswer(asking.id, '') }}>
                {sums ? `${title} summary` : pause} → <Key k="Enter" />
              </button>
            </>
          )}
        </div>
      </section>
    )
  }

  const items = ITEMS.includes(shown) ? itemPages(entries) : []
  const after = state.ended ? null : state.section !== shown ? state.section : SECTIONS[SECTIONS.findIndex((s) => s.key === shown) + 1]?.key ?? null
  const summary = (list: Page[], onGoOn: () => void) => (
    <SectionEnd section={shown} pages={list} seconds={state.times[shown]} next={after}
      onOpen={(n) => setLook({ section: shown, page: n })} onGoOn={onGoOn}
      texts={ITEMS.includes(shown) ? itemPages(entries).map((q) => ({
        n: q.n, total: q.total, pages: list.filter((p) => q.entries.some((e) => e.kind === 'start' && e.exercise === p.exercise)) })) : undefined} />
  )
  let view
  if (items.length && ending === shown && following) {
    const list = pages(entries)
    if (look?.section === shown && list[look.page]) view = page(list[look.page], look.page, true)
    else view = summary(list, () => {
      if (asking && pauseLabel(asking.text)) onAnswer(asking.id, '')
      setEnding(null)
    })
  } else if (items.length) {
    view = itemPage(items)
  } else if (paged) {
    const list = pages(entries)
    const pause = asking && pauseLabel(asking.text)
    const finished = !!state.ended || state.section !== shown || !!pause
    if (look?.section === shown && list[look.page]) view = page(list[look.page], look.page, true)
    else if (at < list.length) view = page(list[at], at, false)
    else if (finished)
      view = summary(list, () => {
        if (pause && asking) onAnswer(asking.id, '')
        setReleased((r) => [...r, shown])
        setPicked(null)
      })
    else view = working
  } else {
    // Blank lines alone don't make a transcript worth a box.
    const drawn = draw(entries, (i) => i >= live)
    const any = drawn.some((d, i) => d !== null && !(entries[i].kind === 'line' && !text(entries[i]).trim()))
    view = (
      <>
        {shown === 'finish' && (
          <Results state={state} onOpen={(key, n) => {
            setReleased((r) => [...r, key])
            setPicked(key)
            if (n !== undefined && PAGED.includes(key)) {
              setTurned((t) => ({ ...t, [key]: Math.max(t[key] ?? 0, pages(state.entries[key] ?? []).length) }))
              setLook({ section: key, page: n })
            }
          }} />
        )}
        <article className="transcript" aria-live="polite" hidden={!any}>
          {drawn}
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
      {state.lookup && lookupHere && (
        <LookupCard key="lookup" lookup={state.lookup} kept={state.kept} onKeep={onKeep} onLookup={(text) => lookUp(text)} />
      )}
      <Stepper state={state} shown={shown} unwritten={unwritten} writing={(k) => job(k)?.state === 'writing'}
        locked={(k) => k !== state.section && (!state.entries[k]?.length || unwritten(k))} onOpen={open}
        onPause={() => onPause(false, 0)} onResume={onResume} connected={connected} />

      {state.notice && (
        <div className="banner notice" role="alert">
          <span>{state.notice}</span>
          <button onClick={onHere}>👋 I'm here</button>
          <button className="danger" onClick={onGone}>⏹ Stop the lesson</button>
        </div>
      )}
      {/* Always the same wrapper, so pausing doesn't rebuild the lesson (a half-typed answer stays). Behind the
          pause screen it is blurred, and no key or click reaches it. */}
      <div className={paused ? 'lesson-body paused-behind' : 'lesson-body'}>
        <div inert={!!paused} aria-hidden={paused ? true : undefined}>{view}</div>
        {paused && <PauseCard auto={paused.auto} at={paused.at} skew={state.skew} onResume={onResume} onStop={onStop} />}
      </div>

      {state.loading && following && (
        <div className="writing-wait" role="status">
          <span className="spinner big" aria-hidden="true" />
          <strong>Qwen is still writing {state.loading.title}</strong>
          <WritingProgress job={state.material?.jobs.find((j) => j.key === state.loading?.key)} version={state.material?.version ?? 0} />
        </div>
      )}

      {picked !== null && picked !== here && !state.ended && (
        <button className="back" onClick={backHere}>
          Back to {hereTitle}
        </button>
      )}

      {state.ended && (
        <div className="banner ended" role="status">
          <span>{state.ended.text}</span>
          <button className="primary" data-key="Enter" onClick={onStart}>{state.ended.slept ? 'Continue' : 'Start a lesson'} <Key k="Enter" /></button>
        </div>
      )}
    </div>
  )
}
