import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Footer, SOURCE } from './Footer'

describe('Footer', () => {
  it("links to the app's code in a new tab, and says so", () => {
    render(<Footer />)
    const link = screen.getByRole('link', { name: 'Source (opens in a new tab)' })
    expect(link).toHaveAttribute('href', SOURCE)
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer') // the new tab can't reach back into this one
  })

  it('shows the copyright for this year', () => {
    render(<Footer />)
    expect(screen.getByText(`© ${new Date().getFullYear()} Bryan Luu`)).toBeInTheDocument()
  })

  it('says which branch and commit the server runs, and nothing when it does not know', () => {
    const { rerender } = render(<Footer live={{ branch: 'feature/AM-177_web-lesson', commit: 'df57757' }} />)
    expect(screen.getByText('feature/AM-177_web-lesson · df57757')).toBeInTheDocument()
    rerender(<Footer live={null} />)
    expect(screen.queryByText(/·/)).toBeNull()
  })
})
