import type { Live } from '../protocol'

// The footer of Bryan's other apps (the portfolio and Salad Bowl): the copyright and a link out, here to
// this app's code, for people who come to the demo from the portfolio.
export const SOURCE = 'https://github.com/bryanluu/anki_mandarin'
// Read once, when the page loads: a component should give the same output every render, and a clock
// read during render doesn't (the linter's "purity" rule).
const YEAR = new Date().getFullYear()

/** `live`: the branch and commit the server runs, so you can tell what you're testing, each a link to it on GitHub.
    The demo has none, so it shows neither. */
export function Footer({ live }: { live?: Live | null }) {
  return (
    <footer className="footer">
      <a className="footer__link" href={SOURCE} target="_blank" rel="noopener noreferrer">
        {/* A link that opens a new tab says so, for screen readers (the portfolio's NewTabHint). JSX drops
            the line break before it, so the space is written out: {' '}. */}
        <span aria-hidden="true" className="footer__icon">{'</>'}</span> Source{' '}
        <span className="visually-hidden">(opens in a new tab)</span>
      </a>
      <span>© {YEAR} Bryan Luu</span>
      {live && (
        <span className="footer__live" aria-label="Live">
          <a href={`${SOURCE}/tree/${live.branch}`} target="_blank" rel="noopener noreferrer">{live.branch}</a>
          {' · '}
          <a href={`${SOURCE}/commit/${live.sha}`} target="_blank" rel="noopener noreferrer">{live.commit}</a>
        </span>
      )}
    </footer>
  )
}
