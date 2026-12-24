// The page can be installed (Add to Home Screen): the manifest, the page's head and the icon files agree.
// Vite reads the files at test time: ?raw gives a file's text, ?inline a data: URL of its bytes. That
// needs no Node types in the app's TypeScript settings.
import { describe, expect, it } from 'vitest'
import head from '../index.html?raw'
import manifestText from '../public/manifest.webmanifest?raw'
import icon180 from '../public/icons/icon-180.png?inline'
import icon192 from '../public/icons/icon-192.png?inline'
import icon512 from '../public/icons/icon-512.png?inline'

const manifest = JSON.parse(manifestText)
const icons: Record<string, string> = { 'icons/icon-180.png': icon180, 'icons/icon-192.png': icon192, 'icons/icon-512.png': icon512 }

/** A PNG's width and height, from its header: big-endian numbers at bytes 16 and 20. */
function pngSize(path: string): string {
  const bytes = Uint8Array.from(atob(icons[path].split(',')[1]), (c) => c.charCodeAt(0))
  const view = new DataView(bytes.buffer)
  return `${view.getUint32(16)}x${view.getUint32(20)}`
}

describe('installing the app', () => {
  it('is Anki Mandarin, with the short label AM Trainer under its Home Screen icon', () => {
    expect(manifest.name).toBe('Anki Mandarin')
    expect(head).toContain('<title>Anki Mandarin</title>')
    expect(manifest.short_name).toBe('AM Trainer')
    expect(head).toContain('name="apple-mobile-web-app-title" content="AM Trainer"')
    expect(manifest.short_name.length).toBeLessThanOrEqual(12) // longer labels are cut off ("Anki Mandar…")
  })

  it('has icons of the sizes it says, at paths that work under any base', () => {
    for (const icon of manifest.icons) {
      expect(icon.src.startsWith('/')).toBe(false) // relative to the manifest: /anki_mandarin/ on Pages, / at home
      expect(pngSize(icon.src)).toBe(icon.sizes)
    }
    expect(pngSize('icons/icon-180.png')).toBe('180x180') // iOS's Home Screen size
    expect(head).toContain('rel="apple-touch-icon" href="/icons/icon-180.png"')
  })

  it('opens full screen from the Home Screen', () => {
    expect(manifest.display).toBe('standalone')
    expect(manifest.start_url).toBe('./')
    expect(head).toContain('rel="manifest" href="/manifest.webmanifest"')
  })
})
