// SUDARSHAN M7.20 (v0.26.0): futures and options in the owner's own tabs, the sums and the forms.
// The service pairs the entries (first in, first out, long and short); the phone only prices what
// is open as ticks arrive, by the service's own rule (`fo.pnl`), and turns what the owner types
// into the integers the service takes. A figure that is not known is null, never 0.

import type { LiveRowInput } from '../liveTab'
import {
  dayToInput,
  inputToDay,
  parsePrice,
  parseRupees,
  parseWhole,
  priceInput,
} from '../sheets/parse'
import type {
  FoBook,
  FoContract,
  FoContractInput,
  FoEntry,
  FoEntryInput,
  FoExchange,
  FoKind,
  FoPosition,
  HoldingLine,
  PriceInfo,
} from '../types'
import { lineValue } from '../valuation'

export const KIND_LABELS: Record<FoKind, string> = { FUT: 'Future', CE: 'Call', PE: 'Put' }
export const EXCHANGE_LABELS: Record<FoExchange, string> = { NFO: 'NSE F&O', BFO: 'BSE F&O' }

/** What the open units have made at a price: the service's `fo.pnl`, or null without a price. */
export function pnlOf(
  position: Pick<FoPosition, 'side' | 'qty_u' | 'opened_paise'>,
  priceU: number | null
): number | null {
  if (priceU === null) return null
  const now = lineValue({ qty_u: position.qty_u, cost_paise: 0 } as HoldingLine, priceU)
  return position.side === 'long' ? now - position.opened_paise : position.opened_paise - now
}

/** One open position as `useTabLive` prices it: one listed instrument and the units open. */
export interface FoRow extends LiveRowInput {
  position: FoPosition
  contract: FoContract
  price: PriceInfo
}

export function rowsOf(book: FoBook): FoRow[] {
  const contracts = new Map(book.contracts.map((c) => [c.id, c]))
  return book.positions
    .filter((p) => p.state === 'open')
    .flatMap((position) => {
      const contract = contracts.get(position.contract_id)
      if (contract === undefined) return []
      return [
        {
          position,
          contract,
          asset: {
            kind: 'listed' as const,
            exchange: contract.listed ? contract.exchange : null,
            symbol: contract.listed ? contract.symbol : null,
          },
          price: position.price,
          today_mode: 'none' as const,
          lines: [
            {
              account_id: position.account_id,
              qty_u: position.qty_u,
              open_qty_u: position.qty_u,
              cost_paise: position.opened_paise,
              in_today_paise: 0,
              out_today_paise: 0,
              over_year_qty_u: 0,
            },
          ],
        },
      ]
    })
}

/** The open positions together: what the ones with a price have made, and how many have none. */
export function totalOf(rows: readonly FoRow[]): { pnl: number | null; unpriced: number } {
  const known = rows.map((r) => pnlOf(r.position, r.price.price_u)).filter((p) => p !== null)
  return {
    pnl: known.length === 0 ? null : known.reduce((sum, p) => sum + p, 0),
    unpriced: rows.length - known.length,
  }
}

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`

/** "Long · 2 lots of 65" */
export function sideText(position: Pick<FoPosition, 'side' | 'lots'>, lotSize: number): string {
  const side = position.side === 'long' ? 'Long' : 'Short'
  return `${side} · ${count(position.lots, 'lot', 'lots')} of ${lotSize}`
}

// ---- a contract from the search ----
const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
const SYMBOL = /^([A-Z0-9&-]+?)(\d{2})([A-Z]{3})(\d{2})(?:(\d+(?:\.\d+)?)(CE|PE)|FUT)$/

/** What OpenAlgo's symbol says: NIFTY24DEC2624000CE is NIFTY, 24 Dec 2026, 24000, a call. */
export function contractOfSymbol(symbol: string): Omit<FoContractInput, 'exchange'> | null {
  const found = SYMBOL.exec(symbol)
  if (found === null) return null
  const month = MONTHS.indexOf(found[3]) + 1
  if (month === 0) return null
  const expiry = (2000 + Number(found[4])) * 10000 + month * 100 + Number(found[2])
  const strike = found[5] === undefined ? null : parsePrice(found[5])
  return {
    underlying: found[1],
    expiry,
    option_type: (found[6] as FoKind | undefined) ?? 'FUT',
    strike_u: strike,
  }
}

// ---- the form ----
export interface FoForm {
  exchange: FoExchange
  underlying: string
  expiry: string
  kind: FoKind
  strike: string
  lotSize: string
  side: 'BUY' | 'SELL'
  lots: string
  price: string
  date: string
  charges: string
  note: string
  accountId: number | null
}

export function emptyForm(today: number, accountId: number | null): FoForm {
  return {
    exchange: 'NFO',
    underlying: '',
    expiry: '',
    kind: 'CE',
    strike: '',
    lotSize: '',
    side: 'BUY',
    lots: '1',
    price: '',
    date: dayToInput(today),
    charges: '',
    note: '',
    accountId,
  }
}

export function formOf(entry: FoEntry, contract: FoContract): FoForm {
  return {
    exchange: contract.exchange,
    underlying: contract.underlying,
    expiry: dayToInput(contract.expiry),
    kind: contract.option_type,
    strike: contract.option_type === 'FUT' ? '' : priceInput(contract.strike_u),
    lotSize: String(contract.lot_size),
    side: entry.side,
    lots: String(entry.lots),
    price: priceInput(entry.price_u),
    date: dayToInput(entry.trade_date),
    charges: entry.charges_paise === 0 ? '' : (entry.charges_paise / 100).toFixed(2),
    note: entry.note ?? '',
    accountId: entry.account_id,
  }
}

/** The contract the form names, or null while a field is missing or is no number. */
export function contractInput(form: FoForm): FoContractInput | null {
  const expiry = inputToDay(form.expiry)
  const strike = form.kind === 'FUT' ? null : parsePrice(form.strike)
  const lotSize = form.lotSize.trim() === '' ? null : parseWhole(form.lotSize)
  if (form.underlying.trim() === '' || expiry === null) return null
  if (form.kind !== 'FUT' && (strike === null || strike === 0)) return null
  if (form.lotSize.trim() !== '' && lotSize === null) return null
  return {
    exchange: form.exchange,
    underlying: form.underlying.trim().toUpperCase(),
    expiry,
    option_type: form.kind,
    strike_u: strike,
    lot_size: lotSize,
  }
}

/** The purchase or the sale the form names, or null while a field is missing or is no number. */
export function entryInput(form: FoForm): FoEntryInput | null {
  const lots = parseWhole(form.lots)
  const price = parsePrice(form.price)
  const day = inputToDay(form.date)
  const charges = form.charges.trim() === '' ? 0 : parseRupees(form.charges)
  if (lots === null || price === null || price === 0 || day === null) return null
  if (charges === null || form.accountId === null) return null
  return {
    side: form.side,
    lots,
    price_u: price,
    trade_date: day,
    account_id: form.accountId,
    charges_paise: charges,
    note: form.note.trim() === '' ? null : form.note.trim(),
  }
}
