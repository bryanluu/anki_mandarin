import { useEffect, useRef, useState } from 'react'
import { diff, type Piece } from '../diff'
import type { Question } from '../lesson'
import type { QuestionData, ResultData, Slip } from '../protocol'
import { Tiles } from './Tiles'

/** What's typed in an exercise, kept through a prompt asked again (the pinyin shown or hidden). */
const drafts = new Map<string, string[]>()

const CJK = /[\u3400-\u9fff]/
const TYPED = ['fill', 'cloze', 'reply', 'translate', 'fix']

interface Props {
  exercise: QuestionData
  /** The prompt waiting for its answer, while it's asked. */
  question?: Question | null
  /** How the answer was judged, once it was. */
  result?: ResultData | null
  /** Names the exercise, for its drafts. */
  draft?: string
  /** The last dictation check, to see whether it's the one this card asked for. */
  dictation?: { text: string; slips: Slip[] } | null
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
export function ExerciseCard({ exercise, question, result, draft = '', dictation, late, onAnswer, onDictation, onSlip, onAddWord, wordStatus }: Props) {
  const asking = !!question && !result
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
  const [waiting, setWaiting] = useState<string | null>(null)   // the answer whose dictation check is out
  const [chosen, setChosen] = useState<string | null>(null)     // mcq: the letter tapped
  const inputs = useRef<(HTMLInputElement | HTMLTextAreaElement | null)[]>([])
  const focused = useRef(0)

  useEffect(() => {
    if (asking) inputs.current[0]?.focus()
  }, [asking])

  const pinyinShown = !!question?.buttons.find((b) => b.send === '?' && /hide/i.test(b.label))
  const canPinyin = asking && !!question?.buttons.find((b) => b.send === '?') && (kind === 'fill' || kind === 'cloze')
  const answerText = kind === 'rearrange' ? placed.join(' ') : kind === 'fill' || kind === 'cloze' ? values.map((v) => v.trim()).join(' ') : values[0].trim()
  const ready = kind === 'rearrange' ? placed.length === pieces.length
    : kind === 'fill' || kind === 'cloze' ? values.every((v) => v.trim())
    : kind === 'fix' ? values[0].trim() !== '' && values[0] !== start : !!values[0].trim()

  const send = (text: string) => {
    drafts.delete(draft)
    onAnswer?.(text)
  }
  // The dictation check's reply: slips to choose from, or none, and then the answer goes.
  const slips = waiting !== null && dictation?.text === waiting ? dictation.slips : null
  const noSlips = slips !== null && slips.length === 0
  const sendRef = useRef(send)
  useEffect(() => {
    sendRef.current = send
  })
  const replied = slips !== null
  useEffect(() => {
    if (noSlips && waiting !== null) sendRef.current(waiting)
  }, [noSlips, waiting])
  useEffect(() => {
    if (waiting === null || replied) return
    const timer = setTimeout(() => sendRef.current(waiting), 4000)   // no reply: don't hold the answer up
    return () => clearTimeout(timer)
  }, [waiting, replied])

  const check = () => {
    if (!ready) {
      setProblem(kind === 'fill' || kind === 'cloze' ? (blanks > 1 ? `Fill all ${blanks} blanks first.` : 'Fill the blank first.')
        : kind === 'rearrange' ? 'Use every piece.' : kind === 'fix' ? 'Edit the sentence, or choose It’s already right.' : 'Type your answer first.')
      return
    }
    if (['reply', 'translate', 'fix'].includes(kind) && !CJK.test(answerText)) return setProblem('Answer in Chinese.')
    if (exercise.word && !answerText.includes(exercise.word)) return setProblem(`Add ${exercise.word}.`)
    setProblem(null)
    if (TYPED.includes(kind) && onDictation) {
      setWaiting(answerText)
      onDictation(answerText)
    } else send(answerText)
  }
  const pick = (slip: Slip, char: string) => {
    if (waiting === null) return
    const chars = [...waiting]
    chars[slip.at] = char
    const fixed = chars.join('')
    if (char !== slip.typed) onSlip?.(slip.typed, char)
    const rest = slips!.filter((s) => s.at !== slip.at)
    if (rest.length) {                       // more to choose: the same check, with this one fixed
      setWaiting(fixed)
      onDictation?.(fixed)
    } else send(fixed)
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
      set(0, values[0] + word)
      inputs.current[0]?.focus()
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
          {part}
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
            <span className="blank-marked">
              {given[i]?.trim() !== right[i]?.trim() && answered && <span className="blank-right">{right[i]}</span>}
              <span className={`blank-given ${!answered ? 'skipped' : given[i]?.trim() === right[i]?.trim() ? 'good' : result.verdict === 'slip' ? 'slip' : 'bad'}`}>
                {answered ? given[i] || '—' : right[i]}
              </span>
            </span>
          ) : <span className="blank-empty">____</span>)}
        </span>
      ))}
    </p>
  )

  return (
    <div className={`exercise ${kind}`}>
      {kind === 'mcq' && (
        <>
          <p className="exercise-q" lang="zh">{exercise.q}</p>
          <div className="options" role="group" aria-label="Choices">
            {(exercise.options ?? []).map((option, i) => {
              const l = 'ABCD'[i]
              const state = result ? (l === letter ? 'right' : result.yours.toUpperCase() === l ? 'chosen-wrong' : '') : chosen === l ? 'chosen' : ''
              return (
                <button key={l} className={`option ${state}`} lang="zh" disabled={!asking}
                  onClick={() => { setChosen(l); send(l) }}>
                  <span className="letter">{l}</span>
                  <span className="option-text">{option}</span>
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
              <b>{l.speaker}：</b>
              {l.zh ?? (asking
                ? <input ref={(el) => { inputs.current[0] = el }} className="line-input" value={values[0]} aria-label="The missing line"
                    autoComplete="off" onChange={(e) => set(0, e.target.value)} onKeyDown={(e) => e.key === 'Enter' && check()} />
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
          ) : !result && <p className="fix-shown" lang="zh">{exercise.sentence}</p>}
        </>
      )}
      {kind === 'translate' && asking && (
        <textarea ref={(el) => { inputs.current[0] = el }} className="sentence-input" lang="zh" rows={2} value={values[0]} aria-label="Your sentence"
          autoComplete="off" onChange={(e) => set(0, e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); check() } }} />
      )}
      {kind === 'rearrange' && asking && (
        <Tiles pieces={pieces.map((p) => [['', p]])} placed={placed} onChange={(p) => { setProblem(null); setPlaced(p) }} />
      )}

      {asking && exercise.bag.length > 0 && (
        <div className="bag" role="group" aria-label="Word bag: tap a word to add it">
          {exercise.bag.map((word) => <button key={word} className="chip" lang="zh" onClick={() => add(word)}>{word}</button>)}
        </div>
      )}
      {(problem || question?.data?.retry) && asking && waiting === null && (
        <p className="retry" role="alert">{problem ?? (question?.data?.word ? `Add ${question.data.word}.` : `${question?.data?.retry}.`)}</p>
      )}
      {slips && slips.length > 0 && (
        <div className="slip" role="group" aria-label="Which did you mean?">
          <p>Dictation may have misheard <b lang="zh">{slips[0].typed}</b> {slips[0].choices.find(([c]) => c === slips[0].typed)?.[1]}. Which did you mean?</p>
          <div className="slip-choices">
            {slips[0].choices.map(([c, py]) => (
              <button key={c} className="slip-choice" onClick={() => pick(slips[0], c)}><span lang="zh">{c}</span> <small>{py}</small></button>
            ))}
          </div>
        </div>
      )}
      {asking && waiting !== null && !slips?.length && <p className="working" role="status"><span className="spinner" aria-hidden="true" /> Checking…</p>}
      {asking && waiting === null && (
        <div className="actions">
          {kind !== 'mcq' && <button className="primary" onClick={check}>Check</button>}
          {kind === 'fix' && <button onClick={() => send('ok')}>It’s already right</button>}
          {kind === 'rearrange' && placed.length > 0 && <button onClick={() => setPlaced([])}>Start again</button>}
          <button onClick={() => send('')}>Skip</button>
          <span className="spacer" />
          {canPinyin && <button aria-pressed={pinyinShown} onClick={() => keep('?')}>{pinyinShown ? 'Hide pinyin' : 'Show pinyin'}</button>}
          {question?.buttons.some((b) => b.send === '!') && <button onClick={() => send('!')}>Bad item</button>}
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
