import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { LookupResult } from '../protocol'
import type { Anchor } from './SelectionLookup'

interface Props {
  lookup: { n: number; text: string; result: LookupResult | null }
  kept: Record<string, boolean>
  onKeep: (word: string, keep: boolean) => void
  onLookup: (text: string) => void
  /** The selected text it's about, if it came from a selection: the card sits by it. */
  anchor: Anchor | null
}

const GAP = 10
const EDGE = 8

const IN_DECK: Record<string, string> = {
  review: 'Tagged "lookup" and set to review today.',
  learning: 'Tagged "lookup". It is new or in learning, so it comes up anyway.',
  suspended: 'Suspended. Tagged "lookup", nothing else changed.',
  unknown: "Anki couldn't be updated just now.",
}

/** What a look-up found: pinyin, meaning, an example, and what it means for your deck. Closes with ✕ or Esc,
 *  and comes back for the next look-up. */
export function LookupCard({ lookup, kept, onKeep, onLookup, anchor }: Props) {
  const [closed, setClosed] = useState(0) // the number of the last look-up closed
  const open = closed !== lookup.n
  const card = useRef<HTMLElement>(null)
  const [place, setPlace] = useState<{ left: number; top: number; arrow: number; above: boolean } | null>(null)

  // Under the selected text, or above it if there's no room below; within the window's width. Measured after
  // each render that can change its size (the result coming in), before the browser paints.
  useLayoutEffect(() => {
    const el = card.current
    if (!open || !el) return
    const width = el.offsetWidth
    const height = el.offsetHeight
    const view = document.documentElement.clientWidth
    const at = anchor ?? { x: window.scrollX + view / 2, top: window.scrollY + 64, bottom: window.scrollY + 64 } // a typed look-up: near the top
    const left = Math.max(EDGE, Math.min(view - width - EDGE, at.x - width / 2))
    const roomBelow = window.scrollY + window.innerHeight - at.bottom
    const above = !!anchor && roomBelow < height + GAP + EDGE && at.top - window.scrollY > height + GAP + EDGE
    setPlace({ left, top: above ? at.top - GAP - height : at.bottom + GAP, arrow: anchor ? at.x - left : -1, above })
  }, [open, anchor, lookup.n, lookup.result])

  useEffect(() => {
    if (!open) return
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setClosed(lookup.n)
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [open, lookup.n])

  if (!open) return null
  const r = lookup.result
  const title = r?.kind === 'word' ? r.word : lookup.text.replace(/^\?/, '')
  return createPortal(
    <aside ref={card} className={`lookup-card${place?.above ? ' above' : ''}`} role="dialog" aria-label={`Look-up: ${title}`}
      style={place ? { left: place.left, top: place.top } : { visibility: 'hidden' }}>
      {place && place.arrow >= 0 && <span className="lookup-arrow" style={{ left: place.arrow }} aria-hidden="true" />}
      <div className="lookup-head">
        <span className="lookup-title" lang="zh">{title}</span>
        {r?.kind === 'word' && <span className="word-pinyin">{r.pinyin}</span>}
        <button type="button" className="icon close" aria-label="Close the look-up" onClick={() => setClosed(lookup.n)}>✕</button>
      </div>
      {r === null && (
        <p className="lookup-wait" role="status"><span className="spinner" aria-hidden="true" /> Looking it up…</p>
      )}
      {r?.kind === 'word' && (
        <>
          <p className="lookup-meaning">{r.meaning}</p>
          {r.example && (
            <p className="lookup-example"><span lang="zh">{r.example.zh}</span><br /><span className="muted">{r.example.en}</span></p>
          )}
          {r.status === 'deck' && <p className="lookup-status">📚 In your deck. {IN_DECK[r.deck ?? 'unknown']}</p>}
          {r.status === 'today' && <p className="lookup-status">🆕 One of today's new words: its card comes in this lesson.</p>}
          {r.status === 'new' && (
            <label className="lookup-keep">
              <input type="checkbox" checked={kept[r.word] ?? r.keep ?? false} onChange={(e) => onKeep(r.word, e.target.checked)} />
              Make a card at the end of the lesson
            </label>
          )}
          {r.note && <p className="lookup-note">⚠️ {r.note}</p>}
        </>
      )}
      {r?.kind === 'phrase' && (
        <>
          <p className="lookup-meaning">{r.translation}</p>
          {r.words.length > 0 && (
            <ul className="lookup-words" aria-label="Its words: tap one to look it up">
              {r.words.map((w) => (
                <li key={w.word}>
                  <button type="button" onClick={() => onLookup(w.word)}>
                    <span lang="zh">{w.word}</span> <span className="word-pinyin">{w.pinyin}</span> <span className="muted">{w.gloss}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {r?.kind === 'none' && <p className="lookup-note">{r.note}</p>}
    </aside>,
    document.body,
  )
}
