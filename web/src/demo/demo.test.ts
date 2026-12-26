import { describe, expect, it } from 'vitest'
import type { ServerEvent } from '../protocol'
import { check, demo, normalise, ordered, type Recorded } from './demo'

const line = (text: string): Recorded => ({ type: 'line', section: 'practice', spans: [['', text]] })
const prompt = (id: number, extra: Partial<Recorded> = {}): Recorded =>
  ({ type: 'prompt', id, section: 'practice', text: 'Q', actions: [], buttons: [], choices: [], ...extra }) as Recorded

describe('checking answers', () => {
  it('ignores spaces and the closing punctuation', () => {
    expect(normalise('我个人 觉得。')).toBe('我个人觉得')
    expect(check('我个人觉得这个计划很好', '我个人觉得这个计划很好。')).toBe('right')
    expect(check('a', 'A')).toBe('right')
    expect(check('', '手指')).toBe('skipped')
    expect(check('手', '手指')).toBe('wrong')
  })

  it('reads a rearrangement given as numbers', () => {
    const before = [line('     1. 喜欢'), line('     2. 我'), line('     3. 不')]
    expect(ordered('2 3 1', before)).toBe('我不喜欢')
    expect(check('2 3 1', '我不喜欢。', before)).toBe('right')
    expect(ordered('2 9', before)).toBeNull()
  })
})

describe('the demo backend', () => {
  const events: Recorded[] = [
    { type: 'section', key: 'practice' },
    prompt(7, { expected: '手指', skipped: 2 }),
    line('   ⏭️ Skipped. Answer: 手指'),
    prompt(8, { expected: '个人', skipped: 4 }),
    line('   ⏭️ Skipped. Answer: 个人'),
    { ...line('🎯 Result: 0/2 correct'), result: true } as Recorded,
    { ...line('   ❌ Fill in the blank: 0/2'), result: true } as Recorded,
    { ...line('⏱️ The lesson took 0 min'), drop: true },
    line('done'),
  ]
  ;(events[2] as Recorded).feedback = true
  ;(events[4] as Recorded).feedback = true

  it('replays to each question, judges the answer and keeps its own score', async () => {
    const backend = demo(events)
    const seen: ServerEvent[] = []
    backend.connect((e) => seen.push(e), () => {}, () => {})
    await backend.start([])
    const first = seen.at(-1) as Extract<ServerEvent, { type: 'prompt' }>
    expect(first.type).toBe('prompt')
    expect('expected' in first).toBe(false)                         // the answer isn't sent to the page
    backend.send({ type: 'answer', id: first.id, text: '?' })        // not in the demo: asked again
    const again = seen.at(-1) as Extract<ServerEvent, { type: 'prompt' }>
    expect(again.id).toBe(first.id + 1)
    backend.send({ type: 'answer', id: again.id, text: '手指' })
    backend.send({ type: 'answer', id: again.id + 1, text: '' })     // skipped: the recorded line
    const texts = seen.filter((e) => e.type === 'line').map((e) => (e as { spans: [string, string][] }).spans.map(([, t]) => t).join(''))
    expect(texts).toContain('   ✅ Correct.')
    expect(texts).toContain('   ⏭️ Skipped. Answer: 个人')
    expect(texts).toContain('🎯 Result: 1/2 correct')
    expect(texts).not.toContain('🎯 Result: 0/2 correct')
    expect(texts).not.toContain('   ❌ Fill in the blank: 0/2')
    expect(texts).not.toContain('⏱️ The lesson took 0 min')
    expect(seen.at(-1)?.type).toBe('ended')
  })

  it("sends its own result in place of the recording's, for the page to draw", async () => {
    const recordedResult = { type: 'result', section: 'practice', verdict: 'skipped', how: 'skipped', yours: '', answer: '手指',
      better: '', reason: '', why: '', clean: false, claimed_clean: false } as Recorded
    const withResults: Recorded[] = [
      { type: 'section', key: 'practice' },
      prompt(7, { expected: '手指', skipped: 3 }),
      recordedResult,
      { ...line('   ⏭️ Skipped. Answer: 手指'), feedback: true },
      line('done'),
    ]
    const backend = demo(withResults)
    const seen: ServerEvent[] = []
    backend.connect((e) => seen.push(e), () => {}, () => {})
    await backend.start([])
    const asked = seen.at(-1) as Extract<ServerEvent, { type: 'prompt' }>
    backend.send({ type: 'answer', id: asked.id, text: '手' })
    const results = seen.filter((e) => e.type === 'result')
    expect(results).toHaveLength(1)                                          // the recorded one isn't replayed
    expect(results[0]).toMatchObject({ verdict: 'bad', how: 'exact', yours: '手', answer: '手指' })
    expect((results[0] as { reason: string }).reason).toMatch(/only accepts the expected answer/)
  })

  it('stops on :q and plays the real recording to the end', async () => {
    const backend = demo()
    const seen: ServerEvent[] = []
    backend.connect((e) => seen.push(e), () => {}, () => {})
    await backend.start([])
    for (let i = 0; i < 100 && seen.at(-1)?.type === 'prompt'; i++) {
      backend.send({ type: 'answer', id: (seen.at(-1) as { id: number }).id, text: '' })
    }
    expect(seen.at(-1)).toMatchObject({ type: 'ended' })
    expect(seen.filter((e) => e.type === 'section').map((e) => (e as { key: string }).key)).toContain('grammar')
  })
})
