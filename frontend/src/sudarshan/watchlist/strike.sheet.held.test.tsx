/**
 * The strike sheet on a screen that reads the positions (v0.25.0, the v0.24.0 phone review's H1
 * on every sheet): a leg held in one product opens its ticket in that product and the sheet says
 * so, in the option chain's words; a leg not held, and any sheet on a screen that reads no
 * positions, opens exactly as before.
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { QuotesData } from '@/api/trading'
import { type HeldBook, HeldContext, type HeldMark } from '@/sudarshan/ticket/held'
import { rowView } from './rows'
import { type Legs, StrikeSheet } from './StrikeSheet'
import type { OrderRequest } from './SymbolSheet'
import type { LiveRow } from './useLiveRows'
import type { Contract } from './v2/types'

const NOW = Date.UTC(2026, 10, 16, 5, 12, 5)
const contract = (side: 'CE' | 'PE'): Contract => ({
  exchange: 'NFO',
  symbol: `TEST17NOV2625900${side}`,
  key: `NFO:TEST17NOV2625900${side}`,
  name: `TEST 25900 ${side}`,
  lot: 65,
  tick: 0.05,
  expiry: '2026-11-17',
  isin: null,
})
const live = (of: Contract, ltp: number): LiveRow => ({
  item: { id: 0, symbol: of.symbol, exchange: of.exchange, position: 0 },
  key: of.key,
  view: rowView({ quote: { ltp, prev_close: ltp - 2 } as QuotesData, at: NOW }, undefined),
  direction: null,
  stale: false,
  tickAt: null,
})
const legs: Legs = {
  ce: { contract: contract('CE'), live: live(contract('CE'), 142.35) },
  pe: { contract: contract('PE'), live: live(contract('PE'), 88.1) },
}
const orders: OrderRequest[] = []

function show(book: HeldBook | null) {
  const sheet = (
    <StrikeSheet
      title="TEST 25,900"
      detail="NFO · 17 Nov"
      chip="ATM"
      help={null}
      words={null}
      moved={null}
      strike={25_900}
      expiry="2026-11-17"
      legs={legs}
      lines={new Map()}
      chain={null}
      feed={{ connected: true, fallback: false, epoch: 1 }}
      now={NOW}
      marketOpen
      onClose={() => {}}
      onOrder={(order) => orders.push(order)}
    />
  )
  render(
    <MemoryRouter>
      {book ? <HeldContext.Provider value={book}>{sheet}</HeldContext.Provider> : sheet}
    </MemoryRouter>
  )
}
const marks = (entries: Record<string, HeldMark[]>) => new Map(Object.entries(entries))
const tap = (name: string) => {
  fireEvent.click(screen.getByRole('button', { name }))
  return orders.at(-1)
}
const words = () => document.querySelector('[data-strike-sheet]')?.textContent ?? ''
/** The request a leg not held opened before this change, to the byte. */
const AS_BEFORE = (side: 'CE' | 'PE', action: 'BUY' | 'SELL') => ({
  item: { id: 0, symbol: `TEST17NOV2625900${side}`, exchange: 'NFO', position: 0 },
  action,
  contract: { lotSize: 65, tickSize: 0.05 },
  product: 'MIS',
})

beforeEach(() => {
  orders.length = 0
  localStorage.clear()
  vi.restoreAllMocks()
})

describe('the strike sheet on a screen that reads the positions', () => {
  it('opens a leg held in one product in that product, and says so in the chain’s words', () => {
    show({
      marks: marks({ 'NFO:TEST17NOV2625900CE': [{ quantity: 65, product: 'NRML' }] }),
      unread: false,
    })
    expect(words()).toContain('You hold CE +65 (NRML): its ticket opens in NRML.')
    expect(tap('Sell CE')).toEqual({ ...AS_BEFORE('CE', 'SELL'), product: 'NRML' })
    expect(tap('Buy CE')).toEqual({ ...AS_BEFORE('CE', 'BUY'), product: 'NRML' })
    // The put is not held: its request is the one it always was.
    expect(tap('Sell PE')).toEqual(AS_BEFORE('PE', 'SELL'))
    expect(tap('Buy PE')).toEqual(AS_BEFORE('PE', 'BUY'))
  })

  it('says both products of a leg held in two, and opens it as every ticket opens', () => {
    show({
      marks: marks({
        'NFO:TEST17NOV2625900PE': [
          { quantity: 130, product: 'MIS' },
          { quantity: -65, product: 'NRML' },
        ],
      }),
      unread: false,
    })
    expect(words()).toContain(
      'You hold PE +130 (MIS) and −65 (NRML): its ticket opens in MIS as usual, so check the product.'
    )
    expect(tap('Sell PE')).toEqual(AS_BEFORE('PE', 'SELL'))
  })

  it('says what is not known while the positions are unread or still being read', () => {
    show({ marks: new Map(), unread: true })
    expect(words()).toContain(
      'Your positions could not be read just now, so check the product in the ticket.'
    )
    expect(tap('Sell CE')).toEqual(AS_BEFORE('CE', 'SELL'))
  })

  it('says the positions are still being read until the first read answers', () => {
    show({ marks: new Map(), unread: 'reading' })
    expect(words()).toContain(
      'Your positions are still being read, so check the product in the ticket.'
    )
  })

  it('says nothing of holdings with nothing held, and nothing on a screen that reads none', () => {
    show({ marks: new Map(), unread: false })
    expect(words()).not.toMatch(/You hold|positions/)
    expect(tap('Sell CE')).toEqual(AS_BEFORE('CE', 'SELL'))
  })

  it('opens exactly as before under no provider', () => {
    show(null)
    expect(words()).not.toMatch(/You hold|positions/)
    expect(tap('Sell CE')).toEqual(AS_BEFORE('CE', 'SELL'))
    expect(tap('Buy PE')).toEqual(AS_BEFORE('PE', 'BUY'))
  })
})
