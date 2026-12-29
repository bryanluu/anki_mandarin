import { Key } from './Key'
import { useEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { Popover, type Anchor } from './Popover'
import { paint, rememberFocus, unmark } from '../highlight'

const CJK = /[\u3400-\u9fff]/
const MAX = 40 // longer selections are a paragraph, not something to look up
const HOLD = 350 // ms a finger rests on the text before it selects

interface Selected {
  text: string
  at: Anchor
}

type Caret = { node: Node; offset: number }

/** The text position under a point, if it's lesson text (not a control or a box to type in). */
function caretAt(x: number, y: number, area: HTMLElement): Caret | null {
  const doc = document as Document & { caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null }
  let caret: Caret | null = null
  if (doc.caretPositionFromPoint) {
    const p = doc.caretPositionFromPoint(x, y)
    if (p) caret = { node: p.offsetNode, offset: p.offset }
  } else if (document.caretRangeFromPoint) {
    const r = document.caretRangeFromPoint(x, y)
    if (r) caret = { node: r.startContainer, offset: r.startOffset }
  }
  if (!caret || caret.node.nodeType !== Node.TEXT_NODE || !area.contains(caret.node)) return null
  if (caret.node.parentElement?.closest('input, textarea, button, .lookup-card, .lookup-ask')) return null
  return caret
}

/** The range from one caret to another, in document order; one character at least. */
function between(a: Caret, b: Caret): Range {
  const range = document.createRange()
  const before = a.node === b.node ? a.offset <= b.offset : !!(a.node.compareDocumentPosition(b.node) & Node.DOCUMENT_POSITION_FOLLOWING)
  const [s, e] = before ? [a, b] : [b, a]
  range.setStart(s.node, s.offset)
  range.setEnd(e.node, e.offset)
  if (range.collapsed && s.offset < (s.node.textContent?.length ?? 0)) range.setEnd(s.node, s.offset + 1)
  return range
}

/** Where the selection's handles go: the start of its first line and the end of its last, on the page. */
function handles(range: Range | null) {
  const rects = range ? [...range.getClientRects()].filter((r) => r.width > 0) : []
  if (!rects.length) return null
  const [a, b] = [rects[0], rects[rects.length - 1]]
  return {
    start: { x: a.left + window.scrollX, top: a.top + window.scrollY, height: a.height },
    end: { x: b.right + window.scrollX, top: b.top + window.scrollY, height: b.height },
  }
}
type Ends = ReturnType<typeof handles>

function picked(range: Range): Selected | null {
  const text = range.toString().replace(/\s+/g, ' ').trim()
  if (!text || !CJK.test(text) || [...text].length > MAX) return null
  const rect = range.getBoundingClientRect()
  return { text, at: { x: rect.left + rect.width / 2 + window.scrollX, top: rect.top + window.scrollY, bottom: rect.bottom + window.scrollY } }
}

/** The app's own selection on the lesson's text: drag with a mouse, or rest a finger on the text and slide it. Chinese
 *  picked out gets a "Look up …" button pointing at it; tapping it looks it up. No iOS menu covers it. */
export function SelectionLookup({ area, onLookup }: { area: RefObject<HTMLElement | null>; onLookup: (text: string, at: Anchor) => void }) {
  const [pill, setPill] = useState<Selected | null>(null)
  const [ends, setEnds] = useState<Ends>(null)
  const chosen = useRef<Range | null>(null)

  useEffect(() => {
    const el = area.current
    if (!el) return
    let from: Caret | null = null
    let range: Range | null = null
    let selecting = false
    let timer: number | undefined
    let start = { x: 0, y: 0 }

    const clear = () => {
      paint(null)
      range = null
      chosen.current = null
      setEnds(null)
      setPill(null)
    }
    const extend = (x: number, y: number) => {
      const to = caretAt(x, y, el)
      if (!from || !to) return
      range = between(from, to)
      paint(range)
      setEnds(handles(range))
    }
    const begin = (x: number, y: number) => {
      from = caretAt(x, y, el)
      if (!from) return
      selecting = true
      setPill(null)
      extend(x, y)
    }
    const down = (e: PointerEvent) => {
      if (e.button !== 0 || (e.target as Element).closest?.('.lookup-ask, .lookup-card')) return
      clear()
      unmark()
      rememberFocus()
      window.clearTimeout(timer)   // a second finger: only the last press counts
      start = { x: e.clientX, y: e.clientY }
      if (e.pointerType === 'mouse') from = caretAt(e.clientX, e.clientY, el)
      else timer = window.setTimeout(() => begin(start.x, start.y), HOLD)
    }
    const move = (e: PointerEvent) => {
      if (e.pointerType === 'mouse' && from && !selecting && Math.hypot(e.clientX - start.x, e.clientY - start.y) > 4) selecting = true
      if (selecting) extend(e.clientX, e.clientY)
      else if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > 8) window.clearTimeout(timer)   // a scroll
    }
    const up = () => {
      window.clearTimeout(timer)
      if (selecting && range) {
        const found = picked(range)
        if (!found) { paint(null); setEnds(null) }   // nothing to look up: no highlight left behind
        chosen.current = found ? range : null
        setPill(found)
      }
      selecting = false
      from = null
    }
    const hold = (e: TouchEvent) => { if (selecting) e.preventDefault() }   // the finger selects; the page stays
    const away = () => clear()   // the text moves on the page: the button would no longer point at it
    el.addEventListener('pointerdown', down)
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
    el.addEventListener('touchmove', hold, { passive: false })
    const menu = (e: Event) => { if (selecting) e.preventDefault() }
    el.addEventListener('contextmenu', menu)
    window.addEventListener('resize', away)
    return () => {
      el.removeEventListener('pointerdown', down)
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      window.removeEventListener('pointercancel', up)
      el.removeEventListener('touchmove', hold)
      el.removeEventListener('contextmenu', menu)
      window.removeEventListener('resize', away)
      window.clearTimeout(timer)
      paint(null)
      unmark()
    }
  }, [area])

  const shown = pill && ([...pill.text].length > 12 ? `${[...pill.text].slice(0, 12).join('')}…` : pill.text)
  return (
    <>
      {ends && createPortal(
        <>
          <span className="pick-handle start" aria-hidden="true" style={{ left: ends.start.x, top: ends.start.top, height: ends.start.height }} />
          <span className="pick-handle end" aria-hidden="true" style={{ left: ends.end.x, top: ends.end.top, height: ends.end.height }} />
        </>,
        document.body,
      )}
      {pill && (
        <Popover anchor={pill.at} className="lookup-ask" size={pill.text} prefer="above">
          <button
            type="button"
            data-key="L"
            aria-keyshortcuts="L"
            onClick={() => {
              onLookup(pill.text, pill.at)
              // the word stays marked, in the selection's blue without handles, while its card is open
              paint(null)
              paint(chosen.current, 'looked')
              setEnds(null)
              setPill(null)
            }}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" strokeWidth="2.2" /><path d="M16.5 16.5L21 21" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
            Look up <span className="lookup-word" lang="zh">{shown}</span> <Key k="L" />
          </button>
        </Popover>
      )}
    </>
  )
}
