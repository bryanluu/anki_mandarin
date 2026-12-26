import { useEffect, useRef, useState } from 'react'
import { pauseLabel, type Question } from '../lesson'

interface Props {
  question: Question
  /** The words to choose from, when the question has a word bag. */
  bag: string[]
  late: boolean
  onAnswer: (text: string) => void
}

// Hints that the card shows in its own way: the choices are buttons, a word is looked up by typing it.
const SHOWN_ELSEWHERE = ['A-D', 'word', '?word']

const capital = (s: string) => s.replace(/^[^\p{L}]*/u, '').replace(/^\p{L}/u, (c) => c.toUpperCase())

/** The question waiting for an answer: choices, word bag, an answer box with a clear button, and actions. */
export function QuestionCard({ question, bag, late, onAnswer }: Props) {
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const next = useRef<HTMLButtonElement>(null)
  const pause = pauseLabel(question.text)

  // Each question gets its own card (the parent passes key={question.id}), so the box starts empty
  // without resetting anything. The effect puts the cursor in it (or on Next) once it's on the page.
  useEffect(() => {
    ;(input.current ?? next.current)?.focus()
  }, [])

  const submit = (answer: string) => onAnswer(answer)
  // Numbers to put in order ("3 1 2 4") are built up in the box; a letter (A-D) is the whole answer.
  const ordering = question.choices.length > 0 && question.choices.every((c) => /^\d+$/.test(c))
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
    setText((t) => t + word)
    input.current?.focus()
  }
  const clear = () => {
    setText('')
    input.current?.focus()
  }

  if (pause) {
    return (
      <section className="question pause" aria-label="Question">
        <div className="actions">
          <button ref={next} className="primary next" onClick={() => submit('')}>{pause} →</button>
          <span className="spacer" />
          {stop && <button className="danger" onClick={() => submit(stop.send)}>Stop</button>}
        </div>
        {late && <p className="late" role="status">Another device answered that question first.</p>}
      </section>
    )
  }

  return (
    <section className="question" aria-label="Question">
      {/* Asked again: the heading stays the question, the box below says what's missing. */}
      <h2 className="question-text">
        {question.data?.retry ? (question.data.word ? `Chinese sentence, using ${question.data.word}` : 'Your answer, in Chinese') : question.text}
      </h2>
      {question.data?.retry && (
        <p className="retry" role="alert">
          {question.data.retry}. Nothing is counted until you do.
        </p>
      )}
      {question.choices.length > 0 && (
        <div className="choices" role="group" aria-label="Choices">
          {question.choices.map((choice) => (
            <button key={choice} className="choice" onClick={() => choose(choice)}
              disabled={ordering && text.split(/\s+/).includes(choice)}>
              {choice}
            </button>
          ))}
        </div>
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
      <form
        className="answer"
        onSubmit={(e) => {
          e.preventDefault() // a form would otherwise reload the page
          submit(text)       // Enter in an empty box skips, as in the terminal
        }}
      >
        <div className="field">
          <input
            ref={input}
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-label="Your answer"
            placeholder="Your answer"
            lang="zh"
            autoComplete="off"
            enterKeyHint="send"
          />
          {text && (
            <button type="button" className="clear" aria-label="Clear your answer" onClick={clear}>
              <span aria-hidden="true">✕</span>
            </button>
          )}
        </div>
      </form>
      <div className="actions">
        <button className="primary" disabled={!text.trim()} onClick={() => submit(text)}>Check</button>
        {skip && <button onClick={() => submit('')}>Skip</button>}
        <span className="spacer" />
        {others.map((b) => (
          <button key={b.key} title={`Or type ${b.send}`} onClick={() => submit(b.send)}>{capital(b.label)}</button>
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
