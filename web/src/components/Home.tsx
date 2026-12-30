import type { Run, Status } from '../protocol'
import type { Start } from '../settings'

interface Props {
  status: Status | null
  last: Run | null
  demo: boolean
  onStart: (start: Start) => void
  onOpenLesson: () => void
}

const mark = (up: boolean) => (up ? '✅' : '❌')

export function Home({ status, last, demo, onStart, onOpenLesson }: Props) {
  const elsewhere = status?.running && !status.here ? status.running : null
  return (
    <div className="home">
      <h1>你好！ Today's HSK 4 lesson</h1>
      {status && !demo && (
        <p className="services">
          {mark(status.anki)} Anki · {mark(status.ollama)} Ollama
          {!status.anki && <span className="quiet"> (opened for you when the lesson starts)</span>}
        </p>
      )}
      {elsewhere ? (
        <p className="banner">A lesson is running in {elsewhere}. Finish or stop it there first.</p>
      ) : status?.here ? (
        <button className="primary big" onClick={onOpenLesson}>Back to the lesson</button>
      ) : (
        <div className="start">
          <button className="primary big" onClick={() => onStart('continue')}>
            {status?.unfinished ? 'Continue lesson' : 'Start lesson'}
          </button>
          <div className="start-other">
            <button onClick={() => onStart('restart')} title="An unfinished lesson begins again with the same material">
              Restart
            </button>
            <button onClick={() => onStart('redo')} title="Everything written anew by Qwen">
              Redo with new material
            </button>
          </div>
        </div>
      )}
      {last && (
        <section className="last" aria-label="Last lesson">
          <h2>Last lesson: {last.day}</h2>
          <p>
            {last.lesson_minutes.toFixed(0)} min of lesson
            {last.plan ? ` (of a ${last.plan}-minute session)` : ''}
            {last.parts.find((p) => p.key === 'anki') && !last.parts.find((p) => p.key === 'anki')?.ignored
              ? `, then ${last.parts.find((p) => p.key === 'anki')!.minutes.toFixed(0)} min of Anki`
              : ''}
            .
          </p>
        </section>
      )}
    </div>
  )
}
