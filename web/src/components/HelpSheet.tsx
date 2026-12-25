interface Props {
  lines: string[] | null
  onClose: () => void
}

const KEYS: [string, string][] = [
  ['Enter', 'submit; on an empty box, the question\'s Enter answer (skip, continue…)'],
  ['A–D', 'type the letter, or tap a choice'],
  ['?', 'show or hide the pinyin'],
  ['!', 'flag a bad item (not counted)'],
  ['??question', 'ask the tutor, from the answer box'],
  ['a word in Chinese', 'look it up (at a choice or a pause)'],
  [':ignore', "don't count this part's time"],
  [':q', 'stop; your place is saved'],
  ['Tab', 'move between buttons; Space or Enter presses one'],
]

/** How to answer. With `lines`, the lesson's own help page (:help) is shown below. */
export function HelpSheet({ lines, onClose }: Props) {
  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label="Help" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2>❔ Help</h2>
          <button className="icon" onClick={onClose} aria-label="Close the help" autoFocus>✕</button>
        </header>
        <dl className="keys-list">
          {KEYS.map(([key, what]) => (
            <div key={key}>
              <dt><kbd>{key}</kbd></dt>
              <dd>{what}</dd>
            </div>
          ))}
        </dl>
        {lines && <pre className="help-lines">{lines.join('\n')}</pre>}
      </div>
    </div>
  )
}
