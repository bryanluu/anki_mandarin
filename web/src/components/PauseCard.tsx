import { useEffect, useRef, useState } from 'react'
import { clock, useTicking } from '../ticking'
import { Key } from './Key'

interface Props {
  /** Paused by itself, while the page was out of sight. */
  auto: boolean
  /** When the break began, Unix seconds. */
  at: number
  onResume: () => void
  onStop: () => void
}

/** The pause screen: over the lesson (no peeking during a break), with the break's clock, Resume, and Stop. */
export function PauseCard({ auto, at, onResume, onStop }: Props) {
  const [since] = useState(() => Math.max(0, Date.now() / 1000 - at))   // when it opened; it counts on from there
  const seconds = useTicking(since, true)
  const resume = useRef<HTMLButtonElement>(null)
  useEffect(() => resume.current?.focus(), [])   // out of the lesson behind it, so Enter resumes
  return (
    <div className="pause-cover">
      <section className="pause-card" role="dialog" aria-modal="true" aria-labelledby="pause-title">
        <h2 id="pause-title">Paused</h2>
        <div className="pause-clock" aria-label={`On a break for ${clock(seconds)}`}>{clock(seconds)}</div>
        {auto && (
          <p className="pause-why">
            <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
              <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="2" />
              <path d="M12 7v5l3 2" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
            <b>Why:</b> out of sight for over a minute.
          </p>
        )}
        <p>Clocks stopped. This counts as a break.</p>
        <button ref={resume} className="primary big" data-key="Enter" onClick={onResume}>Resume <Key k="Enter" /></button>
        <button className="stop-outline" onClick={onStop}>Stop the lesson</button>
        <p className="quiet">You'll pick up here next time.</p>
      </section>
    </div>
  )
}
