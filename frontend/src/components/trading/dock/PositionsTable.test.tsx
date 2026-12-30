/** The dock's position rows: which of them can be closed (SUDARSHAN E61). */
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@/test/test-utils'
import type { DockPosition } from './blotter'
import { PositionsTable } from './PositionsTable'

const position = (over: Partial<DockPosition>): DockPosition => ({
  symbol: 'GOLDBEES',
  exchange: 'NSE',
  product: 'CNC',
  quantity: -40,
  average_price: 100,
  ltp: 101,
  pnl: -40,
  pnlpercent: 0,
  ...over,
})

describe("the dock's positions", () => {
  it('offers no Close on shares sold out of the holdings, and says Sold', () => {
    render(
      <PositionsTable
        positions={[
          position({}),
          position({ symbol: 'SBIN', product: 'MIS' }),
          position({ symbol: 'TCS', quantity: 0 }),
        ]}
        onPick={vi.fn()}
        onClose={vi.fn()}
      />
    )
    expect(screen.getAllByRole('button', { name: /^Close / }).map((b) => b.ariaLabel)).toEqual([
      'Close MIS position in SBIN',
    ])
    expect(screen.getAllByText('Sold')).toHaveLength(1)
  })
})
