import type { LessonState } from '../lesson'
import { SECTIONS } from '../protocol'
import { clock, useTicking } from '../ticking'

/** A ring that fills as `part` (0-1) goes up. */
export function Ring({ size, width, part, label, className }: { size: number; width: number; part: number; label: string; className: string }) {
  const r = (size - width) / 2
  const c = 2 * Math.PI * r
  return (
    <svg className={`ring ${className}`} width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label}>
      <circle className="ring-track" cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={width} />
      <circle className="ring-fill" cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={width} strokeLinecap="round"
        strokeDasharray={`${(c * Math.min(1, Math.max(0, part))).toFixed(1)} ${c.toFixed(1)}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
    </svg>
  )
}

function Tick() {
  return (
    <svg className="tick" width="16" height="16" viewBox="0 0 24 24" role="img" aria-label="Done">
      <path d="M5 12.5l4.5 4.5L19 7.5" fill="none" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

interface ClockProps {
  total: number
  section: string | null
  seconds: number
  running: boolean
  /** When the server sent them (its Unix seconds), and its clock minus this device's. */
  at?: number
  skew: number
  /** The page can't reach the server: the clocks stand still, grey, until it's back. */
  offline: boolean
  session: number
  plan: number
  /** On a break: the button reads Resume. */
  paused: boolean
  /** Pause or resume; none when there's no lesson to pause. */
  onToggle?: () => void
}

/** Learn time: the minutes that count, of the session's, and this step's of its plan. Paused while Qwen writes,
 *  during a break and between steps. */
function LearnTime({ total, section, seconds, running, at, skew, offline, session, plan, paused, onToggle }: ClockProps) {
  const all = useTicking({ seconds: total, running, at, skew, held: offline })
  const mine = useTicking({ seconds, running, at, skew, held: offline })
  const title = SECTIONS.find((s) => s.key === section)?.title
  return (
    <div className={`learn-time ${running && !offline ? '' : 'paused'}`}>
      <Ring size={44} width={6} part={all / (session * 60 || 1)} className="big" label={`${clock(all)} of ${session} minutes`} />
      <div className="learn-total">
        <span className="learn-label">Learn time</span>
        <span className="learn-clock"><b>{clock(all)}</b> of {session} min
          {/* Its space is kept, so nothing moves when the clock stops or starts. */}
          <span className="paused-badge" aria-hidden={running} style={{ visibility: running ? 'hidden' : 'visible' }}>
            <svg width="12" height="12" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="5" width="4" height="14" rx="1.5" fill="currentColor" /><rect x="14" y="5" width="4" height="14" rx="1.5" fill="currentColor" /></svg>
            Not counting
          </span>
        </span>
      </div>
      {title && plan > 0 && <span className="learn-step">{title} <b>{clock(mine)}</b> of {plan} min</span>}
      {onToggle && (
        // One width for both labels, so nothing on the bar moves when it changes. Disabled while the clock is
        // stopped and the lesson isn't paused: there's nothing to pause until Qwen goes on.
        <button className="pause-toggle" onClick={onToggle} disabled={!running && !paused}
          aria-label={paused ? 'Resume the lesson' : 'Pause the lesson'}>
          <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
            {paused ? <path d="M7 5l12 7-12 7z" fill="currentColor" />
              : <path d="M8 5v14M16 5v14" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />}
          </svg>
          {paused ? 'Resume' : 'Pause'}
        </button>
      )}
    </div>
  )
}

interface Props {
  state: LessonState
  /** Qwen hasn't written it yet. */
  unwritten: (key: string) => boolean
  shown: string
  /** A step that can't be opened: nothing in it yet, or Qwen is still writing it. */
  locked: (key: string) => boolean
  writing: (key: string) => boolean
  onOpen: (key: string) => void
  /** Pause or resume the lesson (none: nothing to pause). */
  onPause?: () => void
  onResume?: () => void
  /** Whether the page can reach the server. */
  connected: boolean
}

/** The lesson's steps in order: done ones ticked, the current one with its ring, the ones to come greyed out
 *  until Qwen has written them. Done steps open for looking back. Then the learn-time clock. */
export function Stepper({ state, shown, locked, unwritten, writing, onOpen, onPause, onResume, connected }: Props) {
  const steps = SECTIONS.filter((s) => state.plan[s.key] > 0 || state.entries[s.key]?.length || s.key === state.section || (s.key === 'finish' && s.key in state.plan))
  const at = steps.findIndex((s) => s.key === state.section)
  const c = state.clock
  return (
    <div className="stepper">
      <nav className="steps" aria-label="Lesson steps">
        {steps.map((s, i) => {
          const done = i < at || (!!state.ended && i <= at)
          const current = s.key === state.section && !state.ended
          const plan = state.plan[s.key] ?? 0
          const spent = current && c?.key === s.key ? c.seconds : state.times[s.key] ?? 0
          return (
            <span key={s.key} className="step-wrap">
              <button className={`step ${current ? 'current' : ''} ${done ? 'done' : ''} ${s.key === shown ? 'shown' : ''} ${i > at && !current ? 'later' : ''} ${unwritten(s.key) ? 'unwritten' : ''}`}
                aria-current={s.key === shown ? 'step' : undefined} disabled={locked(s.key)} onClick={() => onOpen(s.key)}>
                {s.title}
                {/* One slot after the name for the step's state: its space is kept, so the name never moves. */}
                <span className="step-icon">
                  {done ? <Tick />
                    : writing(s.key) ? <span className="spinner small" role="img" aria-label="being written" />
                    : current && plan ? <Ring size={16} width={2.5} part={spent / (plan * 60)} className="small" label={`${clock(spent)} of ${plan} minutes`} />
                    : null}
                </span>
              </button>
              {i < steps.length - 1 && (
                <svg className="step-arrow" width="10" height="10" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
              )}
            </span>
          )
        })}
      </nav>
      {c && (
        <LearnTime key={c.version} total={c.total} section={c.key} seconds={c.seconds} running={c.running && !state.ended}
          at={c.at} skew={state.skew} offline={!connected}
          session={state.session || 55} plan={c.key ? state.plan[c.key] ?? 0 : 0} paused={!!state.paused}
          onToggle={state.ended ? undefined : state.paused ? onResume : onPause} />
      )}
    </div>
  )
}
