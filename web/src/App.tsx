import { useCallback, useEffect, useReducer, useState } from 'react'
import './App.css'
import type { Backend } from './backend'
import { Footer } from './components/Footer'
import { History } from './components/History'
import { HelpSheet } from './components/HelpSheet'
import { Home } from './components/Home'
import { LessonView } from './components/LessonView'
import { SettingsPage } from './components/SettingsPage'
import { TutorPanel } from './components/TutorPanel'
import { empty, reduce, type LessonState } from './lesson'
import type { Run, Status } from './protocol'
import { flags, load, save, type Settings, type Start } from './settings'

const PAGES = [
  { key: 'home', title: 'Home' },
  { key: 'lesson', title: 'Lesson' },
  { key: 'history', title: 'History' },
  { key: 'settings', title: 'Settings' },
] as const
type Page = (typeof PAGES)[number]['key']

/** The page lives in the URL's #hash, so Back works and a reload stays put, without a router library. */
const pageFromHash = (): Page => (PAGES.find((p) => `#${p.key}` === location.hash)?.key ?? 'home') as Page

/** What the tutor is about: the question on the screen, if there is one. */
function about(state: LessonState) {
  const list = state.entries[state.section ?? ''] ?? []
  for (let i = list.length - 1; i >= 0; i--) {
    const e = list[i]
    if (e.kind === 'start') return `About question ${e.exercise.n}`
  }
  return null
}

export default function App({ backend }: { backend: Backend }) {
  const [state, dispatch] = useReducer(reduce, empty)
  const [page, setPage] = useState<Page>(pageFromHash)
  const [settings, setSettings] = useState<Settings>(load)
  const [status, setStatus] = useState<Status | null>(null)
  const [last, setLast] = useState<Run | null>(null)
  const [connected, setConnected] = useState(true)
  const [tutorOpen, setTutorOpen] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  // One connection for the page's whole life. The cleanup function React keeps from the effect closes
  // it when the app goes away (and in development, when StrictMode mounts the app twice on purpose).
  useEffect(
    () =>
      backend.connect(
        dispatch,
        () => {
          setConnected(true)
          dispatch({ type: 'reset' }) // the server replays the lesson next
        },
        () => setConnected(false),
      ),
    [backend],
  )

  const refresh = useCallback(() => {
    backend.status().then(setStatus).catch(() => setStatus(null))
    backend.history().then((runs) => setLast(runs[0] ?? null)).catch(() => setLast(null))
  }, [backend])
  useEffect(refresh, [refresh, state.ended])

  useEffect(() => {
    const onHash = () => setPage(pageFromHash())
    addEventListener('hashchange', onHash)
    return () => removeEventListener('hashchange', onHash)
  }, [])
  const go = (next: Page) => {
    location.hash = next
    setPage(next)
  }

  useEffect(() => {
    document.documentElement.dataset.theme = settings.theme
    save(settings)
  }, [settings])

  // The server's :help answer opens the help sheet. React's pattern for "react to a new value" without
  // an effect: remember the last one seen, and when it changes, update state during render.
  // https://react.dev/learn/you-might-not-need-an-effect#adjusting-some-state-when-a-prop-changes
  const [seenHelp, setSeenHelp] = useState(state.help)
  if (state.help !== seenHelp) {
    setSeenHelp(state.help)
    if (state.help) setHelpOpen(true)
  }

  // Keys that work anywhere except while typing: ? for help, Escape to close.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement
      if (e.key === 'Escape') {
        setHelpOpen(false)
        setTutorOpen(false)
      } else if (!typing && e.key === '?') {
        setHelpOpen(true)
      }
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [])

  const start = async (how: Start) => {
    setProblem(null)
    const error = await backend.start(flags(settings, how))
    if (error) setProblem(error)
    else go('lesson')
    refresh()
  }
  const running = state.started && !state.ended

  return (
    <div className={`app ${tutorOpen ? 'with-tutor' : ''}`}>
      <header className="top">
        <a className="brand" href="#home" onClick={() => go('home')}><span className="brand-mark" aria-hidden="true">汉</span> Anki Mandarin</a>
        <nav aria-label="Pages">
          {PAGES.map((p) => (
            <a key={p.key} href={`#${p.key}`} aria-current={page === p.key ? 'page' : undefined} onClick={() => setPage(p.key)}>
              {p.title}
              {p.key === 'lesson' && running && <span className="dot" aria-label="(running)" />}
            </a>
          ))}
        </nav>
        <div className="top-actions">
          <button className="icon" onClick={() => setTutorOpen((o) => !o)} aria-pressed={tutorOpen} aria-label="Tutor">🦉</button>
          <button className="icon" onClick={() => setHelpOpen(true)} aria-label="Help">❔</button>
        </div>
      </header>
      {backend.demo && (
        <p className="banner demo" role="note">
          Demo: a recorded lesson. The real app runs on my computer, where a local LLM (Qwen) writes each lesson
          and grades the answers; here, answers are only checked against the expected text.
        </p>
      )}
      {!connected && <p className="banner" role="alert">Reconnecting to the computer…</p>}
      {problem && <p className="banner" role="alert">{problem}</p>}
      {/* key: a new <main> for each page, so its fade-in plays when the page changes. */}
      <main key={page} className="page">
        {page === 'home' && <Home status={status} last={last} demo={backend.demo} onStart={start} onOpenLesson={() => go('lesson')} />}
        {page === 'lesson' && (
          <LessonView
            state={state}
            onAnswer={(id, text) => backend.send({ type: 'answer', id, text })}
            onHere={() => backend.send({ type: 'here' })}
            onGone={() => backend.send({ type: 'gone' })}
            onStop={() => backend.send({ type: 'stop' })}
            onStart={() => start('continue')}
            onLookup={(text) => backend.send({ type: 'lookup', text })}
            onKeep={(word, keep) => backend.send({ type: 'keep', word, keep })}
            onDictation={(text) => backend.send({ type: 'dictation', text, answer: true })}
            onSlip={(typed, picked) => backend.send({ type: 'slip', typed, picked })}
          />
        )}
        {page === 'history' && <History backend={backend} />}
        {page === 'settings' && <SettingsPage settings={settings} onChange={setSettings} />}
      </main>
      <Footer />
      {tutorOpen && (
        <TutorPanel messages={state.tutor} running={running} about={about(state)} onAsk={(q) => backend.send({ type: 'tutor', question: q })}
          onClose={() => setTutorOpen(false)} />
      )}
      {helpOpen && <HelpSheet lines={state.help} onClose={() => setHelpOpen(false)} />}
    </div>
  )
}
