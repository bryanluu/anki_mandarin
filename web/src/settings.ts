// Settings live in the browser (localStorage) and become ai_lesson.py flags when a lesson starts.
// Nothing new is stored on the computer.

export interface Settings {
  sessionMinutes: number
  maxNew: number
  warmup: boolean
  sync: boolean
  offerLimits: boolean
  theme: 'system' | 'light' | 'dark'
}

export const defaults: Settings = { sessionMinutes: 55, maxNew: 8, warmup: true, sync: true, offerLimits: true, theme: 'system' }

const KEY = 'anki-mandarin-settings'

export function load(storage: Pick<Storage, 'getItem'> = localStorage): Settings {
  try {
    return { ...defaults, ...JSON.parse(storage.getItem(KEY) ?? '{}') }
  } catch {
    return defaults
  }
}

export function save(settings: Settings, storage: Pick<Storage, 'setItem'> = localStorage) {
  storage.setItem(KEY, JSON.stringify(settings))
}

export type Start = 'continue' | 'restart' | 'redo'

/** The flags for a lesson: only those that differ from ai_lesson.py's own defaults. */
export function flags(settings: Settings, start: Start = 'continue'): string[] {
  const out: string[] = []
  if (start === 'restart') out.push('--restart')
  if (start === 'redo') out.push('--regenerate')
  if (settings.sessionMinutes !== defaults.sessionMinutes) out.push('--session-minutes', String(settings.sessionMinutes))
  if (settings.maxNew !== defaults.maxNew) out.push('--max-new', String(settings.maxNew))
  if (!settings.warmup) out.push('--no-warmup')
  if (!settings.sync) out.push('--no-sync')
  if (!settings.offerLimits) out.push('--no-limits')
  return out
}
