import { useEffect, useState } from 'react'

/** Seconds since this appeared (plus `from`), counting up once a second, like the terminal app's
 * "Checking your answer... 3 s". Nothing until `after` seconds, so a quick wait shows no number.
 * The parent gives it a new `key` when a new wait begins, which starts the count again. */
export function Elapsed({ from = 0, after = 2 }: { from?: number; after?: number }) {
  // The start time is read once (useState's initializer), and the clock only in the timer: a render
  // reads no clock itself, so it gives the same result for the same state.
  const [start] = useState(() => Date.now())
  const [now, setNow] = useState(start)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = from + Math.floor((now - start) / 1000)
  return seconds >= after ? <span className="elapsed"> {seconds} s</span> : null
}
