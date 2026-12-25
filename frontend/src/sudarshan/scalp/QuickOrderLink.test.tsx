import { act, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { beforeEach, expect, it } from 'vitest'
import { QuickOrderLink } from './QuickOrderLink'
import { changeSettings } from './setting'

const show = (underlying: string) =>
  render(
    <MemoryRouter>
      <QuickOrderLink underlying={underlying} expiry="2026-11-17" />
    </MemoryRouter>
  )

beforeEach(() => act(() => changeSettings({ reach: 'off' })))

it('is not on the option chain while the screen is off, and comes when it is turned on', () => {
  show('NIFTY')
  expect(screen.queryByRole('link')).toBeNull()
  act(() => changeSettings({ reach: 'analyze' }))
  expect(screen.getByRole('link', { name: 'Quick order' })).toHaveAttribute(
    'href',
    '/quick-order?u=NIFTY&expiry=2026-11-17'
  )
})

it('is only for the indices the screen buys', () => {
  act(() => changeSettings({ reach: 'on' }))
  show('RELIANCE')
  expect(screen.queryByRole('link')).toBeNull()
})
