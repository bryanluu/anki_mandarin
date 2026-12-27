import type { ResultData } from '../protocol'
import { VERDICT_LABELS } from '../verdicts'


/** How an answer was judged, as an icon: a green tick, a half-filled yellow circle for nearly, a red cross,
 *  a grey dash for skipped, a flag for a bad item. */
export function VerdictIcon({ verdict, size = 22 }: { verdict: ResultData['verdict']; size?: number }) {
  return (
    <svg className={`verdict-icon ${verdict}`} width={size} height={size} viewBox="0 0 24 24" role="img" aria-label={VERDICT_LABELS[verdict]}>
      {verdict === 'good' && <><circle cx="12" cy="12" r="11" className="fill" /><path d="M6.5 12.5l3.5 3.5 7.5-8" className="mark" /></>}
      {verdict === 'slip' && <><circle cx="12" cy="12" r="10" className="ring" /><path d="M12 2a10 10 0 0 0 0 20z" className="fill" /></>}
      {verdict === 'bad' && <><circle cx="12" cy="12" r="11" className="fill" /><path d="M8 8l8 8M16 8l-8 8" className="mark" /></>}
      {verdict === 'skipped' && <><circle cx="12" cy="12" r="10" className="ring" /><path d="M8 12h8" className="dash" /></>}
      {verdict === 'flagged' && <path d="M6 21V4h10l-1.5 3.5L16 11H6" className="flag" />}
    </svg>
  )
}
