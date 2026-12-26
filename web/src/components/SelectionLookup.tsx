import { useEffect, useRef, useState, type RefObject } from 'react'

const CJK = /[\u3400-\u9fff]/
const MAX = 40 // longer selections are a paragraph, not something to look up

interface Pill {
  text: string
  x: number
  y: number
  top: number
}

/** Where the looked-up text is on the page (not the window), so a card can sit by it and scroll with it. */
export interface Anchor {
  x: number
  top: number
  bottom: number
}

/** The selection inside `area`, if it's some Chinese to look up, with where to put the pill (under it). */
function selected(area: HTMLElement | null): Pill | null {
  const selection = document.getSelection()
  if (!area || !selection || selection.isCollapsed || selection.rangeCount === 0) return null
  const range = selection.getRangeAt(0)
  if (!area.contains(range.commonAncestorContainer)) return null
  const start = range.startContainer instanceof Element ? range.startContainer : range.startContainer.parentElement
  if (start?.closest('input, textarea, button')) return null // typing, or a control: not text to look up
  const text = selection.toString().replace(/\s+/g, ' ').trim()
  if (!text || !CJK.test(text) || [...text].length > MAX) return null
  const rect = range.getBoundingClientRect()
  return { text, x: rect.left + rect.width / 2, y: rect.bottom, top: rect.top }
}

/** A "Look up …" pill under Chinese selected in `area`. Tapping it looks the selection up. */
export function SelectionLookup({ area, onLookup }: { area: RefObject<HTMLElement | null>; onLookup: (text: string, at: Anchor) => void }) {
  const [pill, setPill] = useState<Pill | null>(null)
  const hide = useRef<number | undefined>(undefined)

  useEffect(() => {
    const changed = () => {
      const found = selected(area.current)
      window.clearTimeout(hide.current)
      if (found) setPill(found)
      // On a phone, the tap on the pill clears the selection first: the pill waits a moment for the tap.
      else hide.current = window.setTimeout(() => setPill(null), 400)
    }
    const away = () => setPill(null) // the pill would no longer sit under its text
    document.addEventListener('selectionchange', changed)
    window.addEventListener('scroll', away, { passive: true })
    window.addEventListener('resize', away)
    return () => {
      document.removeEventListener('selectionchange', changed)
      window.removeEventListener('scroll', away)
      window.removeEventListener('resize', away)
      window.clearTimeout(hide.current)
    }
  }, [area])

  if (!pill) return null
  const width = Math.min(window.innerWidth, document.documentElement.clientWidth || window.innerWidth)
  const left = Math.max(12, Math.min(width - 12, pill.x))
  return (
    <button
      type="button"
      className="lookup-pill"
      style={{ left, top: pill.y + 12 }}
      // Keep the selection while the button is pressed (on a computer, a press would clear it first).
      onPointerDown={(e) => e.preventDefault()}
      onClick={() => {
        window.clearTimeout(hide.current)
        onLookup(pill.text, { x: pill.x + window.scrollX, top: pill.top + window.scrollY, bottom: pill.y + window.scrollY })
        document.getSelection()?.removeAllRanges()
        setPill(null)
      }}
    >
      {/* Points at the selection, which may not be the pill's middle when the pill is kept inside the window. */}
      <span className="lookup-pill-arrow" style={{ left: `calc(50% + ${pill.x - left}px)` }} aria-hidden="true" />
      🔎 Look up <span lang="zh">{[...pill.text].length > 12 ? `${[...pill.text].slice(0, 12).join('')}…` : pill.text}</span>
    </button>
  )
}
