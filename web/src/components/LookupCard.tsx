import { useEffect, useState } from 'react'
import type { LookupResult } from '../protocol'
import { Popover, type Anchor } from './Popover'

interface Props {
  lookup: { n: number; text: string; result: LookupResult | null }
  kept: Record<string, boolean>
  onKeep: (word: string, keep: boolean) => void
  onLookup: (text: string) => void
  /** The selected text it's about, if it came from a selection: the card sits by it. */
  anchor: Anchor | null
}


const IN_DECK: Record<string, string> = {
  review: 'Due today.',
  learning: 'It comes up anyway.',
  suspended: 'Suspended.',
  unknown: "Anki couldn't be updated just now.",
}

/** What a look-up found: pinyin, meaning, an example, and what it means for your deck. Closes with ✕ or Esc,
 *  and comes back for the next look-up. */
export function LookupCard({ lookup, kept, onKeep, onLookup, anchor }: Props) {
  const [closed, setClosed] = useState(0) // the number of the last look-up closed
  const [copied, setCopied] = useState<number | null>(null)   // the look-up whose text was copied
  const open = closed !== lookup.n

  useEffect(() => {
    if (!open) return
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setClosed(lookup.n)
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [open, lookup.n])

  if (!open) return null
  const r = lookup.result
  const title = r?.kind === 'word' ? r.word : lookup.text.replace(/^\?/, '')
  // By the selected text (a typed look-up, with none, near the top); measured again when the result comes in.
  return (
    <Popover anchor={anchor} className="lookup-card" size={`${lookup.n}:${r === null}`} role="dialog" label={`Look-up: ${title}`}>
      <div className="lookup-head">
        <span className="lookup-title" lang="zh">{title}</span>
        {r?.kind === 'word' && <span className="word-pinyin">{r.pinyin}</span>}
        <button type="button" className="small copy" onClick={() => { void navigator.clipboard?.writeText(title); setCopied(lookup.n) }}>
          {copied === lookup.n ? 'Copied' : 'Copy'}
        </button>
        <button type="button" className="icon close" aria-label="Close the look-up" onClick={() => setClosed(lookup.n)}>×</button>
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
          {r.status === 'today' && <p className="lookup-status">🆕 One of today's new words: you'll learn it in a moment, so no card is needed.</p>}
          {r.status === 'new' && (
            <label className="lookup-keep">
              <input type="checkbox" checked={kept[r.word] ?? r.keep ?? false} onChange={(e) => onKeep(r.word, e.target.checked)} />
              Make a card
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
                    {w.today && <span className="lookup-today">🆕 Today's new word: you'll learn it in a moment</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {r?.kind === 'none' && <p className="lookup-note">{r.note}</p>}
    </Popover>
  )
}
