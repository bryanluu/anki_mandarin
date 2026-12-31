interface Props {
  onClose: () => void
}

/** The keys, as the buttons show them. The typed commands (:q, :ignore, :help) are buttons on the page now. */
const KEYS: [string[], string][] = [
  [['Enter'], 'Go on: Next, Go on, Continue. In a text box, send the answer'],
  [['A', 'D'], 'Choose an option'],
  [['O'], 'It’s already correct'],
  [['S'], 'Skip the question'],
  [['P'], 'Show or hide the pinyin'],
  [['!'], 'Flag a bad question (not counted)'],
  [['L'], 'Look up the selected Chinese'],
  [['T'], 'Open the tutor'],
  [['Esc'], 'Close a card or the tutor; leave a text box'],
  [['?'], 'This list'],
]

/** The keys sheet (❔ or ?). */
export function HelpSheet({ onClose }: Props) {
  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label="Keys" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2>Keys</h2>
          <button className="icon" onClick={onClose} aria-label="Close the keys" autoFocus>✕</button>
        </header>
        <dl className="keys-list">
          {KEYS.map(([keys, what]) => (
            <div key={keys.join()}>
              <dt>{keys.map((k, i) => <span key={k}>{i > 0 && '–'}<kbd className="key shown">{k === 'Enter' ? '↩' : k}</kbd></span>)}</dt>
              <dd>{what}</dd>
            </div>
          ))}
        </dl>
        <p className="keys-note">Letters work only when no text box is focused, so typing an answer never sets one off.
          Upper or lower case both work. The keys show on the buttons once a keyboard is used.</p>
      </div>
    </div>
  )
}
