import { afterEach, describe, expect, it, vi } from 'vitest'
import { handle, normalise } from './keys'

/** Buttons with keys, as the lesson draws them, and a text box. */
function page() {
  document.body.innerHTML = `
    <button data-key="B" id="b">B</button>
    <button data-key="S" id="s" disabled>Skip</button>
    <button data-key="!" id="flag">Bad item</button>
    <button data-key="Enter" id="next">Next</button>
    <input id="box">`
  const clicked: string[] = []
  document.querySelectorAll('button').forEach((b) => b.addEventListener('click', () => clicked.push(b.id)))
  return clicked
}
const key = (key: string, target: EventTarget = document.body, extra: KeyboardEventInit = {}) => {
  const e = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...extra })
  Object.defineProperty(e, 'target', { value: target })
  return e
}

describe('keys', () => {
  afterEach(() => vi.useRealTimers())

  it('reads letters in either case and symbols exactly', () => {
    expect(normalise('b')).toBe('B')
    expect(normalise('B')).toBe('B')
    expect(normalise('?')).toBe('?')
    expect(normalise('Enter')).toBe('Enter')
  })

  it('presses the button after showing it pressed', () => {
    vi.useFakeTimers()
    const clicked = page()
    expect(handle(key('b'))).toBe('press')
    expect(document.getElementById('b')!.classList.contains('pressed')).toBe(true)
    expect(clicked).toEqual([])
    vi.runAllTimers()
    expect(clicked).toEqual(['b'])
    expect(document.getElementById('b')!.classList.contains('pressed')).toBe(false)
  })

  it('leaves alone typing, modifiers, disabled buttons and keys no button has', () => {
    page()
    const box = document.getElementById('box')!
    expect(handle(key('b', box))).toBeNull()                    // typing an answer
    expect(handle(key('b', document.body, { metaKey: true }))).toBeNull()
    expect(handle(key('b', document.body, { ctrlKey: true }))).toBeNull()
    expect(handle(key('s'))).toBeNull()                         // Skip is disabled
    expect(handle(key('1'))).toBeNull()                         // shift+1 is !, 1 is not
    expect(handle(key('!'))).toBe('press')
  })

  it('Enter goes on when nothing is focused, and is the browser\'s on a focused button', () => {
    page()
    expect(handle(key('Enter'))).toBe('press')
    expect(handle(key('Enter', document.getElementById('b')!))).toBeNull()
  })

  it('Esc leaves a text box', () => {
    page()
    const box = document.getElementById('box') as HTMLInputElement
    box.focus()
    expect(handle(key('Escape', box))).toBe('blur')
    expect(document.activeElement).not.toBe(box)
  })
})
