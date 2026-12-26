// Which characters of your answer aren't in the right one, and which of the right one are missing from yours.
//
// A longest-common-subsequence diff, character by character: answers are short sentences, so the
// O(n·m) table is tiny. Punctuation never counts as a difference (，or 。 is no mistake the judge cares
// about), so it's left unmarked on both sides.

export interface Piece {
  text: string
  /** In both answers (or punctuation): drawn plainly. Otherwise marked. */
  same: boolean
}

const PUNCTUATION = /[\s\p{P}\p{S}]/u

export function diff(yours: string, right: string): [Piece[], Piece[]] {
  const a = [...yours]
  const b = [...right]
  // longest[i][j]: the longest common subsequence of a[i..] and b[j..]
  const longest = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0))
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      longest[i][j] = a[i] === b[j] ? longest[i + 1][j + 1] + 1 : Math.max(longest[i + 1][j], longest[i][j + 1])
    }
  }
  const mine: [string, boolean][] = []
  const theirs: [string, boolean][] = []
  let i = 0
  let j = 0
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      mine.push([a[i++], true])
      theirs.push([b[j++], true])
    } else if (j >= b.length || (i < a.length && longest[i + 1][j] >= longest[i][j + 1])) {
      mine.push([a[i], PUNCTUATION.test(a[i++])])
    } else {
      theirs.push([b[j], PUNCTUATION.test(b[j++])])
    }
  }
  return [join(mine), join(theirs)]
}

/** Runs of characters that are alike, as pieces. */
function join(chars: [string, boolean][]): Piece[] {
  const pieces: Piece[] = []
  for (const [c, same] of chars) {
    const last = pieces.at(-1)
    if (last && last.same === same) last.text += c
    else pieces.push({ text: c, same })
  }
  return pieces
}
