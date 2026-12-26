import { useRef, useState } from 'react'
import type { Span } from '../protocol'
import { Spans } from './Line'

interface Props {
  /** The pieces, styled, in their shuffled order: piece n is pieces[n - 1]. */
  pieces: Span[][]
  /** The order so far, as piece numbers. */
  placed: number[]
  onChange: (placed: number[]) => void
}

interface Drag {
  n: number
  from: 'pool' | 'row'
  x: number
  y: number
  moved: boolean
}

/** Pieces to put in order, by tapping or dragging. A tap moves a piece to the end of the sentence, or back.
 *  A drag drops it before the piece it lands on, or swaps two placed pieces; dropped on the pool, it goes back. */
export function Tiles({ pieces, placed, onChange }: Props) {
  const drag = useRef<Drag | null>(null)
  const [dragging, setDragging] = useState<number | null>(null)
  const dragged = useRef(false) // a drag ends in a click on the same button: that click isn't a tap

  const tap = (n: number) => onChange(placed.includes(n) ? placed.filter((p) => p !== n) : [...placed, n])

  const drop = (n: number, from: 'pool' | 'row', at: number | null) => {
    const without = placed.filter((p) => p !== n)
    if (at === null) return onChange([...without, n]) // on the sentence, past its pieces: last
    const onto = placed[at]
    if (onto === n) return
    if (from === 'row') {
      // two placed pieces swap places
      return onChange(placed.map((p) => (p === n ? onto : p === onto ? n : p)))
    }
    without.splice(without.indexOf(onto), 0, n)
    onChange(without)
  }

  const handlers = (n: number, from: 'pool' | 'row') => ({
    onPointerDown: (e: React.PointerEvent<HTMLButtonElement>) => {
      if (e.button !== 0) return
      e.currentTarget.setPointerCapture?.(e.pointerId)   // not in every browser (nor jsdom)
      drag.current = { n, from, x: e.clientX, y: e.clientY, moved: false }
    },
    onPointerMove: (e: React.PointerEvent<HTMLButtonElement>) => {
      const d = drag.current
      if (!d || d.n !== n) return
      const dx = e.clientX - d.x
      const dy = e.clientY - d.y
      if (!d.moved && Math.hypot(dx, dy) < 8) return // a tap that wobbles is still a tap
      d.moved = true
      setDragging(n)
      e.currentTarget.style.transform = `translate(${dx}px, ${dy}px)`
    },
    onPointerUp: (e: React.PointerEvent<HTMLButtonElement>) => {
      const d = drag.current
      drag.current = null
      e.currentTarget.style.transform = ''
      setDragging(null)
      if (!d?.moved) return
      dragged.current = true
      // The dragged tile lets the pointer through (pointer-events: none), so this finds what it's over.
      const under = document.elementFromPoint(e.clientX, e.clientY)
      const tile = under?.closest<HTMLElement>('[data-at]')
      if (tile) drop(n, from, Number(tile.dataset.at))
      else if (under?.closest('.tile-row')) drop(n, from, null)
      else if (under?.closest('.tile-pool') && from === 'row') onChange(placed.filter((p) => p !== n))
    },
    onPointerCancel: (e: React.PointerEvent<HTMLButtonElement>) => {
      drag.current = null
      e.currentTarget.style.transform = ''
      setDragging(null)
    },
    onClick: () => {
      if (dragged.current) dragged.current = false
      else tap(n)
    },
  })

  const tile = (n: number, from: 'pool' | 'row', at?: number) => (
    <button key={n} type="button" lang="zh" className={`tile${dragging === n ? ' dragging' : ''}`} data-at={at}
      aria-label={`${n}: ${pieces[n - 1].map(([, t]) => t).join('')}`} {...handlers(n, from)}>
      <Spans spans={pieces[n - 1]} />
    </button>
  )

  return (
    <div className="tiles">
      <div className="tile-row" role="group" aria-label="Your sentence: tap a piece to take it back, or drag to move it">
        {placed.length === 0 && <span className="tile-hint">Tap or drag the pieces here, in order</span>}
        {placed.map((n, i) => tile(n, 'row', i))}
      </div>
      <div className="tile-pool" role="group" aria-label="Pieces: tap one to add it">
        {pieces.map((_, i) => (placed.includes(i + 1) ? null : tile(i + 1, 'pool')))}
      </div>
    </div>
  )
}
