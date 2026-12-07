/** Positions under their underlying (N11.5): the header, the subtotal and the way to the payoff. */
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import { type GroupedRow, PositionGroups } from './PositionGroups'

const MINUS = '−'
const row = (symbol: string, pnl: number | null, exchange = 'NFO'): GroupedRow => ({
  item: { symbol, exchange },
  pnl,
})

function show(rows: GroupedRow[]) {
  return render(
    <MemoryRouter>
      <ul aria-label="Open positions">
        <PositionGroups rows={rows}>
          {(each) => (
            <li key={each.item.symbol} data-position={each.item.symbol}>
              {each.item.symbol}
            </li>
          )}
        </PositionGroups>
      </ul>
    </MemoryRouter>
  )
}
const order = () =>
  [...document.querySelectorAll('ul[aria-label="Open positions"] > li')].map(
    (li) => li.getAttribute('data-position-group') ?? li.getAttribute('data-position')
  )

describe('positions grouped by underlying', () => {
  it('puts a header over an underlying with several positions: its count, subtotal and Payoff', () => {
    show([
      row('RELIANCE', 120, 'NSE'),
      row('NIFTY17NOV2625900CE', 1500),
      row('BANKNIFTY24NOV26FUT', -40),
      row('NIFTY17NOV2626000CE', -260),
      row('NIFTY24NOV26FUT', 0),
    ])
    // Derivatives first; inside a group the book's own order; one alone has no header.
    expect(order()).toEqual([
      'NIFTY',
      'NIFTY17NOV2625900CE',
      'NIFTY17NOV2626000CE',
      'NIFTY24NOV26FUT',
      'BANKNIFTY24NOV26FUT',
      'RELIANCE',
    ])
    expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent(
      'NIFTY · 3 positions · +₹1,240.00'
    )
    const payoff = screen.getByRole('link', { name: 'Payoff of your NIFTY positions' })
    expect(payoff).toHaveAttribute('href', '/options?view=payoff&x=NFO&u=NIFTY&from=positions')
    expect(payoff.className).toContain('min-h-12')
  })

  it('a loss carries its minus beside the colour, and an unknown figure is not a part sum', () => {
    const view = show([row('NIFTY17NOV2625900CE', -1500), row('NIFTY17NOV2626000CE', 260)])
    const heading = screen.getByRole('heading', { level: 3 })
    expect(heading).toHaveTextContent(`NIFTY · 2 positions · ${MINUS}₹1,240.00`)
    expect(heading.querySelector('[class*="--down)"]')?.textContent).toBe(`${MINUS}₹1,240.00`)
    view.unmount()
    show([row('NIFTY17NOV2625900CE', null), row('NIFTY17NOV2626000CE', 260)])
    expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent(
      'NIFTY · 2 positions · P&L not known'
    )
  })

  it('shares of one company in two products get a header and no Payoff', () => {
    show([row('SBIN', 10, 'NSE'), row('SBIN', -4, 'NSE')])
    expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent(
      'SBIN · 2 positions · +₹6.00'
    )
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('a book of single positions looks as it did: no header at all', () => {
    show([row('SBIN', 10, 'NSE'), row('NIFTY17NOV2625900CE', 5)])
    expect(document.querySelector('[data-position-group]')).toBeNull()
    expect(order()).toEqual(['NIFTY17NOV2625900CE', 'SBIN'])
  })
})
