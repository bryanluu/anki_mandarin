import { describe, expect, it } from 'vitest'
import { defaults, flags, load } from './settings'

describe('settings', () => {
  it('pass only what differs from the defaults', () => {
    expect(flags(defaults)).toEqual([])
    expect(flags({ ...defaults, sessionMinutes: 40, sync: false }, 'redo')).toEqual(['--regenerate', '--session-minutes', '40', '--no-sync'])
    expect(flags({ ...defaults, warmup: false, offerLimits: false, maxNew: 6 }, 'restart'))
      .toEqual(['--restart', '--max-new', '6', '--no-warmup', '--no-limits'])
  })

  it('survive a broken saved value', () => {
    expect(load({ getItem: () => '{not json' })).toEqual(defaults)
    expect(load({ getItem: () => '{"sessionMinutes": 30}' }).sessionMinutes).toBe(30)
  })
})
