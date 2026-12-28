import { useEffect, useRef, useState } from 'react'
import { afterKey, pauseLabel, type Question } from '../lesson'
import type { QuestionData, Span } from '../protocol'
import { Spans } from './Line'
import { Tiles } from './Tiles'

interface Props {
  question: Question
  /** The exercise being asked, as values, if this question is one. */
  exercise: QuestionData | null
  /** Names the exercise: what's typed in its blanks or the order of its tiles is kept under it, through a
   *  prompt asked again (the pinyin shown). */
  draft: string
  late: boolean
  onAnswer: (text: string) => void
}

// Hints that the card shows in its own way: the choices are buttons, a word is looked up by typing it.
const SHOWN_ELSEWHERE = ['A-D', 'word', '?word']

const capital = (s: string) => s.replace(/^[^\p{L}]*/u, '').replace(/^\p{L}/u, (c) => c.toUpperCase())

/** What's typed in blanks, or the order of tiles, by exercise, so a card asked again starts where it was. */
const drafts = new Map<string, string[]>()

/** The last line shown for each choice or piece ("   B. 王静想去北京"), by its key, without the key. */
function keyed(shown: Span[][] | undefined, pattern: RegExp): Map<string, Span[]> {
  const found = new Map<string, Span[]>()
  for (const spans of shown ?? []) {
    const m = pattern.exec(spans.map(([, t]) => t).join(''))
    if (m) found.set(m[1], afterKey(spans))
  }
  return found
}

/** The question waiting for an answer: choices, word bag, an answer box with a clear button, and actions.
 *  Multiple choice is answered with its options, a rearrangement with tiles, a cloze in its own blanks. */
export function QuestionCard({ question, exercise, draft, late, onAnswer }: Props) {
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const next = useRef<HTMLButtonElement>(null)
  const firstOption = useRef<HTMLButtonElement>(null)
  const pause = pauseLabel(question.text)
  const kind = exercise?.kind
  const bag = exercise?.bag ?? []

  // Which card: the exercise says, and the prompt must agree (a look-up's yes/no is no exercise answer).
  const letters = question.choices.length > 0 && question.choices.every((c) => /^[A-D]$/.test(c))
  const ordering = question.choices.length > 0 && question.choices.every((c) => /^\d+$/.test(c))
  const options = kind === 'mcq' && letters ? keyed(question.shown, /^\s+([A-D])\.\s/) : null
  const found = kind === 'rearrange' && ordering ? keyed(question.shown, /^\s+(\d+)\.\s/) : null
  const pieces = found?.size ? [...found.keys()].sort((a, b) => +a - +b).map((k) => found.get(k)!) : null
  const sentence = (kind === 'cloze' || kind === 'fill')
    ? question.shown?.findLast((spans) => spans.some(([style]) => style === 'blank')) ?? null
    : null
  const blanks = sentence ? sentence.filter(([style]) => style === 'blank').length : 0
  // each span's blank number, as they come in the sentence (the number of blanks before it)
  const number = sentence?.map((_, i) => sentence.slice(0, i).filter(([style]) => style === 'blank').length) ?? []

  const [filled, setFilled] = useState<string[]>(() => {
    const kept = drafts.get(draft)
    return kept?.length === blanks ? kept : new Array<string>(blanks).fill('')
  })
  const [placed, setPlaced] = useState<number[]>(() => (pieces ? (drafts.get(draft) ?? []).map(Number).filter(Boolean) : []))
  const blankInputs = useRef<(HTMLInputElement | null)[]>([])
  const focused = useRef(0)

  // Each question gets its own card (the parent passes key={question.id}), so the boxes start empty
  // without resetting anything. The effect puts the focus on the first box (or option, or Next) once it's on the page.
  useEffect(() => {
    ;(blankInputs.current[0] ?? input.current ?? firstOption.current ?? next.current)?.focus()
  }, [])

  const submit = (answer: string) => {
    drafts.delete(draft)
    onAnswer(answer)
  }
  // Asked again (the pinyin shown or hidden): what was typed is kept for the next card.
  const keep = (answer: string) => {
    if (sentence) drafts.set(draft, filled)
    if (pieces) drafts.set(draft, placed.map(String))
    onAnswer(answer)
  }
  const choose = (choice: string) => {
    if (!ordering) return submit(choice)
    setText((t) => (t.trim() ? `${t.trim()} ${choice}` : choice))
    input.current?.focus()
  }
  const skip = question.buttons.find((b) => b.key === 'Enter')
  const stop = question.buttons.find((b) => b.send === ':q')
  const others = question.buttons.filter((b) => b.key !== 'Enter' && b.send !== ':q')
  const hints = question.hints.filter(([key]) => !SHOWN_ELSEWHERE.includes(key))

  const add = (word: string) => {
    if (sentence) {
      // into the blank in use if it's empty, else the first empty one; then on to the next empty blank
      const i = !filled[focused.current] ? focused.current : Math.max(0, filled.findIndex((v) => !v))
      const after = filled.findIndex((v, j) => j > i && !v)
      setFilled((f) => f.map((v, j) => (j === i ? word : v)))
      focused.current = after < 0 ? i : after
      blankInputs.current[focused.current]?.focus()
      return
    }
    setText((t) => t + word)
    input.current?.focus()
  }
  const clear = () => {
    setText('')
    input.current?.focus()
  }

  const review = question.data?.review
  if (review) {
    // The Anki review: Done when it's finished; a pause stops its clock (the time isn't counted).
    return (
      <section className="question pause" aria-label="Anki review">
        <div className="actions">
          {!review.paused && <button ref={next} className="primary next" onClick={() => submit('')}>Done</button>}
          <button ref={review.paused ? next : undefined} aria-pressed={review.paused}
            onClick={() => submit(review.paused ? '' : 'p')}>{review.paused ? 'Continue' : 'Pause'}</button>
          <span className="spacer" />
          {stop && <button className="danger" onClick={() => submit(stop.send)}>Stop</button>}
        </div>
        {late && <p className="late" role="status">Another device answered that question first.</p>}
      </section>
    )
  }

  if (pause) {
    return (
      <section className="question pause" aria-label="Question">
        <div className="actions">
          <button ref={next} className="primary next" onClick={() => submit('')}>{pause} →</button>
          <span className="spacer" />
          {others.map((b) => (
            <button key={b.key} title={`Or type ${b.send}`} onClick={() => submit(b.send)}>{capital(b.label)}</button>
          ))}
          {stop && <button className="danger" onClick={() => submit(stop.send)}>Stop</button>}
        </div>
        {late && <p className="late" role="status">Another device answered that question first.</p>}
      </section>
    )
  }

  const heading = question.data?.retry
    ? question.data.word ? `Chinese sentence, using ${question.data.word}` : 'Your answer, in Chinese'
    : options ? null
    : pieces ? 'Put the pieces in order'
    : sentence ? (blanks > 1 ? `Fill in the ${blanks} blanks` : 'Fill in the blank')
    : question.text
  const answer = sentence ? filled.map((v) => v.trim()).join(' ') : pieces ? placed.join(' ') : text
  const ready = sentence ? filled.every((v) => v.trim()) : pieces ? placed.length === pieces.length : !!text.trim()

  return (
    <section className="question" aria-label="Question">
      {heading && <h2 className="question-text">{heading}</h2>}
      {question.data?.retry && (
        <p className="retry" role="alert">
          {question.data.retry}. Nothing is counted until you do.
        </p>
      )}
      {options && (
        <div className="options" role="group" aria-label="Choices">
          {[...options].map(([letter, spans], i) => (
            <button key={letter} ref={i === 0 ? firstOption : undefined} className="option" lang="zh" onClick={() => submit(letter)}>
              <span className="letter">{letter}</span>
              <span className="option-text"><Spans spans={spans} /></span>
            </button>
          ))}
        </div>
      )}
      {!options && !pieces && question.choices.length > 0 && (
        <div className="choices" role="group" aria-label="Choices">
          {question.choices.map((choice) => (
            <button key={choice} className="choice" onClick={() => choose(choice)}
              disabled={ordering && text.split(/\s+/).includes(choice)}>
              {choice}
            </button>
          ))}
        </div>
      )}
      {pieces && <Tiles pieces={pieces} placed={placed} onChange={setPlaced} />}
      {sentence && (
        <form className="blanks" lang="zh" onSubmit={(e) => {
          e.preventDefault()
          if (filled.every((v) => !v.trim())) submit('') // Enter with nothing typed skips, as in the terminal
          else if (ready) submit(answer)
          else blankInputs.current[filled.findIndex((v) => !v.trim())]?.focus()   // Enter goes on to the next blank
        }}>
          {sentence.map(([style, t], i) => {
            if (style !== 'blank') return style ? <span key={i} className={`s-${style}`}>{t}</span> : t
            const n = number[i]
            return (
              <input key={i} ref={(el) => { blankInputs.current[n] = el }} className="blank-input" value={filled[n] ?? ''}
                aria-label={blanks > 1 ? `Blank ${n + 1}` : 'The missing word'} autoComplete="off" enterKeyHint={n + 1 < blanks ? 'next' : 'send'}
                size={Math.max(2, [...(filled[n] ?? '')].length + 1)}
                onFocus={() => { focused.current = n }}
                onChange={(e) => setFilled((f) => f.map((v, j) => (j === n ? e.target.value : v)))} />
            )
          })}
          <button type="submit" hidden tabIndex={-1} />
        </form>
      )}
      {bag.length > 0 && (
        <div className="bag" role="group" aria-label="Word bag: tap a word to add it to your answer">
          {bag.map((word) => (
            <button key={word} className="chip" lang="zh" onClick={() => add(word)}>
              {word}
            </button>
          ))}
        </div>
      )}
      {!pieces && !sentence && (
        <form
          className="answer"
          onSubmit={(e) => {
            e.preventDefault() // a form would otherwise reload the page
            submit(text)       // Enter in an empty box skips, as in the terminal
          }}
        >
          <div className="field">
            <input
              ref={options ? undefined : input}
              value={text}
              onChange={(e) => setText(e.target.value)}
              aria-label={options ? 'Look up a word' : 'Your answer'}
              placeholder={options ? 'Type a word to look it up' : 'Your answer'}
              lang="zh"
              autoComplete="off"
              enterKeyHint={options ? 'search' : 'send'}
            />
            {text && (
              <button type="button" className="clear" aria-label="Clear your answer" onClick={clear}>
                <span aria-hidden="true">✕</span>
              </button>
            )}
          </div>
        </form>
      )}
      <div className="actions">
        {!options && <button className="primary" disabled={!ready} onClick={() => submit(answer)}>Check</button>}
        {pieces && placed.length > 0 && <button onClick={() => setPlaced([])}>Start again</button>}
        {skip && <button onClick={() => submit('')}>Skip</button>}
        <span className="spacer" />
        {others.map((b) => (
          <button key={b.key} title={`Or type ${b.send}`} onClick={() => (b.send === '?' ? keep : submit)(b.send)}>
            {capital(b.label)}
          </button>
        ))}
        {stop && <button className="danger" onClick={() => submit(stop.send)}>Stop</button>}
      </div>
      {hints.length > 0 && (
        <p className="hints">
          {hints.map(([key, what]) => (
            <span key={key}>
              <kbd>{key}</kbd> {what}
            </span>
          ))}
        </p>
      )}
      {late && <p className="late" role="status">Another device answered that question first.</p>}
    </section>
  )
}
