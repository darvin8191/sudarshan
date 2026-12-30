/** M7.1 (E61): the Upstox tab's positions, in words: shares sold out of the holdings are no short. */
import { describe, expect, it } from 'vitest'
import { render, screen } from '@/test/test-utils'
import type { UpstoxPart, UpstoxPosition } from '../types'
import { PositionsView } from './PositionsView'
import type { UpstoxLive } from './useUpstoxLive'

const LIVE: UpstoxLive = {
  ticks: new Map(),
  directions: new Map(),
  line: { kind: 'closed' },
  now: 0,
  stale: () => false,
}

const position = (over: Partial<UpstoxPosition>): UpstoxPosition =>
  ({
    instrument_key: `X|${over.symbol}`,
    exchange: 'NSE',
    symbol: 'GOLDBEES',
    name: 'GOLDBEES',
    product: 'D',
    side: 'sold',
    qty_u: -40_000_000,
    avg_price_u: 0,
    last_price_u: 100_000_000,
    close_price_u: null,
    multiplier: 1,
    pnl_paise: 0,
    realised_paise: 0,
    unrealised_paise: 0,
    value_paise: 0,
    ...over,
  }) as UpstoxPosition

describe("the Upstox tab's positions", () => {
  it('says Sold of delivery shares below zero, Short of a sold option, Long of a bought one', () => {
    const rows = [
      position({}),
      position({ symbol: 'SYNTH', exchange: 'NFO', side: 'short', qty_u: -65_000_000 }),
      position({ symbol: 'SBIN', product: 'I', side: 'long', qty_u: 5_000_000 }),
    ]
    const part = { data: rows, read_at: null } as unknown as UpstoxPart<UpstoxPosition[]>
    render(<PositionsView positions={part} mtf={undefined} live={LIVE} />)
    const said = screen.getAllByRole('listitem').map((item) => item.textContent ?? '')
    expect(said.map((text) => /(Sold|Short|Long) \d+/.exec(text)?.[0])).toEqual([
      'Sold 40',
      'Short 65',
      'Long 5',
    ])
  })
})
