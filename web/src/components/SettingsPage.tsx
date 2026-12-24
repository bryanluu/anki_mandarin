import { flags, type Settings } from '../settings'

interface Props {
  settings: Settings
  onChange: (settings: Settings) => void
}

/** Settings are kept in this browser and become ai_lesson.py flags when a lesson starts. */
export function SettingsPage({ settings, onChange }: Props) {
  const set = <K extends keyof Settings>(key: K, value: Settings[K]) => onChange({ ...settings, [key]: value })
  const passed = flags(settings)
  return (
    <form className="settings" onSubmit={(e) => e.preventDefault()}>
      <h1>Settings</h1>
      <label>
        Session length
        <input type="number" min={20} max={120} step={5} value={settings.sessionMinutes}
          onChange={(e) => set('sessionMinutes', Number(e.target.value) || 55)} />
        <span className="quiet">minutes; the Anki review gets what the lesson leaves</span>
      </label>
      <label>
        New words at most
        <input type="number" min={1} max={20} value={settings.maxNew} onChange={(e) => set('maxNew', Number(e.target.value) || 8)} />
      </label>
      <label className="check">
        <input type="checkbox" checked={settings.warmup} onChange={(e) => set('warmup', e.target.checked)} />
        Warm-up of items missed in earlier lessons
      </label>
      <label className="check">
        <input type="checkbox" checked={settings.offerLimits} onChange={(e) => set('offerLimits', e.target.checked)} />
        Offer to set the deck's daily limits
      </label>
      <label className="check">
        <input type="checkbox" checked={settings.sync} onChange={(e) => set('sync', e.target.checked)} />
        Sync with AnkiWeb after adding the cards
      </label>
      <fieldset>
        <legend>Theme</legend>
        {(['system', 'light', 'dark'] as const).map((theme) => (
          <label key={theme} className="check">
            <input type="radio" name="theme" checked={settings.theme === theme} onChange={() => set('theme', theme)} />
            {theme === 'system' ? 'Like this device' : theme[0].toUpperCase() + theme.slice(1)}
          </label>
        ))}
      </fieldset>
      <p className="quiet">
        Flags for the next lesson: <code>{passed.length ? passed.join(' ') : 'none (the defaults)'}</code>
      </p>
    </form>
  )
}
