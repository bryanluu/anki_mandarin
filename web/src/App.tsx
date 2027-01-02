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
import { useKeys } from './keys'

const PAGES = [
  { key: 'home', title: 'Home' },
  { key: 'lesson', title: 'Lesson' },
  { key: 'history', title: 'History' },
  { key: 'settings', title: 'Settings' },
] as const
type Page = (typeof PAGES)[number]['key']

/** The page lives in the URL's #hash, so Back works and a reload stays put, without a router library. */
const pageFromHash = (): Page => (PAGES.find((p) => `#${p.key}` === location.hash)?.key ?? 'home') as Page

/** What the tutor is about: the question being asked, if there is one (then it gives hints, not the answer). */
const about = (state: LessonState) => (state.current ? `About question ${state.current.n} · hints only` : null)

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
  // On each (re)connection the server replays the lesson: the page builds it on the side and swaps it in at
  // `replayed`, which also sets the clocks by the server's time.
  useEffect(
    () =>
      backend.connect(
        (event) => dispatch(event.type === 'replayed' ? { ...event, received: Date.now() } : event),
        () => {
          setConnected(true)
          dispatch({ type: 'reset' })
        },
        () => setConnected(false),
      ),
    [backend],
  )
  // "Reconnecting…" only after a second without the server, so a quick reconnect shows nothing.
  const [reconnecting, setReconnecting] = useState(false)
  useEffect(() => {
    if (connected) return
    const timer = setTimeout(() => setReconnecting(true), 1000)
    return () => {
      clearTimeout(timer)
      setReconnecting(false)
    }
  }, [connected])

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

  // The buttons' keys (keys.tsx), and Escape, which closes the help and the tutor from anywhere.
  useKeys()
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setHelpOpen(false)
      setTutorOpen(false)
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
          <button className="icon" onClick={() => setTutorOpen((o) => !o)} aria-pressed={tutorOpen} aria-label="Tutor" title="Tutor (T)" data-key="T" aria-keyshortcuts="T">🦉</button>
          <button className="icon" onClick={() => setHelpOpen(true)} aria-label="Keys and help" title="Keys (?)" data-key="?" aria-keyshortcuts="?">❔</button>
        </div>
      </header>
      {backend.demo && (
        <p className="banner demo" role="note">
          Demo: a recorded lesson. The real app runs on my computer, where a local LLM (Qwen) writes each lesson
          and grades the answers; here, answers are only checked against the expected text.
        </p>
      )}
      {problem && <p className="banner" role="alert">{problem}</p>}
      {/* key: a new <main> for each page, so its fade-in plays when the page changes. */}
      {/* While reconnecting, the page behind the veil can't be used, as behind the pause screen. */}
      <main key={page} className="page" inert={reconnecting}>
        {page === 'home' && <Home status={status} last={last} demo={backend.demo} onStart={start} onOpenLesson={() => go('lesson')} />}
        {page === 'lesson' && (
          <LessonView
            state={state}
            onAnswer={(id, text) => backend.send({ type: 'answer', id, text })}
            onHere={() => backend.send({ type: 'here' })}
            onGone={() => backend.send({ type: 'gone' })}
            onStop={() => backend.send({ type: 'stop' })}
            onPause={(auto, ago) => backend.send(auto ? { type: 'pause', auto, ago: Math.round(ago) } : { type: 'pause' })}
            onResume={() => backend.send({ type: 'resume' })}
            onStart={() => start('continue')}
            onLookup={(text) => backend.send({ type: 'lookup', text })}
            onKeep={(word, keep) => backend.send({ type: 'keep', word, keep })}
            onDictation={(text) => backend.send({ type: 'dictation', text, answer: true })}
            onSlip={(typed, picked) => backend.send({ type: 'slip', typed, picked })}
            connected={connected}
          />
        )}
        {page === 'history' && <History backend={backend} />}
        {page === 'settings' && <SettingsPage settings={settings} onChange={setSettings} />}
      </main>
      <Footer live={status?.version} />
      {tutorOpen && (
        <TutorPanel messages={state.tutor} running={running} about={about(state)} onAsk={(q) => backend.send({ type: 'tutor', question: q })}
          onClose={() => setTutorOpen(false)} looking={state.lookup?.text}
          onLookup={page === 'lesson' && running ? (word) => backend.send({ type: 'lookup', text: word }) : undefined} />
      )}
      {helpOpen && <HelpSheet onClose={() => setHelpOpen(false)} />}
      {/* Fixed at the bottom: it takes no space, so nothing on the page moves when it comes or goes. */}
      {reconnecting && (
        <div className="reconnecting">
          <p className="reconnecting-card" role="status">
            <span className="spinner" aria-hidden="true" />
            <b>Reconnecting…</b>
            <span>Your answers and your place are kept.</span>
          </p>
        </div>
      )}
    </div>
  )
}
