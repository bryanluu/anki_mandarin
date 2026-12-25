import { describe, expect, it } from 'vitest'
import { bag, empty, pressable, reduce, type Action, type Question } from './lesson'

const run = (...events: Action[]) => events.reduce(reduce, empty)
const prompt = (id: number, extra = {}): Action => ({
  type: 'prompt', id, section: 'reading', text: 'Which one?', choices: ['A', 'B'],
  actions: [['A-D', 'choose'], ['Enter', 'skip'], [':q', 'stop']],
  buttons: [{ label: 'choose', send: 'A-D', key: 'A-D' }, { label: 'skip', send: '', key: 'Enter' }, { label: '⏹ stop', send: ':q', key: ':q' }],
  ...extra,
})

describe('reduce', () => {
  it('files lines under their section and keeps passed sections', () => {
    const state = run({ type: 'started' }, { type: 'section', key: 'reading' },
      { type: 'line', section: 'reading', spans: [['', '你好']] }, { type: 'section', key: 'practice' },
      { type: 'line', section: 'practice', spans: [['', '再见']] })
    expect(state.section).toBe('practice')
    expect(state.entries.reading).toHaveLength(1)
    expect(state.entries.practice).toHaveLength(1)
  })

  it('asks a question with only pressable keys as buttons, and settles it when answered', () => {
    let state = run({ type: 'started' }, prompt(1))
    const asked = state.asking as Question
    expect(asked.buttons.map((b) => b.send)).toEqual(['', ':q'])
    expect(asked.hints).toEqual([['A-D', 'choose']])
    state = reduce(state, { type: 'answered', id: 1, text: 'B' })
    expect(state.asking).toBeNull()
    expect(state.entries.reading[0]).toMatchObject({ kind: 'question', answer: 'B' })
  })

  it('replaces "thinking" with the tutor\'s answer', () => {
    const state = run({ type: 'tutor', question: '和?', answer: null }, { type: 'tutor', question: '和?', answer: 'and' })
    expect(state.tutor).toEqual([{ question: '和?', answer: 'and' }])
  })

  it('starts afresh on reset and on a new lesson, keeping the tutor chat for a new lesson', () => {
    const before = run({ type: 'tutor', question: 'q', answer: 'a' }, { type: 'line', section: 'intro', spans: [] })
    expect(reduce(before, { type: 'started' }).entries).toEqual({})
    expect(reduce(before, { type: 'started' }).tutor).toHaveLength(1)
    expect(reduce(before, { type: 'reset' })).toEqual(empty)
  })

  it('clears the question and notices at the end', () => {
    const state = run({ type: 'started' }, prompt(2), { type: 'notice', text: '⏰' }, { type: 'ended', text: '🏁', slept: false })
    expect(state).toMatchObject({ asking: null, notice: null, ended: { text: '🏁', slept: false } })
  })
})

describe('helpers', () => {
  it('tells keys to press from patterns to type', () => {
    const b = (send: string) => ({ send, key: send, label: '' })
    expect(['', 'y', '?', '!', ':q', ':ignore'].every((s) => pressable(b(s)))).toBe(true)
    expect(['A-D', '1 3', 'word', '??question'].some((s) => pressable(b(s)))).toBe(false)
  })

  it('reads a word bag line', () => {
    expect(bag({ kind: 'line', spans: [['quiet', '   🎒 认为 · 觉得 · 以为']] })).toEqual(['认为', '觉得', '以为'])
    expect(bag({ kind: 'line', spans: [['', '你好']] })).toBeNull()
  })
})
