import { useEffect, useRef } from 'react'

/** Pause the lesson by itself as soon as the page is hidden (another app, the screen locked). The pause goes
 *  out at once: a hidden iPad page may not run again until it's back, and the message may be lost as it goes
 *  to sleep. So if the lesson still isn't paused on return, it's sent again, dated back to when the page was
 *  hidden: `onPause(ago)`, in seconds. `active`: a lesson is running, isn't paused, and may pause. A page that
 *  is already hidden when it becomes active (resumed from another device) leaves it be. */
export function useAutoPause(active: boolean, onPause: (ago: number) => void) {
  const pause = useRef(onPause)
  useEffect(() => {
    pause.current = onPause
  })
  useEffect(() => {
    if (!active) return
    let hiddenAt: number | null = null
    const changed = () => {
      if (document.hidden) {
        hiddenAt = Date.now()
        pause.current(0)
      } else if (hiddenAt !== null) {
        pause.current((Date.now() - hiddenAt) / 1000)   // still not paused: the first one was lost
        hiddenAt = null
      }
    }
    document.addEventListener('visibilitychange', changed)
    return () => document.removeEventListener('visibilitychange', changed)
  }, [active])
}
