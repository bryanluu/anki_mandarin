import { useEffect, useRef } from 'react'

/** Out of sight this long, a lesson pauses by itself. */
export const AWAY_MS = 60_000

/** Pause the lesson by itself once the page has been out of sight for over a minute. A hidden page's timers
 *  may never run (an iPad puts it to sleep), so coming back after longer pauses too, dated back to when the page
 *  was hidden: `onPause(ago)`, in seconds. `active`: a lesson is running and isn't paused. */
export function useAutoPause(active: boolean, onPause: (ago: number) => void) {
  const pause = useRef(onPause)
  useEffect(() => {
    pause.current = onPause
  })
  useEffect(() => {
    if (!active) return
    let hiddenAt: number | null = document.hidden ? Date.now() : null
    let timer: ReturnType<typeof setTimeout> | undefined
    const fire = () => {
      if (hiddenAt === null) return
      pause.current((Date.now() - hiddenAt) / 1000)
      hiddenAt = null
    }
    const changed = () => {
      clearTimeout(timer)
      if (document.hidden) {
        hiddenAt = Date.now()
        timer = setTimeout(fire, AWAY_MS)
      } else if (hiddenAt !== null && Date.now() - hiddenAt > AWAY_MS) {
        fire()
      } else {
        hiddenAt = null
      }
    }
    document.addEventListener('visibilitychange', changed)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', changed)
    }
  }, [active])
}
