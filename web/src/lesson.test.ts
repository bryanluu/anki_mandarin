import { describe, expect, it } from 'vitest'
import { afterKey, bag, empty, itemPages, pages, pauseLabel, pressable, reduce, type Action, type Question } from './lesson'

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

  it('keeps the learn-time clock, the last dictation check and the part a line belongs to', () => {
    let state = run({ type: 'clock', total: 600, key: 'reading', seconds: 30, running: true })
    expect(state.clock).toEqual({ total: 600, key: 'reading', seconds: 30, running: true, version: 1 })
    state = reduce(state, { type: 'clock', total: 630, key: null, seconds: 0, running: false })
    expect(state.clock).toMatchObject({ running: false, version: 2 })
    state = reduce(state, { type: 'dictation', text: '这个路很款', slips: [{ at: 4, typed: '款', choices: [['宽', 'kuān']] }] })
    expect(state.dictation?.slips[0].typed).toBe('款')
    state = reduce(state, { type: 'line', section: 'practice', spans: [['', '   ❌ Answer']], part: 'result' })
    expect(state.entries.practice[0]).toMatchObject({ kind: 'line', part: 'result' })
    expect(reduce({ ...state, clock: { ...state.clock!, running: true } }, { type: 'ended', text: '', slept: false }).clock?.running).toBe(false)
  })

  it('replaces "thinking" with the tutor\'s answer', () => {
    const state = run({ type: 'tutor', question: '和?', answer: null }, { type: 'tutor', question: '和?', answer: 'and' })
    expect(state.tutor).toEqual([{ question: '和?', answer: 'and' }])
  })

  it('starts afresh on a new lesson, keeping the tutor chat', () => {
    const before = run({ type: 'tutor', question: 'q', answer: 'a' }, { type: 'line', section: 'intro', spans: [] })
    expect(reduce(before, { type: 'started' }).entries).toEqual({})
    expect(reduce(before, { type: 'started' }).tutor).toHaveLength(1)
  })

  it('rebuilds a replayed lesson on the side and swaps it in whole at replayed, the look-up keeping its number', () => {
    const lesson: Action[] = [{ type: 'started' }, { type: 'section', key: 'reading' },
      { type: 'line', section: 'reading', spans: [['', '你好']] }, { type: 'lookup', text: '出行', result: null },
      { type: 'lookup', text: '出行', result: { kind: 'none', text: '出行', note: '' } }]
    const before = run(...lesson)
    let state = reduce(before, { type: 'reset' })
    expect({ ...state, replay: null }).toEqual(before)                                   // the old lesson still shows
    for (const e of lesson) {
      state = reduce(state, e)
      expect(state.started).toBe(true)
      expect(state.entries).toEqual(before.entries)
    }
    state = reduce(state, { type: 'replayed', now: 1_000_100, received: 1_000_000_000 })
    expect(state.replay).toBeNull()
    expect(state.lookup).toEqual(before.lookup)
    expect(state.skew).toBe(100)                                                         // the server is 100 s ahead
    expect(reduce(empty, { type: 'replayed', now: 5, received: 5000 })).toEqual(empty)   // nothing to swap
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

  it('keeps the latest progress of the writing, counting the updates, until a new lesson', () => {
    const job = { key: 'reading', emoji: '📖', title: 'Reading', state: 'writing' as const, done: 1, steps: 3, seconds: 4, problems: [] }
    const state = run({ type: 'started' }, { type: 'material', done: 1, total: 9, jobs: [job] },
      { type: 'material', done: 2, total: 9, jobs: [{ ...job, done: 2 }] })
    expect(state.material).toMatchObject({ done: 2, total: 9, version: 2 })
    expect(reduce(state, { type: 'started' }).material).toBeNull()
  })

  it('knows an answer is being checked: a graded question, really answered, until the next question', () => {
    const graded = prompt(1, { buttons: [{ label: 'skip', send: '', key: 'Enter' }, { label: 'bad item', send: '!', key: '!' }] })
    expect(run(graded, { type: 'answered', id: 1, text: '因为他想去' }).checking).toBe(true)
    expect(run(graded, { type: 'answered', id: 1, text: '' }).checking).toBe(false)          // skipped
    expect(run(graded, { type: 'answered', id: 1, text: '?' }).checking).toBe(false)         // pinyin, not an answer
    expect(run(prompt(2), { type: 'answered', id: 2, text: 'A' }).checking).toBe(false)      // a "Press Enter" kind
    expect(run(graded, { type: 'answered', id: 1, text: 'x' }, prompt(3)).checking).toBe(false)
  })

  it('colours an answer by the verdict that comes back for it, as the terminal app does', () => {
    const line = (text: string): Action => ({ type: 'line', section: 'reading', spans: [['', text]] })
    const answer = (id: number, text: string): Action => ({ type: 'answered', id, text })
    const verdictOf = (s: ReturnType<typeof run>, id: number) =>
      (s.entries.reading.find((e) => e.kind === 'question' && e.id === id) as Question).verdict
    const state = run(prompt(1), answer(1, '买票'), line(''), line('   ❌ Answer: 买火车票'), line('   ✅ later lines change nothing'),
      prompt(2), answer(2, '对'), line('   🟡 Accepted: 对的'), prompt(3), answer(3, 'A'), line('   ✅ Correct.'),
      prompt(4), answer(4, ''), line('   ✅ a skip has no answer to colour'))
    expect([1, 2, 3, 4].map((id) => verdictOf(state, id))).toEqual(['bad', 'slip', 'good', undefined])
  })

  it('reads a word bag line', () => {
    expect(bag({ kind: 'line', spans: [['quiet', '   🎒 认为 · 觉得 · 以为']] })).toEqual(['认为', '觉得', '以为'])
    expect(bag({ kind: 'line', spans: [['', '你好']] })).toBeNull()
  })

  it('keeps the exercise being asked until its result, and names pauses', () => {
    let s = reduce(reduce(empty, { type: 'started' }), { type: 'question', section: 'practice', text: null, kind: 'translate',
      title: 'Translate', n: 1, total: 2, warmup: false, bag: ['出行'], word: '出行' })
    expect(s.current?.bag).toEqual(['出行'])
    expect(s.current?.text).toBeNull()
    s = reduce(s, { type: 'result', section: 'practice', verdict: 'bad', how: 'judge', yours: '', answer: '', better: '',
      reason: '', why: '', clean: false, claimed_clean: false })
    expect(s.current).toBeNull()
    expect(pauseLabel('Press Enter for the next word')).toBe('Next word')
    expect(pauseLabel('Press Enter to start')).toBe('Start')
    expect(pauseLabel('Press Enter for practice')).toBe('Practice')
    expect(pauseLabel('Press Enter')).toBe('Continue')
    expect(pauseLabel('The missing word')).toBeNull()
  })

  it('turns a result into a result entry: its prompts and its text lines are drawn by it', () => {
    const line = (text: string): Action => ({ type: 'line', section: 'practice', spans: [['', text]] })
    let s = reduce(empty, { type: 'started' })
    s = reduce(s, { type: 'section', key: 'practice' })
    s = reduce(s, line('earlier'))
    s = reduce(s, { type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate', n: 1, total: 1,
      warmup: false, bag: [], word: '出行' })
    s = reduce(s, line('🌐 1/1 · Translate into Chinese'))
    s = reduce(s, prompt(5, { section: 'practice' }))
    s = reduce(s, { type: 'answered', id: 5, text: '坐地铁' })
    const data = { verdict: 'bad', how: 'judge', yours: '坐地铁', answer: '坐地铁出行。', better: '', reason: 'No 出行.',
      why: '', clean: false, claimed_clean: false } as const
    s = reduce(s, { type: 'result', section: 'practice', ...data })
    s = reduce(s, line('   ❌ Answer: 坐地铁出行。'))
    s = reduce(s, line('   🧐 Not accepted: No 出行.'))
    s = reduce(s, line(''))
    s = reduce(s, line('   after a gap, shown again'))
    const list = s.entries.practice
    expect(list.find((e) => e.kind === 'question')).toMatchObject({ id: 5, judged: true })
    expect(list.find((e) => e.kind === 'result')).toMatchObject({ data, exercise: { word: '出行' } })
    const shown = list.filter((e) => e.kind === 'line' && !e.hidden).map((e) => (e.kind === 'line' ? e.spans[0][1] : ''))
    expect(shown).toEqual(['earlier', '🌐 1/1 · Translate into Chinese', '', '   after a gap, shown again'])
  })

  it('marks the lines an exercise card draws, keeps them for the card, and shows a reprinted line once', () => {
    const line = (spans: [string, string][]): Action => ({ type: 'line', section: 'practice', spans })
    let s = reduce(reduce(empty, { type: 'started' }), { type: 'section', key: 'practice' })
    s = reduce(s, { type: 'question', section: 'practice', text: null, kind: 'cloze', title: 'Cloze', n: 1, total: 1, warmup: false, bag: [] })
    s = reduce(s, line([['', '   他不太'], ['blank', '____'], ['', '这里。']]))
    s = reduce(s, line([['', '   (He is not used to it.)']]))
    s = reduce(s, prompt(4, { section: 'practice', choices: [] }))
    expect(s.asking?.shown).toHaveLength(2)
    s = reduce(s, { type: 'answered', id: 4, text: '?' })
    s = reduce(s, line([['', '']]))
    s = reduce(s, line([['', '   他不太'], ['blank', '____'], ['quiet', '('], ['pinyin', 'shìyìng'], ['quiet', ')'], ['', '这里。']]))
    s = reduce(s, line([['', '   (He is not used to it.)']]))
    s = reduce(s, prompt(5, { section: 'practice', choices: [] }))
    expect(s.asking?.shown?.at(-2)?.[3]).toEqual(['pinyin', 'shìyìng'])    // the card draws the latest
    const lines = s.entries.practice.filter((e) => e.kind === 'line')
    const shown = lines.filter((e) => !e.hidden).map((e) => e.spans.map(([, t]) => t).join(''))
    expect(shown).toEqual(['', '   他不太____(shìyìng)这里。', '   (He is not used to it.)'])
    expect(lines.filter((e) => e.card && !e.hidden)).toHaveLength(1)
    expect(afterKey([['', '     '], ['key', 'B'], ['', '. '], ['name', '王静'], ['', '想去']])).toEqual([['name', '王静'], ['', '想去']])
  })

  it('turns a word or grammar event into a note entry and hides the heading and lines it replaces', () => {
    const line = (text: string): Action => ({ type: 'line', section: 'words', spans: [['', text]] })
    let s = reduce(reduce(empty, { type: 'started' }), { type: 'section', key: 'words' })
    s = reduce(s, line('🆕  New words'))
    s = reduce(s, { type: 'word', section: 'words', n: 1, total: 2, word: '出行', pinyin: 'chū xíng', meanings: [], structure: '',
      examples: [], note: '', context: [] })
    for (const text of ['', '🆕 1/2   出行   chū xíng', '   verb: to go out', '   • 我出行。 (I travel.)']) s = reduce(s, line(text))
    s = reduce(s, prompt(8, { section: 'words', text: 'Press Enter for the next word', choices: [] }))
    s = reduce(s, line('after the pause'))
    const list = s.entries.words
    expect(list.filter((e) => e.kind === 'word')).toHaveLength(1)
    const shown = list.filter((e) => e.kind === 'line' && !e.hidden).map((e) => (e.kind === 'line' ? e.spans[0][1] : ''))
    expect(shown).toEqual(['🆕  New words', 'after the pause'])
  })

  it('numbers look-ups: the result keeps its number, the next look-up gets a new one, and ticks are kept by word', () => {
    let s = reduce(empty, { type: 'started' })
    s = reduce(s, { type: 'lookup', text: '出行', result: null })
    s = reduce(s, { type: 'lookup', text: '出行', result: { kind: 'none', text: '出行', note: '' } })
    expect(s.lookup).toMatchObject({ n: 1, text: '出行' })
    s = reduce(s, { type: 'lookup', text: '出行', result: { kind: 'none', text: '出行', note: '' } })   // again: shown again
    expect(s.lookup?.n).toBe(2)
    s = reduce(s, { type: 'kept', word: '出行', keep: true })
    expect(s.kept).toEqual({ 出行: true })
    expect(reduce(s, { type: 'started' }).lookup).toBeNull()
  })
})

describe('pages', () => {
  it('gives each question a page with its own lines and verdict, and leaves out the lesson going on between them', () => {
    const ask = (n: number): Action => ({ type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate',
      n, total: 2, warmup: false, bag: [], en: `q${n}` })
    const line = (text: string, part?: 'question' | 'result'): Action => ({ type: 'line', section: 'practice', spans: [['', text]], part })
    const result: Action = { type: 'result', section: 'practice', verdict: 'good', how: 'exact', yours: '对', answer: '对', better: '',
      reason: '', why: '', clean: false, claimed_clean: false }
    const state = run({ type: 'started' }, { type: 'section', key: 'practice' }, line('✏️ Practice'),
      ask(1), line('   q1', 'question'), result, line('   ✅ Correct', 'result'), line('🚫 not counted'), ask(2), line('   q2', 'question'))
    const found = pages(state.entries.practice)
    expect(found.map((p) => p.exercise.n)).toEqual([1, 2])
    expect(found[0].result?.data.verdict).toBe('good')
    expect(found[1].result).toBeNull()
    const lines = (n: number) => found[n].entries.flatMap((e) => (e.kind === 'line' ? [e.spans.map(([, t]) => t).join('')] : []))
    expect(lines(0)).toEqual(['   q1', '   ✅ Correct'])                        // not the untagged line after it
    expect(lines(1)).toEqual(['   q2'])
  })
})


describe('itemPages', () => {
  it('starts a page at each reading text, word or grammar point, and leaves the section heading out', () => {
    let state = reduce(empty, { type: 'section', key: 'reading' })
    const line = (t: string): Action => ({ type: 'line', section: 'reading', spans: [['', t]] })
    const item = (n: number, title: string): Action => ({ type: 'item', section: 'reading', n, total: 2, title, kind: 'text' })
    for (const e of [line('📖 Reading'), item(1, '4A-L03-T3'), line('A：你好'), item(2, '4A-L03-T4'), line('B：再见')])
      state = reduce(state, e)
    const list = itemPages(state.entries.reading)
    expect(list.map((p) => [p.n, p.total, p.title, p.entries.length])).toEqual([[1, 2, '4A-L03-T3', 2], [2, 2, '4A-L03-T4', 2]])
  })
})
