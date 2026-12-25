import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Testing Library unmounts each test's page by itself only when Vitest's globals are on; they're off
// here (imports are explicit), so it's done by hand.
afterEach(cleanup)

// jsdom (the browser stand-in the tests run in) doesn't do layout, so it has no scrollIntoView.
Element.prototype.scrollIntoView = () => {}
