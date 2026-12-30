// SUDARSHAN P6 D6 (M7.41, M7.37): reading a shared portfolio through the viewer API, defensively.
//
// Assumed, since the contract types the two answers as `unknown`: the summary is the portfolio's
// own PortfolioSummary and a tab's view its own TabView (portfolio/types.ts), after the member's
// mask. As on the books (Y24) a field the mask removed is ABSENT and a null is not known yet:
// absent shows as Hidden, null as a dash, and neither is ever 0. Anything of a shape this reader
// does not know is left out, never guessed.
import { valuePaise } from '../portfolio/money'
import { dayText } from '../portfolio/tab/format'
import { holdingFigures, type MaskedHolding, paiseToRupees, totalOf } from './books'

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

/** A money field in paise as rupees: undefined when absent (hidden), null when not known. */
function rupeesAt(source: unknown, key: string): number | null | undefined {
  if (!isObject(source) || !(key in source)) return undefined
  const value = source[key]
  return typeof value === 'number' ? paiseToRupees(value) : null
}

export interface SharedFigures {
  value: number | null | undefined
  gain: number | null | undefined
  /** Today's change in rupees. */
  today: number | null | undefined
  /** Today's change as a share, as the service sent it. */
  todayPct: string | null | undefined
}

function todayOf(totals: Record<string, unknown>): Pick<SharedFigures, 'today' | 'todayPct'> {
  const figure = totals.today
  if (!isObject(figure)) return { today: undefined, todayPct: undefined }
  return {
    today: rupeesAt(figure, 'paise'),
    todayPct: 'pct' in figure ? (typeof figure.pct === 'string' ? figure.pct : null) : undefined,
  }
}

/** The totals of a live tab, or all of them hidden where the tab sends none. */
export function totalsOf(live: unknown): SharedFigures {
  const totals = isObject(live) && isObject(live.totals) ? live.totals : null
  if (!totals) return { value: undefined, gain: undefined, today: undefined, todayPct: undefined }
  return {
    value: rupeesAt(totals, 'value_paise'),
    gain: rupeesAt(totals, 'overall_gain_paise'),
    ...todayOf(totals),
  }
}

/**
 * The Upstox tab (v0.21.0 B1). Its figures are not a custom tab's `live` totals: the service
 * sends its holdings as the summary's `upstox` part (portfolio/types.ts `UpstoxSummary`), and its
 * tab view is an empty custom one. Reading either as a custom tab showed "Hidden" in the summary
 * and ₹0.00 as its value, whatever the member's privacy.
 */
export const isUpstoxTab = (tab: unknown): boolean =>
  isObject(tab) && (tab.kind === 'upstox' || tab.system === true)

const NOT_KNOWN: SharedFigures = { value: null, gain: null, today: null, todayPct: undefined }

/** The mutual funds held at Upstox (D27) beside the shares: none when they are not read or hidden. */
function fundRows(part: Record<string, unknown>): Record<string, unknown>[] {
  const funds = part.mutual_funds
  return isObject(funds) && Array.isArray(funds.data) ? funds.data.filter(isObject) : []
}

/** A fund's worth at its NAV: undefined when its units are hidden, null without a NAV. */
function fundValue(row: Record<string, unknown>): number | null | undefined {
  if (!('qty_u' in row)) return undefined
  const { qty_u: qty, last_price_u: nav } = row
  return typeof qty === 'number' && typeof nav === 'number'
    ? paiseToRupees(valuePaise(qty, nav))
    : null
}

/**
 * The Upstox tab's figures from its holdings, by the Holdings screen's own rules
 * (`holdingFigures`): a figure the member's mask hides in any row is hidden in the total, one not
 * known yet in any row is not known, and a part that is still being read or could not be read is
 * not known, never 0. As read: this screen is not real-time. The mutual funds held there are in the
 * value and the gain at their NAV; Today is the shares' alone, as a NAV is published once a day.
 */
export function upstoxFigures(part: unknown): SharedFigures {
  if (!isObject(part) || !Array.isArray(part.holdings)) return NOT_KNOWN
  if (part.state === 'reading' || part.state === 'unavailable') return NOT_KNOWN
  const readAt = typeof part.read_at === 'number' ? part.read_at : null
  const rows = part.holdings
    .filter(isObject)
    .map((row) => holdingFigures(row as unknown as MaskedHolding, undefined, readAt))
  return {
    value: totalOf([...rows.map((row) => row.value), ...fundRows(part).map(fundValue)]),
    gain: totalOf([
      ...rows.map((row) => row.pnl),
      ...fundRows(part).map((row) => rupeesAt(row, 'pnl_paise')),
    ]),
    today: totalOf(rows.map((row) => row.today)),
    todayPct: undefined, // the Upstox tab shows Today in rupees alone, as the owner's card does
  }
}

/** The Upstox tab's holdings by name, as a custom tab's are listed. */
export function upstoxHoldings(part: unknown): TabHolding[] {
  if (!isObject(part) || !Array.isArray(part.holdings)) return []
  const out: TabHolding[] = []
  for (const row of part.holdings) {
    if (!isObject(row)) continue
    const symbol = typeof row.symbol === 'string' ? row.symbol : null
    const name = typeof row.name === 'string' && row.name ? row.name : symbol
    if (!name) continue
    const key = typeof row.instrument_key === 'string' ? row.instrument_key : name
    out.push({ key, name, symbol, age: null, old: false })
  }
  for (const [at, row] of fundRows(part).entries()) {
    if (typeof row.name !== 'string' || !row.name) continue
    const age = typeof row.nav_day === 'number' ? `NAV of ${dayText(row.nav_day)}` : null
    out.push({ key: `fund-${at}`, name: row.name, symbol: null, age, old: false })
  }
  return out
}

/** The summary's entry for a tab: the part the service sent beside the tab. */
export function entryOf(summary: unknown, tabId: number): Record<string, unknown> | null {
  if (!isObject(summary) || !Array.isArray(summary.entries)) return null
  for (const entry of summary.entries) {
    if (isObject(entry) && isObject(entry.tab) && entry.tab.id === tabId) return entry
  }
  return null
}

export interface SummaryLine {
  id: number | null
  name: string
  figures: SharedFigures
}

/** One line per tab of the summary. A custom tab with no live part is a line of hidden figures. */
export function summaryLines(summary: unknown): SummaryLine[] {
  if (!isObject(summary) || !Array.isArray(summary.entries)) return []
  const lines: SummaryLine[] = []
  for (const entry of summary.entries) {
    if (!isObject(entry) || !isObject(entry.tab) || typeof entry.tab.name !== 'string') continue
    lines.push({
      id: typeof entry.tab.id === 'number' ? entry.tab.id : null,
      name: entry.tab.name,
      figures: isUpstoxTab(entry.tab) ? upstoxFigures(entry.upstox) : totalsOf(entry.live),
    })
  }
  return lines
}

/** A sum over lines: hidden when any is hidden, not known when any is not known. */
export function sumOf(
  lines: readonly SummaryLine[],
  pick: (figures: SharedFigures) => number | null | undefined
): number | null | undefined {
  let sum = 0
  for (const line of lines) {
    const value = pick(line.figures)
    if (value === undefined) return undefined
    if (value === null) return null
    sum += value
  }
  return sum
}

export interface TabHolding {
  key: string
  name: string
  symbol: string | null
  /**
   * How old the holding's price is, in the service's words ("Value from 1 Oct · 45 days old",
   * "NAV of 21 Oct"); null where it has nothing to say (a price moving with ticks). It is hidden
   * by no privacy category (`fresh` in privacy_fields.json: it carries no amount), so a member
   * who is shown no figures still reads it: an old number is never passed off as current.
   */
  age: string | null
  /** The service calls the price old: the line carries a clock icon and says so. */
  old: boolean
}

/** A row's `fresh` as the service sent it: a state and a sentence, anything else left out. */
function ageOf(row: Record<string, unknown>): Pick<TabHolding, 'age' | 'old'> {
  const fresh = row.fresh
  if (!isObject(fresh)) return { age: null, old: false }
  const words = typeof fresh.words === 'string' && fresh.words.trim() ? fresh.words.trim() : null
  return { age: words, old: fresh.state === 'old' }
}

export function holdingsOf(view: unknown): TabHolding[] {
  if (!isObject(view) || !Array.isArray(view.rows)) return []
  const out: TabHolding[] = []
  for (const row of view.rows) {
    if (!isObject(row) || !isObject(row.asset)) continue
    const { id, name, symbol } = row.asset
    if (typeof name !== 'string') continue
    out.push({
      key: String(id ?? name),
      name,
      symbol: typeof symbol === 'string' ? symbol : null,
      ...ageOf(row),
    })
  }
  return out
}

export interface Allocation {
  label: string
  holdings: number
  value: number | null | undefined
  pct: string | null | undefined
}

/** The tab's allocation by class, as the service sent it (the first split it names). */
export function allocationOf(view: unknown): Allocation[] {
  if (!isObject(view) || !isObject(view.allocation)) return []
  const split = Object.values(view.allocation).find(Array.isArray)
  if (!split) return []
  const out: Allocation[] = []
  for (const row of split as unknown[]) {
    if (!isObject(row) || typeof row.label !== 'string') continue
    out.push({
      label: row.label,
      holdings: typeof row.holdings === 'number' ? row.holdings : 0,
      value: rupeesAt(row, 'value_paise'),
      pct: 'pct' in row ? (typeof row.pct === 'string' ? row.pct : null) : undefined,
    })
  }
  return out
}
