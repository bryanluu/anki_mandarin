import { useEffect, useState } from 'react'

/** m:ss */
export const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`

/** The clock's seconds, counting on from the last ones the lesson sent while it runs. The parent gives a new
 *  `key` with each, so the count starts again from them. */
export function useTicking(from: number, running: boolean) {
  const [start] = useState(() => Date.now())
  const [now, setNow] = useState(start)
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [running])
  return from + (running ? Math.floor((now - start) / 1000) : 0)
}

