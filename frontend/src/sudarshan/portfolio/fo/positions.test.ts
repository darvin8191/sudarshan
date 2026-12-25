/** M7.20 (v0.26.0): what an open position has made, and a contract read from its symbol or typed. */
import { describe, expect, it } from 'vitest'
import type { FoBook, FoContract, FoPosition } from '../types'
import {
  contractInput,
  contractOfSymbol,
  emptyForm,
  entryInput,
  pnlOf,
  rowsOf,
  sideText,
  totalOf,
} from './positions'

const P = 10_000
const LONG = { side: 'long', qty_u: 65_000_000, opened_paise: 780_000 } as const
const SHORT = { side: 'short', qty_u: 500_000_000, opened_paise: 75_000_000 } as const

describe('what a position has made', () => {
  it('is the service’s sum, both ways', () => {
    // 65 bought at 120 and now 135.50: 65 x 15.50. 500 sold at 1,500 and now 1,480: 500 x 20.
    expect(pnlOf(LONG, 1_355_000)).toBe(100_750)
    expect(pnlOf(SHORT, 1480 * P)).toBe(1_000_000)
    expect(pnlOf(LONG, 0)).toBe(-780_000)
  })

  it('is not known without a price, and never 0', () => {
    expect(pnlOf(LONG, null)).toBeNull()
  })

  it('adds up only what is known, and counts the rest', () => {
    const position = (more: object) =>
      ({
        contract_id: 1,
        account_id: 1,
        state: 'open',
        price: { price_u: null },
        ...more,
      }) as unknown as FoPosition
    const book = {
      contracts: [{ id: 1, listed: true, exchange: 'NFO', symbol: 'X' } as FoContract],
      positions: [
        position({ ...LONG, price: { price_u: 1_355_000 } }),
        position({ ...SHORT, account_id: 2 }),
        position({ ...LONG, account_id: 3, state: 'to_settle' }),
      ],
    } as FoBook
    const rows = rowsOf(book)
    expect(rows).toHaveLength(2) // the one to settle is not priced
    expect(totalOf(rows)).toEqual({ pnl: 100_750, unpriced: 1 })
    expect(totalOf([rows[1]])).toEqual({ pnl: null, unpriced: 1 })
    expect(totalOf([])).toEqual({ pnl: null, unpriced: 0 })
  })

  it('says its side and its lots', () => {
    expect(sideText({ side: 'long', lots: 1 }, 65)).toBe('Long · 1 lot of 65')
    expect(sideText({ side: 'short', lots: 3 }, 500)).toBe('Short · 3 lots of 500')
  })
})

describe('a contract from its symbol', () => {
  it.each([
    ['NIFTY24DEC2624000CE', ['NIFTY', 20261224, 'CE', 24000 * P]],
    ['VEDL25APR24292.5PE', ['VEDL', 20240425, 'PE', 2_925_000]],
    ['RELIANCE31DEC26FUT', ['RELIANCE', 20261231, 'FUT', null]],
    ['NIFTYNXT5029OCT26FUT', ['NIFTYNXT50', 20261029, 'FUT', null]],
    ['M&M29OCT263000CE', ['M&M', 20261029, 'CE', 3000 * P]],
  ])('%s', (symbol, want) => {
    const got = contractOfSymbol(symbol)
    expect([got?.underlying, got?.expiry, got?.option_type, got?.strike_u]).toEqual(want)
  })

  it('is none for a share or a word', () => {
    for (const other of ['RELIANCE', 'NIFTY', 'TATAFUT', 'NIFTY24XYZ26FUT', ''])
      expect(contractOfSymbol(other)).toBeNull()
  })
})

describe('the form', () => {
  const typed = {
    ...emptyForm(20261222, 4),
    underlying: ' nifty ',
    expiry: '2026-12-24',
    strike: '24,000',
    price: '120.25',
    charges: '40.50',
    lots: '2',
  }

  it('becomes the integers the service takes', () => {
    expect(contractInput(typed)).toEqual({
      exchange: 'NFO',
      underlying: 'NIFTY',
      expiry: 20261224,
      option_type: 'CE',
      strike_u: 24000 * P,
      lot_size: null, // left to today's list of contracts
    })
    expect(entryInput(typed)).toEqual({
      side: 'BUY',
      lots: 2,
      price_u: 1_202_500,
      trade_date: 20261222,
      account_id: 4,
      charges_paise: 4050,
      note: null,
    })
  })

  it('a future has no strike, and a missing or bad field sends nothing', () => {
    expect(contractInput({ ...typed, kind: 'FUT', strike: 'x' })?.strike_u).toBeNull()
    expect(contractInput({ ...typed, strike: '' })).toBeNull()
    expect(contractInput({ ...typed, expiry: '' })).toBeNull()
    expect(contractInput({ ...typed, lotSize: '0' })).toBeNull()
    expect(entryInput({ ...typed, price: '0' })).toBeNull()
    expect(entryInput({ ...typed, lots: '1.5' })).toBeNull()
    expect(entryInput({ ...typed, charges: 'forty' })).toBeNull()
    expect(entryInput({ ...typed, accountId: null })).toBeNull()
  })
})
