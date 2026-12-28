import type { ResultData } from './protocol'

/** How each verdict is said, for icons and rows read aloud. */
export const VERDICT_LABELS: Record<ResultData['verdict'], string> = {
  good: 'Right', slip: 'Nearly right', bad: 'Wrong', skipped: 'Skipped', flagged: 'Flagged as a bad item',
}
