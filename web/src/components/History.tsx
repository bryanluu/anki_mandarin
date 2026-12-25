import { useEffect, useState } from 'react'
import type { Backend } from '../backend'
import type { Run } from '../protocol'

/** The last lessons, part by part, with "don't count" on each part (resume.ignore_parts). */
export function History({ backend }: { backend: Backend }) {
  const [runs, setRuns] = useState<Run[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = () => backend.history().then(setRuns).catch(() => setError("Can't reach the computer."))
  useEffect(() => {
    load()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- once, when the page opens

  const ignore = async (run: Run, key: string) => {
    const problem = await backend.ignore(run.day, run.index, key)
    if (problem) setError(problem)
    else load()
  }

  if (error) return <p className="banner">{error}</p>
  if (!runs) return <p role="status">Loading…</p>
  if (!runs.length) return <p>No lessons yet.</p>
  return (
    <div className="history">
      <h1>History</h1>
      <p className="quiet">
        A part's time can be left out when it wasn't a fair measure (you were interrupted). It stays in the log.
      </p>
      {runs.map((run) => (
        <section key={`${run.day}-${run.index}`} className="run">
          <h2>
            {run.day} <small>{run.started.slice(11, 16)}</small>
            <span className="total">{run.lesson_minutes.toFixed(0)} min</span>
          </h2>
          <table>
            <tbody>
              {run.parts.map((p) => (
                <tr key={p.key} className={p.ignored ? 'ignored' : ''}>
                  <th scope="row">
                    <span aria-hidden="true">{p.emoji}</span> {p.title}
                  </th>
                  <td>{p.minutes.toFixed(0)} min</td>
                  <td className="quiet">{p.away >= 1 ? `⏸️ ${p.away.toFixed(0)} away` : ''}</td>
                  <td>
                    {p.ignored ? (
                      <span className="quiet">🚫 not counted</span>
                    ) : (
                      <button className="small" onClick={() => ignore(run, p.key)} aria-label={`Don't count ${p.title} on ${run.day}`}>
                        Don't count
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  )
}
