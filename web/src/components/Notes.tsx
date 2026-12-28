import { useState } from 'react'
import type { GrammarData, WordData } from '../protocol'

/** A Chinese example whose English shows only when tapped: read it first, then check. */
function Example({ zh, en, marks = [], negative }: { zh: string; en: string; marks?: string[]; negative?: string[] }) {
  const [open, setOpen] = useState(false)
  const body = <span lang="zh" className="example-zh">{marked(zh, marks, negative)}</span>
  if (!en) return <li className="example">{body}</li>
  return (
    <li className="example">
      <button type="button" className="example-toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {body}
        <span className={open ? 'example-en' : 'example-en closed'}>{open ? en : 'Tap to show the English'}</span>
      </button>
    </li>
  )
}

/** The text with each of `marks` (a grammar pattern's words) picked out; a pair's other form (`negative`) in its own colour. */
/** A pattern's slot (the textbook's ×, as in 各×各的) as a gap to fill, not a multiplication sign. */
function slots(text: string) {
  const parts = text.split('×')
  return parts.length === 1 ? text
    : parts.flatMap((part, i) => (i ? [<span key={i} className="slot" aria-label="a word">…</span>, part] : [part]))
}

function marked(text: string, marks: string[], negative: string[] = []) {
  const words = marks.filter(Boolean).sort((a, b) => b.length - a.length)
  if (!words.length) return slots(text)
  const escape = (w: string) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return text.split(new RegExp(`(${words.map(escape).join('|')})`)).map((part, i) =>
    i % 2 ? <mark key={i} className={negative.includes(part) ? 'pattern negative' : 'pattern'}>{part}</mark> : slots(part),
  )
}

function Examples({ items, marks, negative }: { items: { zh: string; en: string }[]; marks?: string[]; negative?: string[] }) {
  if (!items.length) return null
  const any = items.some((x) => x.en)
  return (
    <section className="note-part">
      <h4>Examples{any && <span className="aside"> · tap one for its English</span>}</h4>
      <ol className="examples">
        {items.map((x, i) => <Example key={i} zh={x.zh} en={x.en} marks={marks} negative={negative} />)}
      </ol>
    </section>
  )
}

/** A new word: the word, its pinyin and meanings, then examples, structure and note. */
export function WordCard({ data }: { data: WordData }) {
  return (
    <article className="note-card word-card" aria-label={`New word: ${data.word}`}>
      <p className="note-kicker">New words · {data.n} of {data.total}</p>
      <div className="word-head">
        <span className="word-hanzi" lang="zh">{data.word}</span>
        <span className="word-pinyin">{data.pinyin}</span>
        {data.context.map((c) => <span key={c} className="tag">{c}</span>)}
      </div>
      <dl className="meanings">
        {data.meanings.map((m, i) => (
          <div key={i}>
            <dt className="tag">{m.pos}</dt>
            <dd>{m.gloss}</dd>
          </div>
        ))}
      </dl>
      {data.structure && <p className="structure" lang="zh"><span className="label">Structure</span> {data.structure}</p>}
      <Examples items={data.examples} marks={[data.word]} />
      {data.note && <p className="word-note"><span className="label">Note</span> {data.note}</p>}
    </article>
  )
}

/** A grammar point: its pattern and how it sounds, what it means, its structure, examples and tips. */
export function GrammarNote({ data }: { data: GrammarData }) {
  return (
    <article className="note-card grammar-note" aria-label={`Grammar: ${data.name}`}>
      <p className="note-kicker">Grammar · {data.text}</p>
      <h3 className="grammar-name" lang="zh">{marked(data.name, data.fragments, data.negative)}</h3>
      {data.pattern && <p className="grammar-pattern" lang="zh">{data.pattern}</p>}
      {data.sounds.length > 0 && (
        <p className="grammar-sounds">
          {data.sounds.map(([w, p], i) => (
            <span key={w}>{i > 0 && ' · '}<span lang="zh">{w}</span> {p}</span>
          ))}
        </p>
      )}
      {data.meaning && <p className="grammar-meaning">{data.meaning}</p>}
      {data.structure && (
        <section className="note-part">
          <h4>Structure</h4>
          <p className="structure" lang="zh">{marked(data.structure, data.fragments, data.negative)}</p>
        </section>
      )}
      <Examples items={data.examples} marks={data.fragments} negative={data.negative} />
      {data.usage.length > 0 && (
        <section className="note-part">
          <h4>Tips</h4>
          <ul className="tips">{data.usage.map((u, i) => <li key={i}>{u}</li>)}</ul>
        </section>
      )}
      {data.other_uses && <p className="other-uses"><span className="label">Also</span> {data.other_uses}</p>}
    </article>
  )
}
