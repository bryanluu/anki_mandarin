import { diff, type Piece } from '../diff'
import type { QuestionData, ResultData } from '../protocol'

// Kinds whose answer is a sentence, where marking the differing characters helps. A letter (mcq) or a
// list of words (cloze) is just shown.
const SENTENCES = ['translate', 'reply', 'fix', 'rearrange', 'fill']
const CJK = /[\u3400-\u9fff]/

const LABEL: Record<ResultData['verdict'], string> = {
  good: 'right', slip: 'nearly', bad: 'wrong', skipped: 'skipped', flagged: 'flagged',
}

function Pieces({ pieces, mark }: { pieces: Piece[]; mark: 'extra' | 'missing' }) {
  return (
    <>
      {pieces.map((p, i) => (p.same ? <span key={i}>{p.text}</span> : <mark key={i} className={mark}>{p.text}</mark>))}
    </>
  )
}

/** How an answer was judged: yours and the answer on their own rows, the differences marked, then why. */
export function Feedback({ result, exercise }: { result: ResultData; exercise: QuestionData | null }) {
  const { verdict } = result
  const kind = exercise?.kind ?? ''
  // What to learn from: Qwen's correction of your sentence if it has one (it's closest to yours, so the
  // marks mean something), else the textbook's answer. The textbook's then follows in grey.
  // A letter is shown with its option: "B. 他想去北京"
  const letter = kind === 'mcq' ? 'ABCD'.indexOf(result.yours.toUpperCase()) : -1
  const yours = letter >= 0 && exercise?.options?.[letter] ? `${'ABCD'[letter]}. ${exercise.options[letter]}` : result.yours
  const target = result.better || result.answer
  const marked = (verdict === 'bad' || verdict === 'slip') && SENTENCES.includes(kind) && CJK.test(result.yours)
  const [mine, theirs] = marked ? diff(yours, target) : [[{ text: yours, same: true }], [{ text: target, same: true }]]
  const exact = verdict === 'good' && result.how === 'exact'
  const answered = verdict !== 'skipped' && verdict !== 'flagged'

  return (
    <div className={`feedback ${verdict}`} role="group" aria-label={`Your answer: ${LABEL[verdict]}`}>
      <dl className="rows">
        {answered && (
          <div className="row yours">
            <dt>
              <span className="mark" aria-hidden="true">{verdict === 'good' ? '✓' : verdict === 'slip' ? '~' : '✗'}</span> You · {LABEL[verdict]}
            </dt>
            <dd lang="zh"><Pieces pieces={mine} mark="extra" /></dd>
          </div>
        )}
        {verdict === 'skipped' && <p className="note">Skipped.</p>}
        {verdict === 'flagged' && <p className="note">Flagged as a bad item: not counted.</p>}
        {!exact && verdict !== 'good' && (
          <div className="row answer">
            <dt>{result.better ? 'Corrected' : 'Answer'}</dt>
            <dd lang="zh"><Pieces pieces={theirs} mark="missing" /></dd>
          </div>
        )}
        {(result.better || (verdict === 'good' && !exact)) && result.answer !== yours && (
          <div className="row textbook">
            <dt>Textbook</dt>
            <dd lang="zh">{result.answer}</dd>
          </div>
        )}
      </dl>
      {result.clean && verdict === 'bad' && <p className="note">The sentence was already correct.</p>}
      {result.reason && <p className="why"><b>Why:</b> {result.reason}</p>}
      {result.why && verdict !== 'good' && <p className="why"><b>Tip:</b> {result.why}</p>}
      {result.how === 'judge_failed' && <p className="note">Qwen couldn't judge this one, so it counts as wrong.</p>}
      {marked && (
        <p className="legend">
          <mark className="extra">red</mark> in yours, not in the answer · <mark className="missing">underlined</mark> missing from yours
        </p>
      )}
    </div>
  )
}
