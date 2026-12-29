/** The app's own marks on the lesson text (CSS custom highlights): `pick` while selecting, `looked` for the word
 *  whose look-up card is open. */
const highlights = () => (globalThis as { CSS?: { highlights?: Map<string, unknown> } }).CSS?.highlights
const Highlight = (globalThis as { Highlight?: new (r: Range) => unknown }).Highlight

/** Show `range` as the selection (the browser's own selection, with its iOS menu, is off on lesson text). */
export function paint(range: Range | null, name = 'pick') {
  const all = highlights()
  if (!all || !Highlight) return
  if (range) all.set(name, new Highlight(range))
  else all.delete(name)
}

/** The looked-up text stops being marked: its card was closed, or something else is selected. */
export function unmark() {
  paint(null, 'looked')
}

/** Where the focus was when a selection began (an answer box, a button), to go back to when its card closes. */
let before: HTMLElement | null = null

export function rememberFocus() {
  const el = document.activeElement
  before = el instanceof HTMLElement && el !== document.body ? el : null
}

/** Back to where the focus was before the selection, if it's still there to take it; else `fallback`. */
export function restoreFocus(fallback: () => void) {
  const el = before
  before = null
  if (el?.isConnected && !(el as HTMLButtonElement).disabled && el.checkVisibility?.() !== false) el.focus()
  else fallback()
}
