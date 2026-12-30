/** A button's key, shown at its end (hidden on touch-only devices, see App.css). */
export function Key({ k }: { k: string }) {
  return <kbd className="key" aria-hidden="true">{k === 'Enter' ? '↩' : k}</kbd>
}
