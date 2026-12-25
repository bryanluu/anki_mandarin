import { useState } from 'react'
import type { Job } from '../protocol'
import { Elapsed } from './Elapsed'

const MARK: Record<Job['state'], string> = { waiting: '·', writing: '', ready: '✅', trouble: '⚠️' }   // writing: a spinner
const SAID: Record<Job['state'], string> = { waiting: 'waiting', writing: 'being written', ready: 'ready', trouble: 'had a problem' }

interface Props {
  /** version counts the updates: a new one restarts the seconds of the part being written. */
  material: { done: number; total: number; jobs: Job[]; version: number }
}

/** The lesson Qwen is still writing, like the terminal app's ⏳ 7/19 and its 📦 overview: a bar that
 * opens the list of parts. Once everything is written it shrinks to a ✓ that still opens the list. */
export function Writing({ material }: Props) {
  const [open, setOpen] = useState(false)
  const busy = material.jobs.some((j) => j.state === 'waiting' || j.state === 'writing')
  const trouble = material.jobs.some((j) => j.state === 'trouble')
  const share = material.total ? material.done / material.total : 1
  const writing = material.jobs.find((j) => j.state === 'writing')

  return (
    <div className={`writing ${busy ? 'busy' : 'all-written'}`}>
      <button className="writing-bar" aria-expanded={open} onClick={() => setOpen(!open)}
        title={busy ? 'Qwen writes the lesson while you study. Tap for each part.' : 'Tap for each part.'}>
        <span className="writing-label">
          {busy ? (
            <>
              <span className="spinner" aria-hidden="true" /> Writing {writing ? `${writing.emoji} ${writing.title}` : 'the lesson'}
            </>
          ) : trouble ? (
            '⚠️ Written, with a problem'
          ) : (
            '📦 All written'
          )}
          <span className="writing-count"> {material.done}/{material.total}</span>
        </span>
      </button>
      {/* Beside the button, not in it: a progress bar inside would add its value to the button's name. */}
      <span className="meter" role="progressbar" aria-label="Lesson written" aria-valuemin={0}
        aria-valuemax={material.total} aria-valuenow={material.done}>
        <span style={{ transform: `scaleX(${share})` }} />
      </span>
      {open && (
        <ul className="jobs" aria-label="The lesson's parts">
          {material.jobs.map((job) => (
            <li key={job.key} className={`job ${job.state}`}>
              <span className="job-mark" aria-hidden="true">
                {job.state === 'writing' ? <span className="spinner" /> : MARK[job.state]}
              </span>
              <span className="job-title">{job.emoji} {job.title}</span>
              <span className="job-steps">{job.done}/{job.steps}</span>
              <span className="job-time">
                <span className="visually-hidden">{SAID[job.state]}, </span>
                {job.state === 'waiting' ? 'waiting' : job.state === 'writing'
                  ? <Elapsed key={material.version} from={job.seconds} after={0} />
                  : `${job.seconds} s`}
              </span>
              {job.problems.map((p) => <span key={p} className="job-problem">⚠️ {p}</span>)}
            </li>
          ))}
          {busy && <li className="job-note">💡 Qwen pauses this whenever it checks an answer or looks up a word.</li>}
        </ul>
      )}
    </div>
  )
}
