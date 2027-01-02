import { Key } from './Key'
import { useEffect, useRef, useState } from 'react'
import { diff, type Piece } from '../diff'
import type { Question } from '../lesson'
import type { QuestionData, ResultData, Slip } from '../protocol'
import { Spans } from './Line'
import { named } from '../names'
import { Tiles } from './Tiles'

/** What's typed in an exercise, kept through a prompt asked again (the pinyin shown or hidden). */
const drafts = new Map<string, string[]>()

const CJK = /[\u3400-\u9fff]/
const TYPED = ['fill', 'cloze', 'reply', 'translate', 'fix']
/** Typed in a correction: the sentence is already correct (exercises.NO_CHANGE). */
const NO_CHANGE = new Set(['ok', 'okay', 'correct', 'fine', 'none', 'no', 'nothing', '-', '0', '对', '没错', '没问题', '没有错'])
const squash = (s: string) => s.toLowerCase().replace(/[\s\p{P}]/gu, '')

interface Props {
  exercise: QuestionData
  /** The prompt waiting for its answer, while it's asked. */
  question?: Question | null
  /** How the answer was judged, once it was. */
  result?: ResultData | null
  /** Names the exercise, for its drafts. */
  draft?: string
  /** The last dictation check, to see whether it's the one this card asked for. */
  dictation?: { text: string; slips: Slip[]; n: number } | null
  late?: boolean
  onAnswer?: (text: string) => void
  onDictation?: (text: string) => void
  onSlip?: (typed: string, picked: string) => void
  /** A wrong measure word: make a card of the right one. Its state, as a sentence, once asked. */
  onAddWord?: (word: string) => void
  wordStatus?: string | null
}

function Marked({ pieces, mark }: { pieces: Piece[]; mark: 'extra' | 'missing' }) {
  return <>{pieces.map((p, i) => (p.same ? <span key={i}>{p.text}</span> : <mark key={i} className={mark}>{p.text}</mark>))}</>
}

/** The pieces' sentence from an answer like "3 1 2 4". */
const ordered = (answer: string, pieces: string[]) =>
  /^\d+(\s+\d+)*$/.test(answer.trim()) ? answer.trim().split(/\s+/).map((n) => pieces[+n - 1] ?? '').join('') : answer

/** An exercise from its data: answered in place while it's asked, marked in place once judged. */
export function ExerciseCard({ exercise, question, result, draft: place = '', dictation, late, onAnswer, onDictation, onSlip, onAddWord, wordStatus }: Props) {
  const asking = !!question && !result
  // Drafts by place and content: another question can't start with this one's text.
  const draft = place && [place, exercise.kind, exercise.en, exercise.q, exercise.sentence, (exercise.parts ?? []).join('_')].join('|')
  const kind = exercise.kind
  const parts = exercise.parts ?? []
  const blanks = Math.max(0, parts.length - 1)
  const pieces = exercise.pieces ?? []
  const start = kind === 'fix' ? exercise.sentence ?? '' : ''
  const [values, setValues] = useState<string[]>(() => {
    const kept = drafts.get(draft)
    if (kept) return kept
    return kind === 'fill' || kind === 'cloze' ? new Array<string>(blanks).fill('') : [start]
  })
  const [placed, setPlaced] = useState<number[]>(() => (kind === 'rearrange' ? (drafts.get(draft) ?? []).map(Number).filter(Boolean) : []))
  const [problem, setProblem] = useState<string | null>(null)
  // The answer whose dictation check is out: its text as checked, the check it waits for (one after `after`), and
  // the slips picked so far (place -> character).
  const [waiting, setWaiting] = useState<{ text: string; after: number; fixes: Record<number, string> } | null>(null)
  const sent = useRef(false)   // an answer goes once
  const [chosen, setChosen] = useState<string | null>(null)     // mcq: the letter tapped
  const inputs = useRef<(HTMLInputElement | HTMLTextAreaElement | null)[]>([])
  const focused = useRef(0)
  const caret = useRef<[number, number] | null>(null)   // the sentence box's last selection: tapping a bag word takes focus away

  useEffect(() => {
    if (asking) inputs.current[0]?.focus()
  }, [asking])
  // What's typed is kept as it's typed: a page that reconnects (the iPad waking) draws the card again from scratch.
  useEffect(() => {
    if (asking && draft && !sent.current) drafts.set(draft, kind === 'rearrange' ? placed.map(String) : values)
  }, [asking, draft, kind, placed, values])

  const pinyinShown = !!question?.buttons.find((b) => b.send === '?' && /hide/i.test(b.label))
  const canPinyin = asking && !!question?.buttons.find((b) => b.send === '?') && (kind === 'fill' || kind === 'cloze')
  const answerText = kind === 'rearrange' ? placed.join(' ') : kind === 'fill' || kind === 'cloze' ? values.map((v) => v.trim()).join(' ') : values[0].trim()
  const ready = kind === 'rearrange' ? placed.length === pieces.length
    : kind === 'fill' || kind === 'cloze' ? values.every((v) => v.trim())
    : !!values[0].trim()

  const send = (text: string) => {
    if (sent.current) return
    sent.current = true
    drafts.delete(draft)
    onAnswer?.(text)
  }
  /** After the dictation check: the required word, then the answer goes. */
  const finish = (text: string) => {
    setWaiting(null)
    if (exercise.word && !text.includes(exercise.word)) {
      if (kind !== 'fill' && kind !== 'cloze' && kind !== 'rearrange') setValues([text])   // keep the fixes
      return setProblem(`Add ${exercise.word}.`)
    }
    send(text)
  }
  const finishRef = useRef(finish)
  useEffect(() => {
    finishRef.current = finish
  })
  // The check's reply; its slips are asked about one at a time, and with none left the answer goes.
  const reply = waiting && dictation && dictation.n > waiting.after && dictation.text === waiting.text ? dictation.slips : null
  const fixed = waiting ? [...waiting.text].map((c, i) => waiting.fixes[i] ?? c).join('') : ''
  const slips = reply && waiting ? reply.filter((s) => !(s.at in waiting.fixes)) : null
  const done = slips !== null && slips.length === 0
  useEffect(() => {
    if (done) finishRef.current(fixed)
  }, [done, fixed])
  const pending = waiting && !reply ? waiting.text : null
  useEffect(() => {
    if (pending === null) return
    const timer = setTimeout(() => finishRef.current(pending), 4000)   // no reply: don't hold the answer up
    return () => clearTimeout(timer)
  }, [pending])

  const check = () => {
    if (!ready) {
      setProblem(kind === 'fill' || kind === 'cloze' ? (blanks > 1 ? `Fill all ${blanks} blanks first.` : 'Fill the blank first.')
        : kind === 'rearrange' ? 'Use every piece.' : 'Type your answer first.')
      return
    }
    if (kind === 'fix' && (NO_CHANGE.has(squash(answerText)) || squash(answerText) === squash(start))) return send('ok')   // already correct
    if (['reply', 'translate', 'fix'].includes(kind) && !CJK.test(answerText)) return setProblem('Answer in Chinese.')
    setProblem(null)
    if (TYPED.includes(kind) && onDictation) {
      setWaiting({ text: answerText, after: dictation?.n ?? 0, fixes: {} })
      onDictation(answerText)
    } else finish(answerText)
  }
  const pick = (slip: Slip, char: string) => {
    if (!waiting) return
    if (char !== slip.typed) onSlip?.(slip.typed, char)
    setWaiting({ ...waiting, fixes: { ...waiting.fixes, [slip.at]: char } })   // the last one sends the answer
  }
  const keep = (text: string) => {           // asked again (pinyin): keep what's typed
    drafts.set(draft, kind === 'rearrange' ? placed.map(String) : values)
    onAnswer?.(text)
  }
  const set = (i: number, v: string) => {
    setProblem(null)
    setValues((all) => all.map((x, j) => (j === i ? v : x)))
  }
  const add = (word: string) => {
    if (kind === 'fill' || kind === 'cloze') {
      // into the blank in use if it's empty, else the first empty one; words stay in the bag
      const i = !values[focused.current] ? focused.current : Math.max(0, values.findIndex((v) => !v))
      set(i, word)
      const after = values.findIndex((v, j) => j > i && !v)
      focused.current = after < 0 ? i : after
      inputs.current[focused.current]?.focus()
    } else {
      // in at the cursor, or over the selected text; a box never touched has no cursor yet, so then at the end
      const text = values[0], length = text.length
      const [from, to] = (caret.current ?? [length, length]).map((n) => Math.min(n, length))
      set(0, text.slice(0, from) + word + text.slice(to))
      const after = from + word.length   // the cursor goes just after the word, wherever that is
      caret.current = [after, after]
      const box = inputs.current[0]
      box?.focus()
      requestAnimationFrame(() => box?.setSelectionRange(after, after))   // once the new text is in
    }
  }

  // ---- marked: what was answered, against the solution
  const yours = result ? (kind === 'rearrange' ? ordered(result.yours, pieces) : result.yours) : ''
  const solution = result ? result.better || result.answer : ''
  const given = kind === 'cloze' ? (result?.yours ?? '').split(/[\s,，]+/) : [result?.yours ?? '']
  const right = kind === 'cloze' ? (result?.answer ?? '').split(/\s+/) : [result?.answer ?? '']
  const sentenceKind = ['translate', 'reply', 'fix', 'rearrange'].includes(kind)
  const answered = !!result && result.verdict !== 'skipped' && result.verdict !== 'flagged'
  const wrongish = !!result && (result.verdict === 'bad' || result.verdict === 'slip')
  const [mine, theirs] = wrongish && sentenceKind && CJK.test(yours) ? diff(yours, solution)
    : [[{ text: yours, same: true }], [{ text: solution, same: true }]]
  const why = result ? result.reason || result.why : ''
  const letter = kind === 'mcq' && result ? result.answer.trim()[0] : ''

  const sentence = (kind === 'fill' || kind === 'cloze') && (
    <p className="in-place" lang="zh">
      {parts.map((part, i) => (
        <span key={i}>
          <Spans spans={named(part, exercise.names)} />
          {i < blanks && (asking ? (
            <ruby className="blank-ruby">
              <input ref={(el) => { inputs.current[i] = el }} className="blank-input" value={values[i] ?? ''} autoComplete="off"
                aria-label={blanks > 1 ? `Blank ${i + 1}` : 'The missing word'} size={Math.max(2, [...(values[i] ?? '')].length + 1)}
                enterKeyHint={i + 1 < blanks ? 'next' : 'send'} onFocus={() => { focused.current = i }}
                onChange={(e) => set(i, e.target.value)}
                onKeyDown={(e) => {
                  if (e.key !== 'Enter') return
                  e.preventDefault()
                  if (i + 1 < blanks && !values[i + 1]) inputs.current[i + 1]?.focus()
                  else check()
                }} />
              <rt>{pinyinShown ? exercise.pinyin?.[i] ?? '' : ''}</rt>
            </ruby>
          ) : result ? (
            // a ruby, like the input: the answer stays on the sentence's line, the right word above it
            <ruby className="blank-marked">
              <span className={`blank-given ${!answered ? 'skipped' : given[i]?.trim() === right[i]?.trim() ? 'good' : result.verdict === 'slip' ? 'slip' : 'bad'}`}>
                {answered ? given[i] || '—' : right[i]}
              </span>
              <rt className="blank-right">{given[i]?.trim() !== right[i]?.trim() && answered ? right[i] : ''}</rt>
            </ruby>
          ) : <span className="blank-empty">____</span>)}
        </span>
      ))}
    </p>
  )

  return (
    <div className={`exercise ${kind}`}>
      {kind === 'mcq' && (
        <>
          <p className="exercise-q" lang="zh"><Spans spans={named(exercise.q ?? '', exercise.names)} /></p>
          <div className="options" role="group" aria-label="Choices">
            {(exercise.options ?? []).map((option, i) => {
              const l = 'ABCD'[i]
              const state = result ? (l === letter ? 'right' : result.yours.toUpperCase() === l ? 'chosen-wrong' : '') : chosen === l ? 'chosen' : ''
              return (
                <button key={l} className={`option ${state}`} lang="zh" disabled={!asking} data-key={l} aria-keyshortcuts={l}
                  onClick={() => { setChosen(l); send(l) }}>
                  <span className="letter">{l}</span>
                  <span className="option-text"><Spans spans={named(option, exercise.names)} /></span>
                </button>
              )
            })}
          </div>
        </>
      )}
      {(kind === 'fill' || kind === 'translate' || kind === 'rearrange' || kind === 'reply') && exercise.en && kind !== 'reply' && (
        <p className={kind === 'translate' ? 'exercise-en big' : 'exercise-en'}>{exercise.en}</p>
      )}
      {sentence}
      {kind === 'reply' && (
        <div className="dialogue" lang="zh">
          {(exercise.lines ?? []).map((l, i) => (
            <p key={i} className="dialogue-line">
              <b className={exercise.names?.[l.speaker] ? `s-${exercise.names[l.speaker]}` : undefined}>{l.speaker}：</b>
              {l.zh !== null ? <Spans spans={named(l.zh, exercise.names)} /> : (asking
                ? <input ref={(el) => { inputs.current[0] = el }} className="line-input" value={values[0]} aria-label="The missing line"
                    autoComplete="off" onChange={(e) => set(0, e.target.value)}
                    onSelect={(e) => { const { selectionStart: a, selectionEnd: b } = e.currentTarget; caret.current = [a ?? 0, b ?? a ?? 0] }} onKeyDown={(e) => e.key === 'Enter' && check()} />
                : <span className="missing-line">{exercise.en}</span>)}
            </p>
          ))}
          {asking && <p className="exercise-en">{exercise.en}</p>}
        </div>
      )}
      {kind === 'fix' && (
        <>
          {exercise.en && <p className="exercise-en"><span className="meant">Meant:</span> {exercise.en}</p>}
          {asking ? (
            <div className="fix-line">
              <input ref={(el) => { inputs.current[0] = el }} className="fix-input" lang="zh" value={values[0]} autoComplete="off"
                aria-label="The sentence: edit it to fix it" onChange={(e) => set(0, e.target.value)} onKeyDown={(e) => e.key === 'Enter' && check()} />
              {/* Back to the sentence as given: there once you change something, its space kept all along. */}
              <button className="icon reset" aria-label="Back to the original sentence" title="Back to the original"
                style={{ visibility: values[0] !== start ? 'visible' : 'hidden' }} onClick={() => set(0, start)}>
                <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12a8 8 0 1 0 2.4-5.7M4 4v4.5h4.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
              </button>
            </div>
          ) : !result && <p className="fix-shown" lang="zh"><Spans spans={named(exercise.sentence ?? '', exercise.names)} /></p>}
        </>
      )}
      {kind === 'translate' && asking && (
        <textarea ref={(el) => { inputs.current[0] = el }} className="sentence-input" lang="zh" rows={2} value={values[0]} aria-label="Your sentence"
          autoComplete="off" onChange={(e) => set(0, e.target.value)}
          onSelect={(e) => { const { selectionStart: a, selectionEnd: b } = e.currentTarget; caret.current = [a ?? 0, b ?? a ?? 0] }}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); check() } }} />
      )}
      {kind === 'rearrange' && asking && (
        <Tiles pieces={pieces.map((p) => named(p, exercise.names))} placed={placed} onChange={(p) => { setProblem(null); setPlaced(p) }} />
      )}

      {asking && exercise.bag.length > 0 && (
        <>
          <p className="bag-label">Suggested words:</p>
          <div className="bag" role="group" aria-label="Word bag: tap a word to add it">
            {exercise.bag.map((word) => <button key={word} className="chip" lang="zh" onClick={() => add(word)}>{word}</button>)}
          </div>
        </>
      )}
      {(problem || question?.data?.retry) && asking && !waiting && (
        <p className="retry" role="alert">{problem ?? (question?.data?.word ? `Add ${question.data.word}.` : `${question?.data?.retry}.`)}</p>
      )}
      {slips && slips.length > 0 && (
        <div className="slip-check" role="group" aria-label="Which did you mean?">
          <p>Dictation may have misheard <b lang="zh">{slips[0].typed}</b> {slips[0].choices.find(([c]) => c === slips[0].typed)?.[1]}. Which did you mean?</p>
          <div className="slip-choices">
            {slips[0].choices.map(([c, py]) => (
              <button key={c} className="slip-choice" onClick={() => pick(slips[0], c)}><span lang="zh">{c}</span> <small>{py}</small></button>
            ))}
          </div>
        </div>
      )}
      {slips && slips.length > 0 && (
        <div className="actions">
          <button onClick={() => finish(fixed)}>Keep it as typed</button>
        </div>
      )}
      {asking && waiting && !slips && <p className="working" role="status"><span className="spinner" aria-hidden="true" /> Checking…</p>}
      {asking && !waiting && (
        <div className="actions">
          {kind !== 'mcq' && <button className="primary" onClick={check} data-key="Enter">Check <Key k="Enter" /></button>}
          {kind === 'fix' && <button onClick={() => send('ok')} data-key="O" aria-keyshortcuts="O">It’s already correct <Key k="O" /></button>}
          {kind === 'rearrange' && placed.length > 0 && <button onClick={() => setPlaced([])}>Start again</button>}
          <button onClick={() => send('')} data-key="S" aria-keyshortcuts="S">Skip <Key k="S" /></button>
          <span className="spacer" />
          {canPinyin && <button aria-pressed={pinyinShown} onClick={() => keep('?')} data-key="P" aria-keyshortcuts="P">{pinyinShown ? 'Hide pinyin' : 'Show pinyin'} <Key k="P" /></button>}
          {question?.buttons.some((b) => b.send === '!') && <button onClick={() => send('!')} data-key="!" aria-keyshortcuts="!">Bad item <Key k="!" /></button>}
        </div>
      )}
      {late && <p className="late" role="status">Another device answered that question first.</p>}

      {result && (
        <div className={`marked ${result.verdict}`}>
          {result.verdict === 'flagged' && <p className="note">Flagged as a bad item: not counted.</p>}
          {kind !== 'mcq' && kind !== 'fill' && kind !== 'cloze' && answered && (
            <div className="mark-row answer-row"><span className="mark-label">Answer</span>
              <span className="mark-text" lang="zh"><Marked pieces={mine} mark="extra" /></span></div>
          )}
          {kind !== 'mcq' && kind !== 'fill' && kind !== 'cloze' && (result.verdict !== 'good' || result.better) && !(result.clean && result.verdict === 'good') && (
            <div className="mark-row solution-row"><span className="mark-label">Solution</span>
              <span className="mark-text" lang="zh"><Marked pieces={theirs} mark="missing" /></span></div>
          )}
          {result.clean && <p className="note">{result.verdict === 'good' ? 'Right: it was already correct.' : 'It was already correct.'}</p>}
          {why && <p className="why">{why}</p>}
          {!!result.reasons?.length && (
            <ul className="blank-reasons">
              {result.reasons.map((r) => (
                <li key={r.blank}>
                  <span className="blank-swap" lang="zh"><s className="bad">{r.yours}</s> → <b className="good">{r.answer}</b></span>
                  <span>{r.reason}</span>
                </li>
              ))}
            </ul>
          )}
          {result.how === 'judge_failed' && <p className="note">Qwen couldn’t mark this one, so it counts as wrong.</p>}
          {result.measure && onAddWord && (
            <div className="measure">
              {wordStatus
                ? <span className="measure-status">{wordStatus}</span>
                : <button onClick={() => onAddWord(result.measure!)}>Add <span lang="zh">{result.measure}</span> as a word</button>}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
