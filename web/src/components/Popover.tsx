import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

/** Where some text is on the page (not the window), so a popover can sit by it and scroll with it. */
export interface Anchor {
  x: number
  top: number
  bottom: number
}

const GAP = 10
const EDGE = 8

interface Props {
  /** The text it points at; with none it sits near the top of the window, without an arrow. */
  anchor: Anchor | null
  className: string
  /** Anything that can change its size (it is measured again when this changes). */
  size?: unknown
  label?: string
  role?: string
  /** 'above' puts it over the text when there's room (the look-up button, so it never hides what's selected). */
  prefer?: 'above' | 'below'
  children: ReactNode
}

/** A box by some text, with an arrow pointing at it: under the text, or above it if there's no room below,
 *  within the window's width. Shared by the look-up button and the look-up card. */
export function Popover({ anchor, className, size, label, role, prefer = 'below', children }: Props) {
  const box = useRef<HTMLElement>(null)
  const [place, setPlace] = useState<{ left: number; top: number; arrow: number; above: boolean } | null>(null)

  // Measured after each render that can change its size, before the browser paints.
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const width = el.offsetWidth
    const height = el.offsetHeight
    const view = document.documentElement.clientWidth
    const at = anchor ?? { x: window.scrollX + view / 2, top: window.scrollY + 64, bottom: window.scrollY + 64 }
    const left = Math.max(EDGE, Math.min(view - width - EDGE, at.x - width / 2))
    const roomBelow = window.scrollY + window.innerHeight - at.bottom
    const roomAbove = at.top - window.scrollY > height + GAP + EDGE
    const above = !!anchor && (prefer === 'above' ? roomAbove : roomBelow < height + GAP + EDGE && roomAbove)
    setPlace({ left, top: above ? at.top - GAP - height : at.bottom + GAP, arrow: anchor ? at.x - left : -1, above })
  }, [anchor, size, prefer])

  return createPortal(
    <aside ref={box} className={`popover ${className}${place?.above ? ' above' : ''}`} role={role} aria-label={label}
      style={place ? { left: place.left, top: place.top } : { visibility: 'hidden' }}>
      {place && place.arrow >= 0 && <span className="popover-arrow" style={{ left: place.arrow }} aria-hidden="true" />}
      {children}
    </aside>,
    document.body,
  )
}
