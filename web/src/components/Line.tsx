import type { Line as LineEntry } from '../lesson'

/** One lesson line. Each span's style becomes a CSS class (s-who0, s-pinyin, s-blank...), so the
 *  app's colours are kept, and the browser's own text tools (select, copy, translate) work on it. */
export function Line({ line }: { line: LineEntry }) {
  if (line.spans.length === 0 || line.spans.every(([, t]) => !t.trim())) return <div className="line blank-line" />
  return (
    <div className="line">
      {line.spans.map(([style, text], i) =>
        style ? (
          <span key={i} className={`s-${style}`}>
            {text}
          </span>
        ) : (
          text
        ),
      )}
    </div>
  )
}
