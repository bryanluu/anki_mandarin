import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.tsx'
import { live, type Backend } from './backend'
import './index.css'

// `npm run build:demo` (mode "demo") makes the GitHub Pages build, which replays a recorded lesson.
// The import is dynamic, so the recording isn't in the live app's files at all.
const backend: Promise<Backend> =
  import.meta.env.MODE === 'demo' ? import('./demo/demo').then((m) => m.demo()) : Promise.resolve(live())

backend.then((b) =>
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App backend={b} />
    </StrictMode>,
  ),
)
