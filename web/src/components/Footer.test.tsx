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

  it('links to the branch and commit the server runs, and shows neither when it does not know (the demo)', () => {
    const sha = 'df57757aaaabbbbccccddddeeeeffff0000111122'
    const { rerender } = render(<Footer live={{ branch: 'feature/AM-177_web-lesson', commit: 'df57757', sha }} />)
    expect(screen.getByRole('link', { name: 'feature/AM-177_web-lesson' })).toHaveAttribute('href', `${SOURCE}/tree/feature/AM-177_web-lesson`)
    expect(screen.getByRole('link', { name: 'df57757' })).toHaveAttribute('href', `${SOURCE}/commit/${sha}`)
    rerender(<Footer live={null} />)
    expect(screen.queryByRole('link', { name: 'df57757' })).toBeNull()
  })
})
