import type { Span } from './protocol'

/** A question's text as spans, its names marked the way the lesson marks them: a speaker in their colour
 *  ("who2"), any other name grey ("name"). `names` comes with the question (web_screen.name_styles). */
export function named(text: string, names: Record<string, string> | undefined): Span[] {
  const found = Object.keys(names ?? {}).filter(Boolean).sort((a, b) => b.length - a.length)
  if (!names || found.length === 0) return [['', text]]
  const pattern = new RegExp(`(${found.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'g')
  return text.split(pattern).filter((piece) => piece !== '').map((piece) => [names[piece] ?? '', piece] as Span)
}
