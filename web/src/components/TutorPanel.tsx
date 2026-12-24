import { useState } from 'react'
import type { TutorMessage } from '../lesson'

interface Props {
  messages: TutorMessage[]
  running: boolean
  onAsk: (question: string) => void
  onClose: () => void
}

/** The tutor (🦉): it knows the day's texts and what is on the screen. The same as ^T in the app. */
export function TutorPanel({ messages, running, onAsk, onClose }: Props) {
  const [question, setQuestion] = useState('')
  return (
    <aside className="tutor" aria-label="Tutor">
      <header>
        <h2>🦉 Tutor</h2>
        <button className="icon" onClick={onClose} aria-label="Close the tutor">✕</button>
      </header>
      <div className="tutor-messages" aria-live="polite">
        {messages.length === 0 && (
          <p className="quiet">Ask about a word, a sentence or the grammar. It knows today's texts and what's on the screen.</p>
        )}
        {messages.map((m, i) => (
          <div key={i}>
            <p className="bubble you">{m.question}</p>
            {m.answer === null || m.answer === undefined ? (
              <p className="bubble owl typing" role="status" aria-label="The tutor is thinking">
                <i /><i /><i />
              </p>
            ) : (
              <p className="bubble owl">{m.answer}</p>
            )}
          </div>
        ))}
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!question.trim()) return
          onAsk(question.trim())
          setQuestion('')
        }}
      >
        <input value={question} onChange={(e) => setQuestion(e.target.value)} aria-label="Your question"
          placeholder={running ? 'e.g. 甚至 vs 连…都' : 'The tutor is there during a lesson'} disabled={!running} lang="zh" />
        <button type="submit" className="primary" disabled={!running}>Ask</button>
      </form>
    </aside>
  )
}
