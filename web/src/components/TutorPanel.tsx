import { useState } from 'react'
import type { TutorMessage } from '../lesson'

interface Props {
  messages: TutorMessage[]
  running: boolean
  onAsk: (question: string) => void
  onClose: () => void
  /** What's on the screen, for the tutor ("About question 7 · hints only"). */
  about?: string | null
  /** A word it named was tapped: the same look-up as a selection. */
  onLookup?: (word: string) => void
  /** The word looked up last: its chip shows pressed. */
  looking?: string | null
}

/** The tutor (🦉): it knows the day's texts and what is on the screen. The same as ^T in the app. */
export function TutorPanel({ messages, running, onAsk, onClose, about, onLookup, looking }: Props) {
  const [question, setQuestion] = useState('')
  return (
    <aside className="tutor" aria-label="Tutor">
      <header>
        <h2>🦉 Tutor</h2>
        {about && <span className="tutor-about">{about}</span>}
        <button className="icon close" onClick={onClose} aria-label="Close the tutor">×</button>
      </header>
      <div className="tutor-messages" aria-live="polite">
        {messages.length === 0 && <p className="quiet">Ask about a word, a sentence or the grammar.</p>}
        {messages.map((m, i) => (
          <div key={i}>
            <p className="bubble you">{m.question}</p>
            {m.answer === null || m.answer === undefined ? (
              <p className="bubble owl typing" role="status" aria-label="The tutor is thinking">
                <i /><i /><i />
              </p>
            ) : (
              <div className="bubble owl">
                <p>{m.answer}</p>
                {m.words && onLookup && (
                  <div className="tutor-words" role="group" aria-label="Words to look up">
                    {m.words.map((w) => (
                      <button key={w.word} className="word-chip" aria-pressed={looking === w.word} onClick={() => onLookup(w.word)}
                        aria-label={`Look up ${w.word}`}>
                        <span lang="zh">{w.word}</span>
                        {w.pinyin && <small className="pinyin">{w.pinyin}</small>}
                      </button>
                    ))}
                  </div>
                )}
              </div>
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
          placeholder={running ? '甚至 vs 连…都' : 'Only during a lesson'} disabled={!running} lang="zh" />
        <button type="submit" className="primary" disabled={!running}>Ask</button>
      </form>
    </aside>
  )
}
