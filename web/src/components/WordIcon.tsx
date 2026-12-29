/** A word's place, as an icon after its pinyin: a sparkle for a word that isn't in the deck yet, a stack of cards
 *  for one that is. Shared by the look-up card and the tutor's word chips. */
export function WordIcon({ status }: { status: 'new' | 'deck' }) {
  return status === 'new' ? (
    <svg className="word-icon new" role="img" aria-label="New word" width="24" height="24" viewBox="0 0 24 24">
      <title>New word</title>
      <path d="M12 2.5l2.1 6.4 6.4 2.1-6.4 2.1L12 19.5l-2.1-6.4L3.5 11l6.4-2.1z" fill="currentColor" />
      <path d="M19 15.5l.9 2.6 2.6.9-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9z" fill="currentColor" />
    </svg>
  ) : (
    <svg className="word-icon deck" role="img" aria-label="In your deck" width="22" height="22" viewBox="0 0 24 24">
      <title>In your deck</title>
      <rect x="6" y="3" width="13" height="16" rx="2" fill="none" stroke="currentColor" strokeWidth="2" />
      <path d="M4 7v12a2 2 0 0 0 2 2h10" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}
