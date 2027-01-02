import { useEffect, useRef } from 'react'

/** How often, at most, a tap or key tells the lesson you're there. The sleep timer warns after 8 minutes. */
export const PRESENCE_EVERY = 30_000

/** Any tap, click or key on the lesson page tells its sleep timer you're there (`onHere`), as an answer does:
 *  turning word pages, opening a look-up or tapping an example happen only on the page, so the lesson would
 *  otherwise not hear of them. At most once every PRESENCE_EVERY ms, counted from when the lesson is shown, but at
 *  once while "Still there?" shows (`notice`), which it then takes away. Taps on that banner are its own
 *  buttons' business. `active`: a lesson is running and isn't paused. */
export function usePresence(active: boolean, notice: boolean, onHere: () => void) {
  const report = useRef(onHere)
  const showing = useRef(notice)
  useEffect(() => {
    report.current = onHere
    showing.current = notice
  })
  useEffect(() => {
    if (!active) return
    let sent = Date.now()
    const seen = (event: Event) => {
      if (event.target instanceof Element && event.target.closest('.banner.notice')) return
      const now = Date.now()
      if (!showing.current && now - sent < PRESENCE_EVERY) return
      sent = now
      showing.current = false   // one is enough until the next notice
      report.current()
    }
    addEventListener('pointerdown', seen, true)
    addEventListener('keydown', seen, true)
    return () => {
      removeEventListener('pointerdown', seen, true)
      removeEventListener('keydown', seen, true)
    }
  }, [active])
}
