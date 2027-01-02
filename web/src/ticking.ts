import { useEffect, useState } from 'react'

/** m:ss */
export const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`

/** Where a clock counts from: `seconds` as the server sent them at `at` (its Unix seconds), and the server's
 *  clock minus this device's (`skew`, seconds). Without `at` (an older server), it counts from when it's first drawn. */
export interface Count {
  seconds: number
  running: boolean
  at?: number
  skew?: number
  /** Stand still where it is, though the lesson's clock runs: the page can't reach the server. */
  held?: boolean
}

/** The clock's seconds, counting on from the last ones the lesson sent while it runs. Counting from the server's
 *  time, a page that was asleep or has reconnected shows the real time at once. */
export function useTicking({ seconds, running, at, skew = 0, held = false }: Count) {
  const [drawn] = useState(() => Date.now() / 1000 + skew)   // the server's time when first drawn
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!running || held) return
    // Read the time again straight away too: after standing still, or new times from the server, the last
    // reading is old.
    const tick = () => setNow(Date.now())
    const first = setTimeout(tick, 0)
    const timer = setInterval(tick, 1000)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [running, held, at, skew])
  return seconds + (running ? Math.max(0, Math.floor(now / 1000 + skew - (at ?? drawn))) : 0)
}
