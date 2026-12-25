import { useEffect, useRef, useState } from 'react'
import type { Question } from '../lesson'

interface Props {
  question: Question
  bag: string[] | null
  late: boolean
  onAnswer: (text: string) => void
}

/** The question waiting for an answer: choices, word bag, an answer box and the prompt's keys. */
export function QuestionCard({ question, bag, late, onAnswer }: Props) {
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)

  // Each question gets its own card (the parent passes key={question.id}), so the box starts empty
  // without resetting anything. The effect puts the cursor in it once React has put it on the page.
  useEffect(() => {
    input.current?.focus()
  }, [])

  const submit = (answer: string) => onAnswer(answer)
  // Numbers to put in order ("3 1 2 4") are built up in the box; a letter (A-D) is the whole answer.
  const ordering = question.choices.length > 0 && question.choices.every((c) => /^\d+$/.test(c))
  const choose = (choice: string) => {
    if (!ordering) return submit(choice)
    setText((t) => (t.trim() ? `${t.trim()} ${choice}` : choice))
    input.current?.focus()
  }
  const enter = question.buttons.find((b) => b.key === 'Enter')
  const keys = question.buttons.filter((b) => b.key !== 'Enter')

  return (
    <section className="question" aria-label="Question">
      <h2 className="question-text">{question.text}</h2>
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
      {bag && (
        <div className="bag" role="group" aria-label="Word bag: tap a word to add it to your answer">
          <span aria-hidden="true">🎒</span>
          {bag.map((word) => (
            <button key={word} className="chip" onClick={() => { setText((t) => t + word); input.current?.focus() }}>
              {word}
            </button>
          ))}
        </div>
      )}
      <form
        className="answer"
        onSubmit={(e) => {
          e.preventDefault() // a form would otherwise reload the page
          submit(text)
        }}
      >
        <input
          ref={input}
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="Your answer"
          placeholder={enter ? `Enter: ${enter.label}` : 'Your answer'}
          lang="zh"
          autoComplete="off"
          enterKeyHint="send"
        />
        <button type="submit" className="primary">
          {text ? 'Submit' : enter?.label ?? 'Submit'}
        </button>
      </form>
      {keys.length > 0 && (
        <div className="keys" role="group" aria-label="Other answers">
          {keys.map((b) => (
            <button key={b.key} className={b.send === ':q' ? 'danger' : ''} onClick={() => submit(b.send)}>
              {b.label}
              <kbd>{b.send || '⏎'}</kbd>
            </button>
          ))}
        </div>
      )}
      {question.hints.length > 0 && (
        <p className="hints">
          {question.hints.map(([key, what]) => (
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
