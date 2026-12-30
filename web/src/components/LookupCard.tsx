import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import type { LookupResult } from '../protocol'
import { restoreFocus, unmark } from '../highlight'
import { WordIcon } from './WordIcon'

interface Props {
  lookup: { n: number; text: string; result: LookupResult | null }
  kept: Record<string, boolean>
  onKeep: (word: string, keep: boolean) => void
  onLookup: (text: string) => void
}

const IN_DECK: Record<string, string> = {
  review: 'Tagged lookup and made due today.',
  learning: 'Tagged lookup; it comes up anyway.',
  suspended: 'Tagged lookup; it is suspended.',
  unknown: "Anki couldn't be updated just now.",
}

/** Back to the question, when the focus wasn't anywhere before: its first box, or its main button. */
function backToQuestion() {
  const page = document.querySelector('.page-card.turn, .question')
  const target = page?.querySelector<HTMLElement>('input:not([disabled]), textarea, button.option:not([disabled]), button.primary')
  target?.focus()
}

/** What a look-up found: pinyin, meaning, an example, and what it means for your deck. It opens beside the text
 *  (a sheet from the bottom on a phone), never over it; ✕, Back to the question or Esc close it, and the next
 *  look-up opens it again. */
export function LookupCard({ lookup, kept, onKeep, onLookup }: Props) {
  const [closed, setClosed] = useState(0) // the number of the last look-up closed
  const [copied, setCopied] = useState<number | null>(null)   // the look-up whose text was copied
  const open = closed !== lookup.n

  const close = () => {
    setClosed(lookup.n)
    unmark()
    restoreFocus(backToQuestion)
  }

  useEffect(() => {
    if (!open) return
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setClosed(lookup.n)
      unmark()
    }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [open, lookup.n])

  if (!open) return null
  const r = lookup.result
  const title = r?.kind === 'word' ? r.word : lookup.text.replace(/^\?/, '')
  return createPortal(
    <aside className="lookup-card lookup-side" role="dialog" aria-label={`Look-up: ${title}`}>
      <div className="lookup-head">
        <span className="lookup-title" lang="zh">{title}</span>
        {r?.kind === 'word' && <span className="word-pinyin">{r.pinyin}</span>}
        {r?.kind === 'word' && (r.status === 'new' || r.status === 'deck') && <WordIcon status={r.status} />}
        <button type="button" className="small copy" onClick={() => { void navigator.clipboard?.writeText(title); setCopied(lookup.n) }}>
          {copied === lookup.n ? 'Copied' : 'Copy'}
        </button>
        <button type="button" className="icon close" aria-label="Close the look-up" onClick={close}>✕</button>
      </div>
      {r === null && (
        <p className="lookup-wait" role="status">
          <span className="spinner" aria-hidden="true" />
          <span>Asking Qwen for the pinyin and meaning. It's also writing your lesson, so this can take a few seconds.</span>
        </p>
      )}
      {r?.kind === 'word' && (
        <>
          <p className="lookup-meaning">{r.meaning}</p>
          {r.example && (
            <p className="lookup-example"><span lang="zh">{r.example.zh}</span><br /><span className="muted">{r.example.en}</span></p>
          )}
          {r.status === 'deck' && <p className="lookup-banner">{IN_DECK[r.deck ?? 'unknown']}</p>}
          {r.status === 'today' && <p className="lookup-banner">🆕 One of today's new words.</p>}
          {r.status === 'new' && (
            <label className="lookup-banner lookup-keep">
              <input type="checkbox" checked={kept[r.word] ?? r.keep ?? false} onChange={(e) => onKeep(r.word, e.target.checked)} />
              Make a card for it at the end of the lesson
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
                    {w.today && <span className="lookup-today">🆕 Today's new word</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {r?.kind === 'none' && <p className="lookup-note">{r.note}</p>}
      <div className="lookup-actions">
        <button type="button" className="primary" onClick={close}>Back to the question</button>
      </div>
    </aside>,
    document.body,
  )
}
