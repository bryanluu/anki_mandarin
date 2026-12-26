import { describe, expect, it } from 'vitest'
import { diff } from './diff'

const marked = (pieces: { text: string; same: boolean }[]) => pieces.filter((p) => !p.same).map((p) => p.text)

describe('diff', () => {
  it("marks what's extra in yours and what's missing from the answer", () => {
    const [mine, theirs] = diff('若地铁是城市出行快的做法。', '坐地铁是城里很快的出行方式。')
    expect(mine.map((p) => p.text).join('')).toBe('若地铁是城市出行快的做法。')       // nothing lost
    expect(theirs.map((p) => p.text).join('')).toBe('坐地铁是城里很快的出行方式。')
    expect(marked(mine)).toContain('若')
    expect(marked(theirs)).toContain('坐')
  })

  it('leaves punctuation unmarked, and marks nothing when only punctuation differs', () => {
    const [mine, theirs] = diff('基本上我同意。', '基本上，我同意')
    expect(marked(mine)).toEqual([])
    expect(marked(theirs)).toEqual([])
  })

  it('finds a word that moved', () => {
    const [mine, theirs] = diff('我不适应北京的气候。', '我适应不了北京的气候。')
    expect(marked(mine)).toEqual(['不'])
    expect(marked(theirs)).toEqual(['不了'])
  })
})
