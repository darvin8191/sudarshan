/**
 * M1.11: a page that broke says so to a trader. The program's own words for the fault ("Cannot
 * read properties of undefined") go to the log, never on the page; and a page that breaks after
 * an order was sent does not say that nothing was sent.
 */
import { render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { reportClientError } from '@/utils/errorReporter'
import { ErrorBoundary } from './ErrorBoundary'

vi.mock('@/utils/errorReporter', () => ({ reportClientError: vi.fn() }))

const FAULT = "Cannot read properties of undefined (reading 'replace')"
function Broken(): never {
  throw new TypeError(FAULT)
}

beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => {
  vi.restoreAllMocks()
})

it('says what to do next, with the ways on, and keeps the fault for the log', () => {
  render(
    <ErrorBoundary>
      <Broken />
    </ErrorBoundary>
  )
  expect(screen.getByRole('heading', { name: 'This page could not be shown' })).toBeInTheDocument()
  expect(document.body).not.toHaveTextContent(/Cannot read|undefined|error/i)
  expect(document.body).toHaveTextContent(
    'If you had just sent an order, look at Orders before you send it again.'
  )
  expect(screen.getByRole('button', { name: 'Reload' })).toHaveClass('h-12')
  expect(screen.getAllByRole('link').map((link) => link.getAttribute('href'))).toEqual([
    '/orderbook',
    '/dashboard',
    '/admin/diagnostics',
  ])
  expect(reportClientError).toHaveBeenCalledWith(expect.objectContaining({ message: FAULT }))
})
