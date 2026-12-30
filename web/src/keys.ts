import { useEffect } from 'react'

/** Keys for the lesson's buttons. A button takes part by carrying `data-key` (and shows it with components/Key): pressing
 *  that key, when no text box is focused, makes it look pressed for a moment and then presses it. Letters ignore
 *  case (a = A); symbols must match exactly (? is not /). Ctrl, Cmd and Alt combinations are left to the browser. */

const PRESSED_MS = 140

/** The key a button answers to, as `data-key` holds it: letters in capitals, anything else as typed. */
export function normalise(key: string): string {
  return /^[a-z]$/i.test(key) ? key.toUpperCase() : key
}

const typing = (el: EventTarget | null) =>
  el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement || (el instanceof HTMLElement && el.isContentEditable)

/** The button for a key: the first one on the page that can be pressed and is shown. */
export function buttonFor(key: string, root: ParentNode = document): HTMLButtonElement | null {
  for (const b of root.querySelectorAll<HTMLButtonElement>(`button[data-key="${CSS.escape(key)}"]`)) {
    if (!b.disabled && !b.closest('[inert]') && (b.checkVisibility?.() ?? true)) return b   // inert: behind the pause screen
  }
  return null
}

/** Make a button look pressed (it sinks and its key fills), then press it. */
export function press(button: HTMLButtonElement) {
  button.classList.add('pressed')
  setTimeout(() => {
    button.classList.remove('pressed')
    if (button.isConnected && !button.disabled) button.click()
  }, PRESSED_MS)
}

/** What a key press does: 'press' a button, 'blur' a text box (Esc), or nothing (null). */
export function handle(e: KeyboardEvent, root: ParentNode = document): 'press' | 'blur' | null {
  if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing || e.repeat) return null
  if (typing(e.target)) {
    if (e.key !== 'Escape') return null
    ;(e.target as HTMLElement).blur()
    return 'blur'
  }
  // Enter on a focused button presses that button, as browsers do; the keys only help when nothing is focused.
  if (e.key === 'Enter' && e.target instanceof HTMLButtonElement) return null
  const button = buttonFor(normalise(e.key), root)
  if (!button) return null
  e.preventDefault()
  press(button)
  return 'press'
}

/** The page's key handler, and a mark on <html> once a real keyboard is used: the key chips show on a device with a
 *  mouse or trackpad, and on a touch-only one (an iPhone, an iPad without its keyboard) only after a key is pressed. */
export function useKeys() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      document.documentElement.dataset.keyboard = 'yes'
      handle(e)
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [])
}
