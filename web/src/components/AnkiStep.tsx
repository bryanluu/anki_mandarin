import { Key } from './Key'
import type { LessonState, Question } from '../lesson'
import { clock, useTicking, type Count } from '../ticking'
import { Ring } from './Stepper'

interface Props {
  question: Question
  /** The lesson's clock, for the review's own time, and the server's clock minus this device's. */
  time: LessonState['clock']
  skew: number
  onAnswer: (text: string) => void
}

/** The review's time against its plan: counting down; over it, yellow and counting up. */
function ReviewClock({ minutes, count }: { minutes: number; count: Count }) {
  const spent = useTicking(count)
  const running = count.running
  const left = minutes * 60 - spent
  const over = left < 0
  return (
    <div className={`review-clock ${over ? 'over' : ''} ${running ? '' : 'paused'}`}>
      <Ring size={120} width={10} part={over ? 1 : spent / (minutes * 60 || 1)} className="review-ring"
        label={over ? `${clock(-left)} over the ${minutes} minutes` : `${clock(left)} left of ${minutes} minutes`} />
      <div className="review-time" aria-hidden="true">
        <b>{over ? `+${clock(-left)}` : clock(left)}</b>
        <span>{over ? 'over' : 'left'}</span>
      </div>
    </div>
  )
}

/** The Anki step: the plan and Start, a question to raise the limits, then the review with its clock. */
export function AnkiStep({ question, time, skew, onAnswer }: Props) {
  const data = question.data ?? {}
  if (data.limits) {
    const { new: fresh, reviews } = data.limits
    const changes = [
      fresh[0] !== fresh[1] && `new cards ${fresh[0]} → ${fresh[1]}`,
      reviews[0] !== reviews[1] && `reviews ${reviews[0]} → ${reviews[1]}`,
    ].filter(Boolean)
    return (
      <section className="anki-card limits" aria-label="Daily limits">
        <p className="limits-q">Raise today’s limits? <span className="quiet">{changes.join(', ')}</span></p>
        {data.limits.copy && <p className="quiet">Your deck gets its own options preset for this.</p>}
        <div className="actions">
          <button className="raise" onClick={() => onAnswer('y')}>Raise</button>
          <button onClick={() => onAnswer('n')}>Keep</button>
        </div>
      </section>
    )
  }
  if (data.anki) {
    const plan = data.anki
    return (
      <section className="anki-card plan" aria-label="Anki review plan">
        <p className="plan-head"><b>{plan.minutes} min</b> left of your {plan.session}</p>
        <dl className="plan-rows">
          <div><dt>Reviews</dt><dd>{plan.reviews}</dd></div>
          <div><dt>New cards</dt><dd>{plan.new}</dd></div>
          {plan.carried > 0 && <div><dt>For tomorrow</dt><dd>{plan.carried}</dd></div>}
        </dl>
        {plan.synced && <p className="synced">Synced: ready on your phone</p>}
        <div className="actions">
          <button className="primary big" autoFocus data-key="Enter" onClick={() => onAnswer('')}>Start <Key k="Enter" /></button>
        </div>
      </section>
    )
  }
  const review = data.review!
  const mine = time?.key === 'anki'
  return (
    <section className="anki-card review" aria-label="Anki review">
      {/* It goes on counting while the page is hidden or can't reach the server, as the computer does. */}
      <ReviewClock key={time?.version ?? 0} minutes={review.minutes}
        count={{ seconds: mine ? time.seconds : 0, running: mine && time.running && !review.paused, at: mine ? time.at : undefined, skew }} />
      {/* Its space is kept while paused, so the buttons don't move. */}
      <p className="review-counting" style={{ visibility: review.paused ? 'hidden' : 'visible' }}>Counting while you review in Anki</p>
      <div className="actions centre">
        <button aria-pressed={review.paused} onClick={() => onAnswer(review.paused ? '' : 'p')}>{review.paused ? 'Continue' : 'Pause'}</button>
        {!review.paused && <button className="primary" data-key="Enter" onClick={() => onAnswer('')}>Done <Key k="Enter" /></button>}
      </div>
    </section>
  )
}
