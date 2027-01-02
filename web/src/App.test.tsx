import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import type { Backend } from './backend'
import type { Button, ClientMessage, Job, ResultData, ServerEvent } from './protocol'

/** A backend that records what the page sends, and lets the test play the server. */
function fake() {
  let emit: (e: ServerEvent) => void = () => {}
  const sent: ClientMessage[] = []
  const backend: Backend = {
    demo: false,
    connect(onEvent, onOpen) {
      emit = onEvent
      onOpen()
      onEvent({ type: 'replayed', now: Date.now() / 1000 })   // nothing to replay yet
      return () => {}
    },
    send: (m) => void sent.push(m),
    status: async () => ({ running: null, here: false, anki: true, ollama: true }),
    history: async () => [],
    ignore: async () => null,
    start: vi.fn(async () => null),
    stop: async () => null,
  }
  return { backend, sent, play: (...events: ServerEvent[]) => act(() => events.forEach((e) => emit(e))) }
}

const question: ServerEvent = {
  type: 'prompt', id: 7, section: 'reading', text: '他为什么去北京？', choices: ['A', 'B'],
  actions: [['A-D', 'choose'], ['Enter', 'skip'], ['?', 'show pinyin'], [':q', 'stop']],
  buttons: [{ label: 'choose', send: 'A-D', key: 'A-D' }, { label: 'skip', send: '', key: 'Enter' },
    { label: 'show pinyin', send: '?', key: '?' }, { label: '⏹ stop', send: ':q', key: ':q' }],
}

describe('App', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    location.hash = ''
  })

  it('starts a lesson with the settings as flags, and shows it', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    render(<App backend={backend} />)
    await user.click(await screen.findByRole('button', { name: /start lesson/i }))
    expect(backend.start).toHaveBeenCalledWith([])
    await play({ type: 'started' }, { type: 'plan', minutes: { reading: 6 }, session: 55 }, { type: 'section', key: 'reading' },
      { type: 'line', section: 'reading', spans: [['who0', '王静：'], ['', '你去哪儿？']] })
    expect(screen.getByText('王静：')).toHaveClass('s-who0')
    expect(screen.getByRole('button', { name: /reading/i })).toHaveAttribute('aria-current', 'step')
  })

  it('names the home button after the day\'s lesson: Continue when it is unfinished', async () => {
    const { backend } = fake()
    backend.status = async () => ({ running: null, here: false, anki: true, ollama: true, unfinished: true })
    const first = render(<App backend={backend} />)
    expect(await screen.findByRole('button', { name: 'Continue lesson' })).toBeInTheDocument()
    first.unmount()
    const { backend: other } = fake()                       // the server says nothing about it: none yet today
    render(<App backend={other} />)
    expect(await screen.findByRole('button', { name: 'Start lesson' })).toBeInTheDocument()
  })

  it('ends the Anki review with Done, and pauses it with Pause and Continue', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const review = (id: number, paused: boolean): ServerEvent => ({
      type: 'prompt', id, section: 'anki', text: paused ? 'Paused. Press Enter to go on' : 'Press Enter when you have finished the review',
      actions: paused ? [['Enter', 'go on']] : [['Enter', 'review finished'], ['p', 'pause'], ['b', 'finished after a break']],
      buttons: [], choices: [], data: { review: { minutes: 25, paused } },
    })
    await play({ type: 'started' }, { type: 'section', key: 'anki' }, review(1, false))
    const card = screen.getByRole('region', { name: 'Anki review' })
    expect(within(card).queryByRole('textbox')).toBeNull()
    await user.click(within(card).getByRole('button', { name: 'Pause' }))
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 1, text: 'p' })
    await play({ type: 'answered', id: 1, text: 'p' }, review(2, true))
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 2, text: '' })
    await play({ type: 'answered', id: 2, text: '' }, review(3, false))
    await user.click(screen.getByRole('button', { name: 'Done' }))
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 3, text: '' })
  })

  it('answers by tapping a choice, by typing, or with a key button', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'reading' }, question)
    const card = screen.getByRole('region', { name: 'Question' })
    expect(within(card).getByRole('textbox', { name: 'Your answer' })).toHaveFocus()     // ready to type
    await user.click(within(card).getByRole('button', { name: 'B' }))
    await user.type(within(card).getByRole('textbox', { name: 'Your answer' }), '因为他想去{Enter}')
    await user.click(within(card).getByRole('button', { name: 'Show pinyin' }))
    expect(sent).toEqual([
      { type: 'answer', id: 7, text: 'B' },
      { type: 'answer', id: 7, text: '因为他想去' },
      { type: 'answer', id: 7, text: '?' },
    ])
    expect(within(card).queryByRole('button', { name: /choose/ })).toBeNull()             // A-D is a hint, not a button
    await play({ type: 'answered', id: 7, text: 'B' })
    expect(screen.queryByRole('region', { name: 'Question' })).toBeNull()
    expect(screen.getByText('▶ B')).toBeInTheDocument()
  })

  it('checks the word before marking, then a dictation slip, then sends the answer', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const translate = { ...question, id: 11, section: 'practice', text: 'Chinese sentence, using 速度', choices: [],
      buttons: [{ label: 'skip', send: '', key: 'Enter' }, { label: 'bad item', send: '!', key: '!' }, { label: '⏹ stop', send: ':q', key: ':q' }],
      actions: [['Enter', 'skip'], ['!', 'bad item'], [':q', 'stop']] } as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate into Chinese', n: 1, total: 8,
        warmup: false, bag: ['速度', '出行'], en: 'This road is wide, so cars go fast.', word: '速度' },
      { type: 'line', section: 'practice', part: 'question', spans: [['', '   🎒 速度 · 出行']] }, translate)
    expect(screen.queryByText(/🎒/)).toBeNull()                                    // drawn from data, not printed lines
    const box = screen.getByRole('textbox', { name: 'Your sentence' })
    await user.type(box, '这个路很款，所以汽车很快')
    await user.click(screen.getByRole('button', { name: 'Check' }))
    expect(sent).toEqual([{ type: 'dictation', text: '这个路很款，所以汽车很快', answer: true }])
    await play({ type: 'dictation', text: '这个路很款，所以汽车很快', slips: [] })
    expect(screen.getByRole('alert')).toHaveTextContent('Add 速度.')               // caught before anything is marked
    sent.length = 0
    await user.clear(box)
    await user.type(box, '这个路很款，所以汽车')
    await user.click(screen.getByRole('button', { name: '速度' }))                 // the bag adds to the sentence
    expect(box).toHaveValue('这个路很款，所以汽车速度')
    await user.click(screen.getByRole('button', { name: '出行' }))                 // after the word just added, where the cursor is
    expect(box).toHaveValue('这个路很款，所以汽车速度出行')
    ;(box as HTMLTextAreaElement).setSelectionRange(2, 2)                          // the cursor moved back into the sentence
    fireEvent.select(box)
    await user.click(screen.getByRole('button', { name: '速度' }))
    expect(box).toHaveValue('这个速度路很款，所以汽车速度出行')                      // in at the cursor, not at the end
    await user.clear(box)
    await user.type(box, '这个路很款，所以汽车速度')
    await user.click(screen.getByRole('button', { name: 'Check' }))
    expect(sent).toEqual([{ type: 'dictation', text: '这个路很款，所以汽车速度', answer: true }])
    await play({ type: 'dictation', text: '这个路很款，所以汽车速度',
      slips: [{ at: 4, typed: '款', choices: [['关', 'guān'], ['款', 'kuǎn'], ['宽', 'kuān']] }] })
    const which = screen.getByRole('group', { name: 'Which did you mean?' })
    expect(which).toHaveTextContent('Dictation may have misheard 款 kuǎn')
    await user.click(within(which).getByRole('button', { name: /宽/ }))
    expect(sent.slice(1)).toEqual([{ type: 'slip', typed: '款', picked: '宽' }, { type: 'answer', id: 11, text: '这个路很宽，所以汽车速度' }])
  })

  it('asks about each slip once, keeping what you typed if you say so, and sends the answer once', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate into Chinese', n: 1, total: 8,
        warmup: false, bag: [], en: 'Slips twice.' },
      { ...question, id: 21, section: 'practice', text: 'Chinese sentence', choices: [], buttons: [{ label: 'skip', send: '', key: 'Enter' }] } as ServerEvent)
    await user.type(screen.getByRole('textbox', { name: 'Your sentence' }), '款宽{Enter}')
    await play({ type: 'dictation', text: '款宽', slips: [{ at: 0, typed: '款', choices: [['款', 'kuǎn'], ['宽', 'kuān']] },
      { at: 1, typed: '宽', choices: [['宽', 'kuān'], ['款', 'kuǎn']] }] })
    let which = screen.getByRole('group', { name: 'Which did you mean?' })
    await user.click(within(which).getByRole('button', { name: /款/ }))                // the one typed: no loop
    which = screen.getByRole('group', { name: 'Which did you mean?' })
    expect(which).toHaveTextContent('misheard 宽')
    await user.click(screen.getByRole('button', { name: 'Keep it as typed' }))
    await play({ type: 'dictation', text: '款宽', slips: [] })                       // a late reply sends nothing more
    expect(sent.filter((m) => m.type === 'answer')).toEqual([{ type: 'answer', id: 21, text: '款宽' }])
    expect(sent.filter((m) => m.type === 'slip')).toEqual([])
  })

  it('skips, flags, and sends a checked answer with no slips straight away', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const ask = (id: number) => ({ ...question, id, section: 'practice', text: 'The corrected sentence', choices: [],
      buttons: [{ label: 'skip', send: '', key: 'Enter' }, { label: 'bad item', send: '!', key: '!' }, { label: '⏹ stop', send: ':q', key: ':q' }] }) as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'fix', title: 'Correct the sentence', n: 1, total: 8, warmup: false, bag: [],
        sentence: '我在厨房做饭每天。', en: 'I cook in the kitchen every day.', word: '厨房' }, ask(1))
    const line = screen.getByRole('textbox', { name: 'The sentence: edit it to fix it' })
    expect(line).toHaveValue('我在厨房做饭每天。')
    expect(screen.getByText('I cook in the kitchen every day.')).toBeInTheDocument()
    expect(screen.getByTitle('Back to the original')).not.toBeVisible()             // until edited, its space kept
    await user.clear(line)
    await user.type(line, '我每天在厨房做饭。')
    await user.click(screen.getByRole('button', { name: 'Back to the original sentence' }))
    expect(line).toHaveValue('我在厨房做饭每天。')
    await user.clear(line)
    await user.type(line, '我每天在厨房做饭。{Enter}')
    await play({ type: 'dictation', text: '我每天在厨房做饭。', slips: [] })
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 1, text: '我每天在厨房做饭。' })
    await play({ type: 'answered', id: 1, text: '我每天在厨房做饭。' }, { type: 'result', section: 'practice', verdict: 'good', how: 'exact',
      yours: '我每天在厨房做饭。', answer: '我每天在厨房做饭。', better: '', reason: '', why: '', clean: false, claimed_clean: false })
    expect(screen.getByRole('img', { name: 'Right' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next question' }))
    await play({ type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate', n: 2, total: 8, warmup: false, bag: [], en: 'x' }, ask(2))
    await user.click(screen.getByRole('button', { name: 'Bad item' }))
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 2, text: '!' })
  })

  it('shows a pause as one Next button, and leaves it out of the transcript', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'words' },
      { ...question, id: 3, section: 'words', text: 'Press Enter for the next word', choices: [],
        buttons: [{ label: 'continue', send: '', key: 'Enter' }, { label: '⏹ stop', send: ':q', key: ':q' }] } as ServerEvent)
    const next = screen.getByRole('button', { name: 'Next word →' })
    expect(next).toHaveFocus()
    expect(screen.queryByRole('textbox')).toBeNull()
    await user.click(next)
    expect(sent).toEqual([{ type: 'answer', id: 3, text: '' }])
    await play({ type: 'answered', id: 3, text: '' })
    expect(screen.queryByText(/Press Enter/)).toBeNull()
  })

  it('marks an answer with its icon, then Answer, Solution and Why rows, the differences marked', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const result = (r: Partial<ResultData>) => ({ type: 'result', section: 'practice', how: 'judge', better: '', reason: '',
      why: '', clean: false, claimed_clean: false, ...r }) as ServerEvent
    const ask = (n: number, kind = 'translate', extra = {}) =>
      ({ type: 'question', section: 'practice', text: null, kind, title: 'Translate', n, total: 3, warmup: false, bag: [], en: 'x', ...extra }) as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'practice' },
      ask(1), result({ verdict: 'bad', yours: '我就是不想说关于那件事。', answer: '我就是不想说这个了。', better: '我就是不想说这件事了。',
        reason: '关于 can\'t follow 说 like this.' }),
      ask(2), result({ verdict: 'slip', yours: '这个路很宽。', answer: '这条路很宽。', reason: 'Roads take 条.', measure: '条' }),
      ask(3, 'fill', { parts: ['他不太', '这里的气候。'], pinyin: ['shìyìng'] }), result({ verdict: 'bad', how: 'exact', yours: '适合', answer: '适应' }))
    expect(screen.getByRole('img', { name: 'Wrong' })).toBeInTheDocument()
    const answer = screen.getByText('Answer').nextSibling as HTMLElement
    expect(within(answer).getByText('关于那').tagName).toBe('MARK')                  // in yours, not in the solution
    expect(screen.getByText('Solution').nextSibling).toHaveTextContent('我就是不想说这件事了。')
    expect(screen.getByText(/can't follow/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next question' }))
    expect(screen.getByRole('img', { name: 'Nearly right' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add 条 as a word' }))
    expect(screen.getByText('Looking up 条…')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next question' }))
    expect(screen.getByText('适合')).toHaveClass('bad')                                 // marked where it stands
    expect(screen.getByText('适应')).toHaveClass('blank-right')                          // the right word above it
    expect(screen.getByText('适应').tagName).toBe('RT')                                  // as ruby, so yours keeps to the line
  })

  it('marks the differences in the sentence you kept when a correction is answered "ok"', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'fix', title: 'Correct the sentence', n: 1, total: 1, warmup: false, bag: [],
        sentence: '我花了两个月才适应到这里的生活。', en: 'It took me two months to get used to life here.', word: '适应' } as ServerEvent,
      { ...question, id: 1, section: 'practice', text: 'The corrected sentence', choices: [], buttons: [] } as ServerEvent)
    await user.click(screen.getByRole('button', { name: /already correct/i }))
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 1, text: 'ok' })
    // AM-268: the backend sends the shown sentence as your answer, not the word "ok", so the page diffs it
    await play({ type: 'answered', id: 1, text: 'ok' },
      { type: 'result', section: 'practice', verdict: 'bad', how: 'exact', yours: '我花了两个月才适应到这里的生活。',
        answer: '我花了两个月才适应这里的生活。', better: '', reason: '', why: '适应 takes its object directly, without 到.',
        clean: false, claimed_clean: true } as ServerEvent)
    const answer = screen.getByText('Answer').nextSibling as HTMLElement
    expect(within(answer).getByText('到').tagName).toBe('MARK')                        // what your sentence has extra
    const solution = screen.getByText('Solution').nextSibling as HTMLElement
    expect(solution).toHaveTextContent('我花了两个月才适应这里的生活。')
    expect(within(solution).queryByText('到', { selector: 'mark' })).toBeNull()         // nothing missing from it
  })

  it('turns one question page at a time and ends a section on a page you leave yourself', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const ask = (n: number): ServerEvent[] => [
      { type: 'question', section: 'warmup', text: null, kind: 'translate', title: 'Translate into Chinese', n, total: 2, warmup: true, bag: [], word: n === 1 ? '速度' : '出行' },
      { ...question, id: n, section: 'warmup', text: 'Chinese sentence', choices: [] } as ServerEvent]
    const judged = (n: number, verdict: ResultData['verdict']): ServerEvent[] => [
      { type: 'answered', id: n, text: '好' },
      { type: 'result', section: 'warmup', verdict, how: 'judge', yours: '好', answer: '很好', better: '', reason: '', why: '', clean: false, claimed_clean: false }]
    await play({ type: 'started' }, { type: 'plan', minutes: { warmup: 6, reading: 6 }, session: 55 }, { type: 'section', key: 'warmup' },
      { type: 'clock', total: 90, key: 'warmup', seconds: 30, running: true }, ...ask(1))
    expect(screen.getByRole('region', { name: 'Question 1 of 2' })).toBeInTheDocument()
    expect(screen.getByText('Not counting')).not.toBeVisible()
    await play(...judged(1, 'bad'), ...ask(2))                        // the next one waits until you turn the page
    expect(screen.getByRole('img', { name: 'Wrong' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Question 2 of 2' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Next question' }))
    expect(screen.getByRole('region', { name: 'Question 2 of 2' })).toBeInTheDocument()
    await play(...judged(2, 'slip'), { type: 'section', key: 'reading' }, { type: 'clock', total: 200, key: null, seconds: 0, running: false },
      { type: 'line', section: 'reading', spans: [['', '王静：你好']] })
    expect(screen.getByRole('img', { name: 'Nearly right' })).toBeInTheDocument()   // its verdict stays: the lesson moved on
    expect(screen.getByText('Not counting')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Pause the lesson' })).toBeDisabled()   // the clock is stopped: nothing to pause
    await user.click(screen.getByRole('button', { name: 'Next' }))
    const end = screen.getByRole('region', { name: 'Warm-up done' })
    expect(end).toHaveTextContent('1 of 2 right')
    await user.click(within(end).getByRole('button', { name: /Translate into Chinese 速度/ }))
    expect(screen.getByRole('img', { name: 'Wrong' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Back to Warm-up' }))                  // where the lesson is: Warm-up's end
    await user.click(screen.getByRole('button', { name: 'Go on to Reading' }))
    expect(screen.getByText('王静：你好')).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Lesson steps' })).getByRole('img', { name: 'Done' })).toBeInTheDocument()
    expect(sent.filter((m) => m.type === 'answer')).toEqual([])
  })

  it('ends Reading at a summary of its questions after the last text; a question opened from it goes back there', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const pause = (id: number, text: string) => ({ ...question, id, section: 'reading', text, choices: [],
      buttons: [{ label: 'continue', send: '', key: 'Enter' }, { label: '⏹ stop', send: ':q', key: ':q' }] }) as ServerEvent
    const text = (n: number, q: string, verdict: ResultData['verdict'], answer: string, questions = 1) => [
      { type: 'item', section: 'reading', n, total: 2, title: `课文${n}`, kind: 'text' },
      { type: 'question', section: 'reading', text: null, kind: 'mcq', title: 'Comprehension', n: 1, total: questions, warmup: false, bag: [],
        q, options: [answer.slice(3), '洗碗的时候'] },
      { ...question, id: n * 10, section: 'reading', text: 'Letter (A-D)', choices: ['A', 'B'] },
      { type: 'answered', id: n * 10, text: 'A' },
      { type: 'result', section: 'reading', verdict, how: 'exact', yours: 'A', answer, better: '', reason: '', why: '', clean: false, claimed_clean: false },
    ] as ServerEvent[]
    const ask2 = (n: number) => [                                                     // a text's second question
      { type: 'question', section: 'reading', text: null, kind: 'mcq', title: 'Comprehension', n: 2, total: 2, warmup: false, bag: [],
        q: '谁给A打电话？', options: ['陌生人', '朋友'] },
      { ...question, id: n * 10 + 5, section: 'reading', text: 'Letter (A-D)', choices: ['A', 'B'] },
      { type: 'answered', id: n * 10 + 5, text: 'A' },
      { type: 'result', section: 'reading', verdict: 'good', how: 'exact', yours: 'A', answer: 'A. 陌生人', better: '', reason: '', why: '',
        clean: false, claimed_clean: false },
    ] as ServerEvent[]
    await play({ type: 'started' }, { type: 'section', key: 'reading' }, ...text(1, '乙的手指是怎么受伤的？', 'good', 'A. 切菜的时候'),
      pause(11, 'Press Enter for text 2'))
    await user.click(screen.getByRole('button', { name: /^Text 2/ }))               // between texts: on at once, as before
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 11, text: '' })
    await play({ type: 'answered', id: 11, text: '' }, ...text(2, '为什么A总接到陌生电话？', 'bad', 'A. 他的个人信息可能被卖了', 2),
      ...ask2(2), pause(21, 'Press Enter for the next section'))
    await user.click(screen.getByRole('button', { name: /^Reading summary/ }))     // the last text: its summary first
    const end = screen.getByRole('region', { name: 'Readings done' })
    expect(within(end).getByText('2/2 complete')).toBeInTheDocument()                     // the heading names them
    const lines = within(end).getAllByRole('listitem').map((li) => li.textContent)
    expect(lines[0]).toBe('Reading 11/1')                                             // each text's line, its score
    expect(lines[2]).toBe('Reading 21/2')
    expect(within(end).getByText('切菜的时候')).toBeInTheDocument()                  // the answer, without its letter
    expect(within(end).getByText('他的个人信息…')).toBeInTheDocument()
    expect(sent.filter((m) => m.type === 'answer' && m.id === 21)).toEqual([])      // the lesson waits for Go on
    await user.click(within(end).getByRole('button', { name: /他的个人信息/ }))
    expect(screen.getByRole('img', { name: 'Wrong' })).toBeInTheDocument()
    expect(document.querySelector('.page-count')).toHaveTextContent('Reading 2/2, Question 1/2')   // its text, then its place in it
    await user.click(screen.getByRole('button', { name: 'Back to Reading' }))
    await user.click(within(screen.getByRole('region', { name: 'Readings done' })).getByRole('button', { name: /陌生人/ }))
    expect(document.querySelector('.page-count')).toHaveTextContent('Reading 2/2, Question 2/2')
    await user.click(screen.getByRole('button', { name: 'Back to Reading' }))
    await user.click(screen.getByRole('button', { name: 'Go on to New words' }))
    expect(sent.at(-1)).toEqual({ type: 'answer', id: 21, text: '' })
  })

  it('keeps Practice\'s last verdict when the Anki block starts at once, and Back names where the lesson is', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'reading' }, { type: 'line', section: 'reading', spans: [['', '王静：你好']] },
      { type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate into Chinese', n: 1, total: 1,
        warmup: false, bag: [], word: '面对', en: 'Face it.' },
      { ...question, id: 1, section: 'practice', text: 'Chinese sentence', choices: [] } as ServerEvent,
      { type: 'answered', id: 1, text: '面对它' },
      { type: 'result', section: 'practice', verdict: 'good', how: 'exact', yours: '面对它', answer: '面对它', better: '', reason: '', why: '',
        clean: false, claimed_clean: false },
      { type: 'clock', total: 600, key: null, seconds: 0, running: false }, { type: 'section', key: 'finish' }, { type: 'section', key: 'anki' },
      { type: 'line', section: 'anki', spans: [['', '🗂️ Adding 2 new cards to Anki']] },
      { ...question, id: 2, section: 'anki', text: 'Press Enter to start the review', choices: [],
        buttons: [{ label: 'continue', send: '', key: 'Enter' }] } as ServerEvent)
    expect(screen.getByRole('region', { name: 'Question 1 of 1' })).toBeInTheDocument()   // the verdict stays, Anki waits
    expect(screen.getByRole('img', { name: 'Right' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByRole('region', { name: 'Practice done' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /^Reading/ }))                       // a look back at another step
    await user.click(screen.getByRole('button', { name: 'Back to Practice' }))              // where you are, not where Anki is
    await user.click(screen.getByRole('button', { name: 'Go on to Anki review' }))
    expect(screen.queryByRole('region', { name: 'Practice done' })).toBeNull()
  })

  it('keeps Practice\'s last verdict after you tapped the step you were on earlier in the lesson', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'reading' }, { type: 'line', section: 'reading', spans: [['', '王静：你好']] })
    await user.click(screen.getByRole('button', { name: /^Reading/ }))                       // the step you're on: nothing changes
    await play({ type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate into Chinese', n: 1, total: 1,
        warmup: false, bag: [], word: '面对', en: 'Face it.' },
      { ...question, id: 1, section: 'practice', text: 'Chinese sentence', choices: [] } as ServerEvent,
      { type: 'answered', id: 1, text: '面对它' },
      { type: 'result', section: 'practice', verdict: 'good', how: 'exact', yours: '面对它', answer: '面对它', better: '', reason: '', why: '',
        clean: false, claimed_clean: false },
      { type: 'section', key: 'finish' }, { type: 'section', key: 'anki' },
      { ...question, id: 2, section: 'anki', text: 'Press Enter to start the review', choices: [],
        buttons: [{ label: 'continue', send: '', key: 'Enter' }] } as ServerEvent)
    expect(screen.getByRole('region', { name: 'Question 1 of 1' })).toBeInTheDocument()   // still held, not released in advance
    expect(screen.getByRole('img', { name: 'Right' })).toBeInTheDocument()
  })

  it('fills a rearrange row in the section summary with the answer\'s first characters', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'warmup' },
      { type: 'clock', total: 60, key: 'warmup', seconds: 0, running: true },
      { type: 'question', section: 'warmup', text: null, kind: 'rearrange', title: 'Put the words in order', n: 1, total: 1,
        warmup: true, bag: [], pieces: ['我', '适应', '了', '这种生活'], en: 'I got used to it.' },
      { ...question, id: 1, section: 'warmup', text: 'Put them in order', choices: [] } as ServerEvent,
      { type: 'answered', id: 1, text: '1 2 3 4' },
      { type: 'result', section: 'warmup', verdict: 'good', how: 'exact', yours: '我适应了一种生活。', answer: '我适应了这种生活。',
        better: '', reason: '', why: '', clean: false, claimed_clean: false },
      { type: 'section', key: 'reading' })
    await user.click(screen.getByRole('button', { name: 'Next' }))
    const end = screen.getByRole('region', { name: 'Warm-up done' })
    expect(within(end).getByText('我适应了这种…')).toBeInTheDocument()      // no word of its own: the answer's first 6
  })

  it('answers multiple choice with its options, a rearrangement with tiles, a cloze in its blanks', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const ask = (id: number, choices: string[], pinyin = 'show pinyin') => ({ ...question, id, section: 'reading', text: 'Answer', choices,
      buttons: [{ label: 'skip', send: '', key: 'Enter' }, { label: pinyin, send: '?', key: '?' }, { label: '⏹ stop', send: ':q', key: ':q' }] }) as ServerEvent
    const exercise = (kind: string, extra = {}) =>
      ({ type: 'question', section: 'reading', text: null, kind, title: kind, n: 1, total: 3, warmup: false, bag: [], ...extra }) as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'reading' },
      exercise('mcq', { q: '王静为什么去北京？', options: ['去看朋友', '去上大学'] }),
      { type: 'line', section: 'reading', part: 'question', spans: [['', '   A. 去看朋友']] }, ask(1, ['A', 'B']))
    expect(screen.getAllByText(/去看朋友/)).toHaveLength(1)                          // the option, not the printed line
    await user.click(screen.getByRole('button', { name: /去看朋友/ }))

    await play({ type: 'answered', id: 1, text: 'A' }, exercise('rearrange', { pieces: ['适应了', '我'], en: 'I got used to it.' }), ask(2, ['1', '2']))
    await user.click(screen.getByRole('button', { name: '2: 我' }))
    await user.click(screen.getByRole('button', { name: '1: 适应了' }))
    expect(within(screen.getByRole('group', { name: /Your sentence/ })).getAllByRole('button').map((b) => b.textContent)).toEqual(['我', '适应了'])
    await user.click(screen.getByRole('button', { name: 'Check' }))

    await play({ type: 'answered', id: 2, text: '2 1' }, exercise('cloze', { bag: ['适应', '气候'], parts: ['他不太', '这里的', '。'], pinyin: ['shìyìng', 'qìhòu'] }),
      ask(3, []))
    expect(screen.getByText('Suggested words:')).toBeInTheDocument()                 // the bag is not rearrange pieces
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).toHaveFocus()
    await user.click(screen.getByRole('button', { name: '适应' }))                   // the bag fills the blank in use
    expect(screen.getByRole('textbox', { name: 'Blank 2' })).toHaveFocus()            // and moves on
    expect(screen.queryByText('shìyìng')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Show pinyin' }))
    await play({ type: 'answered', id: 3, text: '?' }, ask(4, [], 'hide pinyin'))
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).toHaveValue('适应')      // kept through the pinyin
    expect(screen.getByText('shìyìng').tagName).toBe('RT')                            // above the blank
    await user.type(screen.getByRole('textbox', { name: 'Blank 2' }), '气候{Enter}')
    await play({ type: 'dictation', text: '适应 气候', slips: [] })
    expect(sent.filter((m) => m.type === 'answer')).toEqual([{ type: 'answer', id: 1, text: 'A' }, { type: 'answer', id: 2, text: '2 1' },
      { type: 'answer', id: 3, text: '?' }, { type: 'answer', id: 4, text: '适应 气候' }])
  })

  it('lists why each wrong blank of a retell cloze is wrong, under the sentence', async () => {
    const { backend, play } = fake()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'cloze', title: 'Retell cloze', n: 1, total: 1, warmup: false, bag: [],
        parts: ['李娜以前是一名', '，后来为了照顾', '，她辞职了。'], pinyin: ['hù shi', 'jiā tíng'] },
      { ...question, id: 1, section: 'practice', text: 'Answer', choices: [] } as ServerEvent,
      { type: 'answered', id: 1, text: '医生 填' },
      { type: 'result', section: 'practice', verdict: 'bad', how: 'exact', yours: '医生 填', answer: '护士 家庭', better: '', reason: '', why: '',
        clean: false, claimed_clean: false, reasons: [
          { blank: 1, yours: '医生', answer: '护士', reason: 'The text says Li Na was a nurse.' },
          { blank: 2, yours: '填', answer: '家庭', reason: '填 means to fill in; she looked after her family.' }] } as ServerEvent)
    const rows = within(document.querySelector('.blank-reasons') as HTMLElement).getAllByRole('listitem')
    expect(rows.map((li) => li.textContent)).toEqual(['医生 → 护士The text says Li Na was a nurse.', '填 → 家庭填 means to fill in; she looked after her family.'])
    expect(within(rows[0]).getByText('医生').tagName).toBe('S')                      // yours crossed out, the text's word after it
  })

  it('draws a new word and a grammar note as cards, the English of an example shown when tapped', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'words' },
      { type: 'word', section: 'words', n: 1, total: 6, word: '出行', pinyin: 'chū xíng', meanings: [{ pos: 'verb', gloss: 'to go out; travel' }],
        structure: '', examples: [{ zh: '我每天骑车出行。', en: 'I ride my bike every day.' }], note: 'Slightly formal.', context: ['written'] },
      { type: 'section', key: 'grammar' },
      { type: 'grammar', section: 'grammar', name: '既……又……', pattern: '', text: '4A-L04-T3', fragments: ['既', '又'],
        sounds: [['既', 'jì'], ['又', 'yòu']], meaning: 'Both … and …', structure: 'S + 既 + A，又 + B', usage: ['Same subject.'],
        examples: [{ zh: '这家饭馆既好吃又便宜。', en: 'Both tasty and cheap.' }], other_uses: '' })
    const note = screen.getByRole('article', { name: 'Grammar: 既……又……' })
    expect(within(note).getByText('Both … and …')).toBeInTheDocument()
    expect(within(note).getAllByText('既')[0].tagName).toBe('MARK')                      // the pattern picked out
    const example = within(note).getByRole('button', { name: /这家饭馆/ })
    expect(example).toHaveAttribute('aria-expanded', 'false')
    expect(within(note).queryByText('Both tasty and cheap.')).toBeNull()                 // hidden until tapped
    await user.click(example)
    expect(within(note).getByText('Both tasty and cheap.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /new words/i }))
    const word = screen.getByRole('article', { name: 'New word: 出行' })
    expect(within(word).getByText('to go out; travel')).toBeInTheDocument()
    expect(within(word).queryByText('I ride my bike every day.')).toBeNull()
  })

  it('shows one grammar point per page, from the first, with Previous and Next; the lesson goes on from the last', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const point = (n: number, name: string): ServerEvent => ({ type: 'grammar', section: 'grammar', n, total: 2, name, pattern: '', text: '4A-L03-T3',
      fragments: [], sounds: [], meaning: `${name} means`, structure: '', usage: [], examples: [], other_uses: '' })
    await play({ type: 'started' }, { type: 'section', key: 'grammar' }, point(1, '甚至'), point(2, '承接复句'),
      { type: 'prompt', id: 3, section: 'grammar', text: 'Press Enter for practice', choices: [], actions: [['Enter', 'continue']],
        buttons: [{ label: 'continue', send: '', key: 'Enter' }] })
    expect(screen.getByRole('region', { name: 'Grammar, 1 of 2' })).toHaveTextContent('甚至 means')   // all sent at once: the first
    expect(screen.queryByText('承接复句 means')).toBeNull()
    await user.click(screen.getByRole('button', { name: /Next: 承接复句/ }))
    expect(screen.getByRole('region', { name: 'Grammar, 2 of 2' })).toHaveTextContent('承接复句 means')
    await user.click(screen.getByRole('button', { name: /Previous: 甚至/ }))
    expect(screen.getByRole('region', { name: 'Grammar, 1 of 2' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Next: 承接复句/ }))
    expect(sent).toEqual([])
    await user.click(screen.getByRole('button', { name: /Practice →/ }))                           // the lesson's own Enter
    expect(sent).toEqual([{ type: 'answer', id: 3, text: '' }])
  })

  it('shows a look-up as a card: a tick to make a card, words of a phrase to look up, closed until the next', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const word = { kind: 'word', word: '出行', pinyin: 'chū xíng', meaning: 'verb: to travel', status: 'new', deck: null,
      example: { zh: '我骑车出行。', en: 'I travel by bike.' }, keep: false, note: '' } as const
    await play({ type: 'started' }, { type: 'section', key: 'reading' }, { type: 'lookup', text: '出行', result: null })
    let card = screen.getByRole('dialog', { name: 'Look-up: 出行' })
    expect(within(card).getByRole('status')).toHaveTextContent('Asking Qwen')
    await play({ type: 'lookup', text: '出行', result: word })
    card = screen.getByRole('dialog', { name: 'Look-up: 出行' })
    expect(within(card).getByText('verb: to travel')).toBeInTheDocument()
    expect(within(card).getByRole('img', { name: 'New word' })).toBeInTheDocument()                // the icon after the pinyin
    await user.click(within(card).getByRole('checkbox', { name: 'Make a card for it at the end of the lesson' }))
    expect(sent).toContainEqual({ type: 'keep', word: '出行', keep: true })
    await play({ type: 'kept', word: '出行', keep: true })
    expect(within(card).getByRole('checkbox', { name: 'Make a card for it at the end of the lesson' })).toBeChecked()
    await user.click(within(card).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    await play({ type: 'lookup', text: '我想出行', result: { kind: 'phrase', text: '我想出行', translation: 'I want to travel.',
      words: [{ word: '想', pinyin: 'xiǎng', gloss: 'want' }] } })
    card = screen.getByRole('dialog', { name: 'Look-up: 我想出行' })                      // a new look-up opens again
    await user.click(within(card).getByRole('button', { name: /想/ }))
    expect(sent).toContainEqual({ type: 'lookup', text: '想' })
    await play({ type: 'lookup', text: '材料', result: { ...word, word: '材料', status: 'deck', deck: 'review', keep: null } })
    expect(screen.getByRole('dialog', { name: 'Look-up: 材料' })).toHaveTextContent('Tagged lookup and made due today.')
    expect(screen.getByRole('img', { name: 'In your deck' })).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).toBeNull()
    await user.keyboard('{Escape}')                                                                 // Esc closes it too
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('builds a rearrangement from the number buttons before sending it', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { ...question, id: 9, text: 'The numbers in order', choices: ['1', '2', '3'] })
    const card = screen.getByRole('region', { name: 'Question' })
    await user.click(within(card).getByRole('button', { name: '3' }))
    await user.click(within(card).getByRole('button', { name: '1' }))
    expect(within(card).getByRole('button', { name: '3' })).toBeDisabled()               // each piece once
    expect(within(card).getByRole('textbox', { name: 'Your answer' })).toHaveValue('3 1')
    expect(sent).toEqual([])
    await user.type(within(card).getByRole('textbox', { name: 'Your answer' }), ' 2{Enter}')
    expect(sent).toEqual([{ type: 'answer', id: 9, text: '3 1 2' }])
  })

  it('shows the sleep timer notice with its two buttons', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, question, { type: 'notice', text: '⏰ Still there?' })
    await user.click(screen.getByRole('button', { name: /I'm here/ }))
    await user.click(screen.getByRole('button', { name: /Stop the lesson/ }))
    expect(sent).toEqual([{ type: 'here' }, { type: 'gone' }])
  })

  it('counts any tap or key on the lesson page as being there', async () => {
    const { backend, sent, play } = fake()
    const now = vi.spyOn(Date, 'now')
    now.mockReturnValue(1_000_000)
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, question)
    const heres = () => sent.filter((m) => m.type === 'here').length
    const tap = () => act(() => { document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })) })
    const key = () => act(() => { document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })) })
    await tap()
    expect(heres()).toBe(0)                                           // just shown: nothing to tell yet
    now.mockReturnValue(1_031_000)
    await tap()                                                       // turning a word page, 31 s on
    expect(heres()).toBe(1)
    now.mockReturnValue(1_040_000)
    await key()
    expect(heres()).toBe(1)                                           // at most once every 30 s
    now.mockReturnValue(1_062_000)
    await key()
    expect(heres()).toBe(2)
    await play({ type: 'notice', text: '⏰ Still there?' })
    await tap()                                                       // while it shows: at once
    expect(heres()).toBe(3)
    now.mockReturnValue(1_200_000)
    await play({ type: 'pause', paused: true, auto: false, at: 1_200 })
    await tap()
    expect(heres()).toBe(3)                                           // a break: the sleep timer waits anyway
    now.mockRestore()
  })

  it('opens the tutor and the help from the keyboard and closes them with Escape', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' })
    await user.click(screen.getByRole('button', { name: 'Tutor' }))
    await user.type(screen.getByRole('textbox', { name: 'Your question' }), '甚至 vs 连{Enter}')
    expect(sent).toEqual([{ type: 'tutor', question: '甚至 vs 连' }])
    await user.click(document.body)
    await user.keyboard('/')                                                                 // symbols are exact
    expect(screen.queryByRole('dialog')).toBeNull()
    await user.keyboard('?')
    expect(await screen.findByRole('dialog', { name: 'Keys' })).toHaveTextContent('Skip the question')
    expect(screen.getByRole('dialog')).not.toHaveTextContent(':q')                          // only keys, no typed commands
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    await play({ type: 'help', lines: ['Keys', '   Enter  skip'] })                         // :help from the lesson
    expect(screen.getByRole('dialog', { name: 'Keys' })).toBeInTheDocument()
  })

  it("greys out the parts not written yet, spins on the one being written, and waits in place", async () => {
    const { backend, play } = fake()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const job = (key: string, title: string, state: Job['state'], done: number): Job =>
      ({ key, emoji: '📖', title, state, done, steps: 3, seconds: 5, problems: [] })
    await play({ type: 'started' }, { type: 'plan', minutes: { reading: 6, grammar: 4, practice: 8 }, session: 55 },
      { type: 'section', key: 'reading' },
      { type: 'material', done: 4, total: 9, jobs: [job('reading', 'Reading', 'ready', 3), job('grammar', 'Grammar', 'writing', 1),
        job('practice', 'Practice', 'waiting', 0)] })
    const tab = (name: RegExp) => screen.getByRole('button', { name })
    expect(within(tab(/Grammar/)).getByRole('img', { name: 'being written' })).toBeInTheDocument()
    expect(tab(/Grammar/)).toBeDisabled()
    expect(tab(/Practice/)).toBeDisabled()
    expect(tab(/Practice/)).toHaveClass('unwritten')
    expect(screen.queryByRole('progressbar')).toBeNull()                       // no separate bar any more
    const graded: Button[] = [...(question as { buttons: Button[] }).buttons, { label: 'bad item', send: '!', key: '!' }]
    await play({ ...question, buttons: graded } as ServerEvent,
      { type: 'answered', id: 7, text: '因为他想去' })
    expect(screen.getByText('Checking your answer…')).toBeInTheDocument()
    await play({ type: 'section', key: 'grammar' }, { type: 'loading', job: { key: 'grammar', emoji: '📐', title: 'Grammar' } })
    expect(screen.getByRole('status')).toHaveTextContent(/^Qwen is still writing Grammar1 of 3 written · 5 s$/)
    expect(tab(/Grammar/)).toBeEnabled()                                          // the lesson's own section
    await play({ type: 'loading', job: null },
      { type: 'material', done: 9, total: 9, jobs: [job('reading', 'Reading', 'ready', 3), job('grammar', 'Grammar', 'ready', 3),
        job('practice', 'Practice', 'ready', 3)] })
    expect(screen.queryByRole('img', { name: 'being written' })).toBeNull()
    expect(tab(/Practice/)).not.toHaveClass('unwritten')
  })

  it('plans the Anki review, asks about the limits, then times it, before the results', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const ask = (id: number, data: object) => ({ ...question, id, section: 'anki', text: 'x', choices: [], data,
      buttons: [{ label: 'continue', send: '', key: 'Enter' }] }) as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'anki' },
      { type: 'line', section: 'anki', part: 'plan', spans: [['', '⏱️ The lesson took 26 min']] },
      ask(1, { limits: { new: [10, 14], reviews: [100, 100], copy: false } }))
    expect(screen.queryByText(/The lesson took/)).toBeNull()                       // drawn from data
    expect(screen.getByRole('region', { name: 'Daily limits' })).toHaveTextContent('new cards 10 → 14')
    await user.click(screen.getByRole('button', { name: 'Raise' }))
    await play({ type: 'answered', id: 1, text: 'y' },
      ask(2, { anki: { minutes: 29, session: 55, reviews: 40, new: 2, carried: 3, synced: true, learned: 26 * 60 } }))
    const plan = screen.getByRole('region', { name: 'Anki review plan' })
    expect(plan).toHaveTextContent('29 min left of your 55')
    expect(plan).toHaveTextContent('For tomorrow3')
    expect(plan).toHaveTextContent('Synced: ready on your phone')
    await user.click(within(plan).getByRole('button', { name: 'Start' }))
    await play({ type: 'answered', id: 2, text: '' }, { type: 'clock', total: 1560, key: 'anki', seconds: 0, running: true },
      ask(3, { review: { minutes: 29, paused: false } }))
    expect(screen.getByRole('img', { name: '29:00 left of 29 minutes' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /break/ })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Pause' }))
    await play({ type: 'answered', id: 3, text: 'p' }, ask(4, { review: { minutes: 29, paused: true } }))
    expect(screen.queryByRole('button', { name: 'Done' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    await play({ type: 'answered', id: 4, text: '' }, { type: 'clock', total: 1560 + 1800, key: 'anki', seconds: 1800, running: true },
      ask(5, { review: { minutes: 29, paused: false } }))
    expect(screen.getByRole('img', { name: '1:00 over the 29 minutes' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Done' }))
    expect(sent.map((m) => m.type === 'answer' && m.text)).toEqual(['y', '', 'p', '', ''])
  })

  it('shows the results as a row per step that opens it, a bar segment per question, and the flagged ones', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const result = (verdict: ResultData['verdict']) => ({ type: 'result', section: 'practice', how: 'exact', yours: '', answer: '对',
      better: '', reason: '', why: '', clean: false, claimed_clean: false, verdict }) as ServerEvent
    const ask = (n: number) => ({ type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate into Chinese',
      n, total: 3, warmup: false, bag: [], en: 'x' }) as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'practice' }, ask(1), result('good'), ask(2), result('flagged'),
      ask(3), result('skipped'), { type: 'section', key: 'finish' },
      { type: 'line', section: 'finish', part: 'results', spans: [['', '🎯 Result: 1/2 correct']] })
    await user.click(screen.getByRole('button', { name: 'Results' }))
    const results = screen.getByRole('region', { name: 'Results' })
    expect(results).toHaveTextContent('1 of 2 right')
    expect(screen.queryByText(/🎯/)).toBeNull()
    const row = within(results).getByRole('button', { name: /^Practice: 1 of 2 right, 1 answered/ })
    expect(row.querySelectorAll('.seg')).toHaveLength(3)
    await user.click(within(results).getByRole('button', { name: /Practice, question 2/ }))
    expect(screen.getByRole('region', { name: 'Question 2 of 3' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Flagged as a bad item' })).toBeInTheDocument()
  })

  it('colours a pair\'s other form apart, and the tutor says which question it is about', async () => {
    const { backend, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'grammar' },
      { type: 'grammar', section: 'grammar', name: '来得及/来不及', pattern: '', text: '4A-L05-T1', fragments: ['来得及', '来不及'],
        negative: ['来不及'], sounds: [], meaning: '', structure: '', usage: [], examples: [], other_uses: '' } as ServerEvent)
    expect(screen.getByText('来不及')).toHaveClass('pattern', 'negative')
    expect(screen.getByText('来得及')).not.toHaveClass('negative')
    await play({ type: 'section', key: 'practice' }, { type: 'question', section: 'practice', text: null, kind: 'translate',
      title: 'Translate', n: 7, total: 8, warmup: false, bag: [], en: 'x' } as ServerEvent)
    await user.click(screen.getByRole('button', { name: 'Tutor' }))
    expect(screen.getByRole('complementary', { name: 'Tutor' })).toHaveTextContent('About question 7 · hints only')
  })

  it('pauses from the learn-time bar: the lesson is hidden, Resume and Stop are on the pause screen', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'reading' },
      { type: 'clock', total: 120, key: 'reading', seconds: 60, running: true }, question)
    expect(document.querySelector('.stop-lesson')).toBeNull()                            // no corner Stop any more
    await user.click(screen.getByRole('button', { name: 'Pause the lesson' }))
    expect(sent.at(-1)).toEqual({ type: 'pause' })
    await play({ type: 'pause', paused: true, auto: false, at: Date.now() / 1000 - 5 },
      { type: 'clock', total: 120, key: 'reading', seconds: 60, running: false })
    const card = screen.getByRole('dialog', { name: 'Paused' })
    expect(card).toHaveTextContent('0:05')
    expect(card).toHaveTextContent('Clocks stopped. This counts as a break.')
    expect(card).not.toHaveTextContent('Why:')
    expect(screen.getByText('他为什么去北京？').closest('[inert]')).not.toBeNull()       // behind it, out of reach
    expect(screen.getByRole('button', { name: 'Resume the lesson' })).toBeInTheDocument()  // the bar's button turned
    await user.keyboard('{Enter}')
    expect(sent.at(-1)).toEqual({ type: 'resume' })
    await play({ type: 'pause', paused: false })
    expect(screen.queryByRole('dialog', { name: 'Paused' })).toBeNull()
    await play({ type: 'pause', paused: true, auto: true, at: Date.now() / 1000 - 90 })
    expect(screen.getByRole('dialog', { name: 'Paused' })).toHaveTextContent('Why: you left the page.')
    await user.click(screen.getByRole('button', { name: 'Stop the lesson' }))
    expect(sent.at(-1)).toEqual({ type: 'stop' })
  })

  it('pauses as soon as the page is hidden, and again on return if that was lost; not in the Anki review', async () => {
    const { backend, sent, play } = fake()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'reading' },
      { type: 'clock', total: 0, key: 'reading', seconds: 0, running: true })
    const hidden = (yes: boolean) => act(() => {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => yes })
      document.dispatchEvent(new Event('visibilitychange'))
    })
    const pauses = () => sent.filter((m) => m.type === 'pause')
    const now = vi.spyOn(Date, 'now')
    now.mockReturnValue(1_000_000)
    await hidden(true)
    expect(pauses()).toEqual([{ type: 'pause', auto: true, ago: 0 }])                   // at once
    now.mockReturnValue(1_100_000)                                                      // asleep 100 s; the server never heard
    await hidden(false)
    expect(pauses().at(-1)).toEqual({ type: 'pause', auto: true, ago: 100 })
    await play({ type: 'pause', paused: true, auto: true, at: 1000 }, { type: 'pause', paused: false })
    sent.length = 0
    await play({ type: 'section', key: 'anki' }, { type: 'clock', total: 60, key: 'anki', seconds: 0, running: true },
      { type: 'prompt', id: 3, section: 'anki', text: 'Press Enter when you have finished the review', actions: [], buttons: [], choices: [],
        data: { review: { minutes: 25, paused: false } } })
    await hidden(true)                                                                  // off to the Anki app
    await hidden(false)
    expect(pauses()).toEqual([])
    expect(screen.getByText('Counting while you review in Anki')).toBeInTheDocument()
    now.mockRestore()
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false })
  })

  it('counts the clocks from the server\'s time, stops them while disconnected, and replays without emptying', async () => {
    let emit: (e: ServerEvent) => void = () => {}
    let open = () => {}
    let close = () => {}
    const { backend } = fake()
    const server = () => Date.now() / 1000 + 50                                          // its clock is 50 s ahead
    backend.connect = (onEvent, onOpen, onClose) => {
      emit = onEvent
      open = onOpen
      close = onClose
      onOpen()
      onEvent({ type: 'replayed', now: server() })
      return () => {}
    }
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'] })
    try {
      location.hash = '#lesson'
      render(<App backend={backend} />)
      const lesson = (at: number): ServerEvent[] => [{ type: 'started' }, { type: 'plan', minutes: { reading: 6 }, session: 55 },
        { type: 'section', key: 'reading' }, { type: 'clock', total: 100, key: 'reading', seconds: 10, running: true, at }]
      act(() => lesson(server() - 30).forEach(emit))
      const learn = () => document.querySelector('.learn-clock b')!.textContent
      expect(learn()).toBe('2:10')                                                       // sent 30 s ago: 100 + 30
      act(() => void vi.advanceTimersByTime(1000))
      expect(learn()).toBe('2:11')

      act(() => close())
      act(() => void vi.advanceTimersByTime(500))
      expect(document.querySelector('.reconnecting')).toBeNull()                         // nothing for a quick reconnect
      act(() => void vi.advanceTimersByTime(2000))
      expect(document.querySelector('.reconnecting-card')).toHaveTextContent('Reconnecting…Your answers and your place are kept.')  // fixed: takes no space
      expect(document.querySelector('main')).toHaveAttribute('inert')                    // behind the veil, nothing can be used
      expect(learn()).toBe('2:11')                                                       // stood still
      expect(document.querySelector('.learn-time')).toHaveClass('paused')

      act(() => open())                                                                  // back: the server replays
      for (const event of lesson(server() - 40)) {
        act(() => emit(event))
        expect(screen.queryByText('No lesson is running.')).toBeNull()                   // never empty in between
        expect(learn()).toBe('2:11')
      }
      act(() => emit({ type: 'replayed', now: server() }))
      act(() => void vi.advanceTimersByTime(0))
      expect(document.querySelector('.reconnecting')).toBeNull()
      expect(document.querySelector('main')).not.toHaveAttribute('inert')
      expect(learn()).toBe('2:20')                                                       // the real time at once
    } finally {
      vi.useRealTimers()
    }
  })

  it('shows the words the tutor named as chips, and a chip opens the usual look-up card', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'practice' }, { type: 'question', section: 'practice', text: null,
      kind: 'translate', title: 'Translate', n: 5, total: 8, warmup: false, bag: [], en: 'My leg hurts.' } as ServerEvent)
    await user.click(screen.getByRole('button', { name: 'Tutor' }))
    await play({ type: 'tutor', question: 'How do I say hurt?', answer: null },
      { type: 'tutor', question: 'How do I say hurt?', answer: 'Use 疼 (téng) after the body part, 腿.', hints: true,
        words: [{ word: '疼', pinyin: 'téng' }, { word: '腿', pinyin: 'tuǐ' }] })
    const chips = within(screen.getByRole('group', { name: 'Words to look up' }))
    expect(chips.getAllByRole('button').map((b) => b.textContent)).toEqual(['疼téng', '腿tuǐ'])
    await user.click(chips.getByRole('button', { name: 'Look up 疼' }))
    expect(sent.at(-1)).toEqual({ type: 'lookup', text: '疼' })
    await play({ type: 'lookup', text: '疼', result: { kind: 'word', word: '疼', pinyin: 'téng', meaning: 'adj: sore', status: 'deck',
      deck: 'review', example: null, keep: false, note: '' } })
    expect(chips.getByRole('button', { name: 'Look up 疼' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('dialog', { name: /Look-up/ })).toHaveTextContent('Tagged lookup and made due today.')
  })


  it('comes back to the same page after a reload, not to the first warm-up question', async () => {
    const result = { type: 'result', section: 'warmup', verdict: 'good', how: 'exact', yours: '对', answer: '对', better: '', reason: '',
      why: '', clean: false, claimed_clean: false } as ServerEvent
    const ask = (section: string, n: number) => ({ type: 'question', section, text: null, kind: 'translate', title: 'Translate',
      n, total: 2, warmup: section === 'warmup', bag: [], en: `${section} ${n}` }) as ServerEvent
    const lesson = [{ type: 'started' }, { type: 'section', key: 'intro' }, { type: 'line', section: 'intro', spans: [['', '📅 2026-12-27 · 4A-L05-T1']] },
      { type: 'section', key: 'warmup' }, ask('warmup', 1), result, ask('warmup', 2), { ...result }] as ServerEvent[]
    const user = userEvent.setup()
    location.hash = '#lesson'
    let { backend, play } = fake()
    const first = render(<App backend={backend} />)
    await play(...lesson, { type: 'section', key: 'reading' })
    await user.click(screen.getByRole('button', { name: 'Next question' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.click(screen.getByRole('button', { name: /Go on/ }))
    first.unmount();
    ({ backend, play } = fake())
    render(<App backend={backend} />)
    await play(...lesson, { type: 'section', key: 'reading' })
    expect(screen.queryByRole('region', { name: 'Question 1 of 2' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Warm-up done' })).toBeNull()
  })

  it('shows the learn time of the session and the step\'s time of its plan', async () => {
    const { backend, play } = fake()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'plan', minutes: { reading: 6 }, session: 55 }, { type: 'section', key: 'reading' },
      { type: 'clock', total: 750, key: 'reading', seconds: 125, running: false })
    expect(screen.getByRole('img', { name: '12:30 of 55 minutes' })).toBeInTheDocument()
    expect(document.querySelector('.learn-step')).toHaveTextContent('Reading 2:05 of 6 min')
    expect(screen.getByText('Not counting')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Pause the lesson' })).toBeDisabled()
  })



  it('takes O as "It’s already correct", when no text box is focused', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const fix = { type: 'question', section: 'practice', text: null, kind: 'fix', title: 'Correct the sentence', n: 1, total: 1,
      warmup: false, bag: [], sentence: '我每天在厨房做饭。', en: 'I cook in the kitchen every day.', word: '厨房' } as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'practice' }, fix,
      { ...question, id: 1, section: 'practice', text: 'The corrected sentence', choices: [], buttons: [] } as ServerEvent)
    await user.keyboard('{Escape}')                            // out of the sentence box: letters reach the buttons
    await user.keyboard('o')
    await vi.waitFor(() => expect(sent.filter((m) => m.type === 'answer')).toEqual([{ type: 'answer', id: 1, text: 'ok' }]))
  })

  it('takes ok, or the sentence left as it was, as "already correct", and answers a reply in its missing line', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const ask = (id: number) => ({ ...question, id, section: 'practice', text: 'Answer', choices: [],
      buttons: [{ label: 'skip', send: '', key: 'Enter' }] }) as ServerEvent
    const fix = { type: 'question', section: 'practice', text: null, kind: 'fix', title: 'Correct the sentence', n: 1, total: 3,
      warmup: false, bag: [], sentence: '我每天在厨房做饭。', en: 'I cook in the kitchen every day.', word: '厨房' } as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'practice' }, fix, ask(1))
    await user.click(screen.getByRole('button', { name: 'Check' }))                  // left as it was
    await play({ type: 'answered', id: 1, text: 'ok' }, { ...fix, n: 2 } as ServerEvent, ask(2))
    const line = screen.getByRole('textbox', { name: 'The sentence: edit it to fix it' })
    await user.clear(line)
    await user.type(line, 'ok{Enter}')
    await play({ type: 'answered', id: 2, text: 'ok' },
      { type: 'question', section: 'practice', text: null, kind: 'reply', title: 'Reply', n: 3, total: 3, warmup: false, bag: [],
        lines: [{ speaker: 'A', zh: '你去哪儿？' }, { speaker: 'B', zh: null }], en: "I'm going to the kitchen." } as ServerEvent, ask(3))
    await user.type(screen.getByRole('textbox', { name: 'The missing line' }), '我去厨房。{Enter}')
    await play({ type: 'dictation', text: '我去厨房。', slips: [] })
    expect(sent.filter((m) => m.type === 'answer').map((m) => m.type === 'answer' && m.text)).toEqual(['ok', 'ok', '我去厨房。'])
  })


  it('keeps the limits when asked to, and gives each step its time in the results', async () => {
    const { backend, sent, play } = fake()
    const user = userEvent.setup()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'anki' },
      { ...question, id: 1, section: 'anki', text: 'x', choices: [], buttons: [], data: { limits: { new: [10, 14], reviews: [100, 100], copy: true } } } as ServerEvent)
    expect(screen.getByRole('region', { name: 'Daily limits' })).toHaveTextContent('its own options preset')
    await user.click(screen.getByRole('button', { name: 'Keep' }))
    expect(sent).toEqual([{ type: 'answer', id: 1, text: 'n' }])
    await play({ type: 'answered', id: 1, text: 'n' }, { type: 'section', key: 'practice' },
      { type: 'question', section: 'practice', text: null, kind: 'translate', title: 'Translate', n: 1, total: 1, warmup: false, bag: [], en: 'x' },
      { type: 'result', section: 'practice', verdict: 'good', how: 'exact', yours: '对', answer: '对', better: '', reason: '', why: '', clean: false, claimed_clean: false },
      { type: 'clock', total: 600, key: 'practice', seconds: 420, running: false }, { type: 'section', key: 'finish' })
    await user.click(screen.getByRole('button', { name: 'Results' }))
    expect(screen.getByRole('button', { name: 'Practice: 1 of 1 right, 1 answered, 7 min' })).toBeInTheDocument()
  })


  it('colours the names in a question as the reading does, and writes a pattern\'s slot as a gap', async () => {
    const { backend, play } = fake()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    await play({ type: 'started' }, { type: 'section', key: 'reading' },
      { type: 'question', section: 'reading', text: null, kind: 'mcq', title: 'mcq', n: 1, total: 1, warmup: false, bag: [],
        q: '安妮点了什么？', options: ['李文的米饭', '牛肉面'], names: { 安妮: 'who2', 李文: 'name' } } as ServerEvent,
      { ...question, id: 1, section: 'reading', choices: ['A', 'B'] } as ServerEvent)
    expect(screen.getByText('安妮')).toHaveClass('s-who2')
    expect(screen.getByText('李文')).toHaveClass('s-name')
    expect(screen.getByRole('button', { name: /李文的米饭/ })).toHaveTextContent('李文的米饭')
    await play({ type: 'section', key: 'grammar' },
      { type: 'grammar', section: 'grammar', name: '各×各的', pattern: '', text: '4A-L05-T3', fragments: ['各', '各的'],
        sounds: [['各', 'gè']], meaning: 'Each their own.', structure: '', usage: [], examples: [], other_uses: '' } as ServerEvent)
    const title = within(screen.getByRole('article', { name: 'Grammar: 各×各的' })).getByRole('heading')
    expect(title).toHaveTextContent('各…各的')
    expect(title).not.toHaveTextContent('×')
  })

  it('closes a look-up on another page, and says which words of a phrase are new today', async () => {
    const { backend, play } = fake()
    location.hash = '#lesson'
    render(<App backend={backend} />)
    const mcq = (n: number) => ({ type: 'question', section: 'reading', text: null, kind: 'mcq', title: 'mcq', n, total: 2,
      warmup: false, bag: [], q: `问题${n}`, options: ['甲', '乙'] }) as ServerEvent
    await play({ type: 'started' }, { type: 'section', key: 'reading' }, mcq(1),
      { type: 'lookup', text: '常来聚餐', result: { kind: 'phrase', text: '常来聚餐', translation: 'often come to eat together',
        words: [{ word: '常', pinyin: 'cháng', gloss: 'often' }, { word: '聚餐', pinyin: 'jù cān', gloss: 'dine together', today: true }] } })
    const card = screen.getByRole('dialog', { name: 'Look-up: 常来聚餐' })
    expect(within(card).getByRole('button', { name: /聚餐/ })).toHaveTextContent("Today's new word")
    expect(within(card).getByRole('button', { name: /常/ })).not.toHaveTextContent("Today's new word")
    await play(mcq(2))
    expect(screen.queryByRole('dialog')).toBeNull()                                 // it was about the question before
  })

})
