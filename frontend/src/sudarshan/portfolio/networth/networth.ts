/**
 * The household's net worth moved by ticks (M7.41): the phone's copy of core/networth.py, held to it
 * by sudarshan/portfolio/tests/vectors/networth.json.
 *
 * The service says which parts there are and that no share or loan stands in two of them; this adds
 * them up for the family or for one member each time a price moves. A part that could not be read is
 * left out and named, its loans with it, never 0. The words for how old each part is are here too: a
 * listed share moves
 * with ticks, a fund has its NAV's day, and what the owner typed says "as entered on".
 */
import { clockOfInstant, dayOfInstant } from '../days'
import { dayText } from '../tab/format'
import type {
  AssetClass,
  Day,
  NetWorthFigures,
  NetWorthPart,
  NetWorthRow,
  Paise,
  TodayFigure,
} from '../types'
import { isHeld, rowFigures, tabToday } from '../valuation'

/** Whether a part is in the figure: it could be read, now or earlier. */
export const counted = (part: Pick<NetWorthPart, 'state'>): boolean => part.state !== 'unavailable'

/** The sums of one member's parts, or of every part (null): core/networth.py `figures`. */
export function figures(
  parts: readonly NetWorthPart[],
  memberId: number | null = null
): NetWorthFigures {
  const mine = parts.filter((part) => memberId === null || part.member_id === memberId)
  const kinds = new Map<AssetClass | '', number>()
  const members = new Map<number | null, [number, number]>()
  const todays: TodayFigure[] = []
  let unpriced = 0
  let sold = 0
  let soldBase = 0
  let soldUnknown = 0
  const add = (kind: AssetClass | '', paise: number) =>
    kinds.set(kind, (kinds.get(kind) ?? 0) + paise)
  for (const part of mine) {
    let assets = 0
    let owed = 0
    if (counted(part)) {
      owed = part.loans.reduce((sum, loan) => sum + loan.outstanding_paise, 0)
      if (part.cash_paise !== null) {
        assets += part.cash_paise
        add('cash', part.cash_paise)
      }
      for (const row of part.rows) {
        if (!isHeld(row)) continue
        const found = rowFigures(row)
        assets += found.value_paise
        add(row.known_class ? row.asset.asset_class : '', found.value_paise)
        if (!found.priced) unpriced += 1
        todays.push(found.today)
      }
      if (part.closed_today_paise === null) soldUnknown += 1
      else {
        sold += part.closed_today_paise
        soldBase += part.closed_today_base_paise
      }
    }
    const sums = members.get(part.member_id) ?? [0, 0]
    sums[0] += assets
    sums[1] += owed
    members.set(part.member_id, sums)
  }
  let today = tabToday(todays, {
    realised_paise: 0,
    income_paise: 0,
    fees_paise: 0,
    money_in_paise: 0,
    money_out_paise: 0,
    closed_today_paise: sold,
    closed_today_base_paise: soldBase,
  })
  if (today.state !== 'ok' && soldUnknown > 0) today = { ...today, state: 'unknown' }
  const sums = [...members.values()]
  const assets = sums.reduce((sum, each) => sum + each[0], 0)
  const loans = sums.reduce((sum, each) => sum + each[1], 0)
  return {
    assets_paise: assets,
    loans_paise: loans,
    net_paise: assets - loans,
    unpriced,
    today,
    sold_unknown: soldUnknown,
    missing: [...new Set(mine.filter((part) => !counted(part)).map((part) => part.name))],
    kinds: [...kinds.entries()]
      .filter(([, paise]) => paise !== 0)
      .sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
      .map(([key, paise]) => ({ key, paise })),
    members: [...members.entries()]
      .sort((a, b) => (a[0] ?? Number.MAX_SAFE_INTEGER) - (b[0] ?? Number.MAX_SAFE_INTEGER))
      .map(([member_id, [a, b]]) => ({
        member_id,
        assets_paise: a,
        loans_paise: b,
        net_paise: a - b,
      })),
  }
}

/** The names of what is held in more than one of the owner's own tabs: each tab counts as another
 *  account, so it is counted in each, and the page says so. */
export function inTwoTabs(parts: readonly NetWorthPart[]): string[] {
  const tabs = new Map<number, { name: string; ids: Set<number | null> }>()
  for (const part of parts) {
    if (part.key !== 'tab') continue
    for (const { asset, lines } of part.rows) {
      if (!lines.some((line) => line.qty_u !== 0)) continue
      const seen = tabs.get(asset.id) ?? { name: asset.name, ids: new Set() }
      seen.ids.add(part.tab_id)
      tabs.set(asset.id, seen)
    }
  }
  return [...tabs.values()].filter((one) => one.ids.size > 1).map((one) => one.name)
}

/** Every row of every part in one list, as the feed follows them. */
export const rowsOf = (parts: readonly NetWorthPart[]): NetWorthRow[] =>
  parts.flatMap((part) => part.rows)

/**
 * The parts with their rows as ticks moved them (`rows` in the order of `rowsOf`). A share at Upstox
 * keeps Upstox's own previous close, as the Holdings view measures its Today from it.
 */
export function partsNow(
  parts: readonly NetWorthPart[],
  rows: readonly NetWorthRow[]
): NetWorthPart[] {
  let at = 0
  return parts.map((part) => {
    const mine = rows.slice(at, at + part.rows.length)
    at += part.rows.length
    if (part.key !== 'shares') return { ...part, rows: mine }
    return {
      ...part,
      rows: mine.map((row, n) => ({
        ...row,
        price: { ...row.price, prev_close_u: part.rows[n].price.prev_close_u },
      })),
    }
  })
}

/** "on 1 Oct 2026", or "between 1 Oct 2026 and 20 Dec 2026". */
function onDays(days: readonly Day[]): string {
  const from = Math.min(...days)
  const to = Math.max(...days)
  return from === to ? `on ${dayText(from)}` : `between ${dayText(from)} and ${dayText(to)}`
}

export interface PartAge {
  /** What this much of the part is worth now. */
  paise: Paise
  words: string
  /** Typed or published some time ago: it does not move with prices. */
  still: boolean
}

/**
 * The part cut by how its prices come, each with its time. The amounts add up to the part's value.
 * `live`: ticks are arriving, so a share a tick has moved is real-time; when they have stopped it
 * is at the price of the last one, `tickAt`.
 */
export function agesOf(
  part: NetWorthPart,
  live: boolean,
  readRows: readonly NetWorthRow[],
  tickAt: number | null = null
): PartAge[] {
  if (!counted(part)) return []
  if (part.key === 'cash') {
    return [
      {
        paise: part.cash_paise ?? 0,
        words: part.read_at === null ? 'As last read' : `Read ${clockOfInstant(part.read_at)}`,
        still: false,
      },
    ]
  }
  const groups = { listed: 0, nav: 0, hand: 0, cost: 0 }
  const days = { nav: [] as Day[], hand: [] as Day[], listed: [] as Day[] }
  let moving = 0
  let shares = 0
  let oldest: number | null = null
  let unpriced = 0
  part.rows.forEach((row, n) => {
    if (!isHeld(row)) return
    const paise = rowFigures(row).value_paise
    if (row.price.price_u === null) {
      groups.cost += paise
      unpriced += 1
    } else if (row.price.basis === 'manual') {
      groups.hand += paise
      if (row.price.day !== null) days.hand.push(row.price.day)
    } else if (row.price.basis === 'nav') {
      groups.nav += paise
      if (row.price.day !== null) days.nav.push(row.price.day)
    } else {
      groups.listed += paise
      shares += 1
      if (readRows[n]?.price.price_u !== row.price.price_u) moving += 1
      if (row.price.day !== null) days.listed.push(row.price.day)
      if (row.price.at !== null) oldest = Math.min(oldest ?? row.price.at, row.price.at)
    }
  })
  const out: PartAge[] = []
  if (shares > 0) {
    let words = 'Shares at the last price known'
    if (live && moving > 0) words = 'Shares: real-time'
    else if (moving > 0 && tickAt !== null) words = `Shares at prices of ${clockOfInstant(tickAt)}`
    else if (part.key === 'shares' && part.read_at !== null) {
      words = `Read ${clockOfInstant(part.read_at)}`
    } else if (
      oldest !== null &&
      days.listed.every((day) => day === dayOfInstant(part.read_at ?? 0))
    ) {
      words = `Shares at prices of ${clockOfInstant(oldest)}`
    } else if (days.listed.length > 0) {
      words = `Shares at prices of ${dayText(Math.min(...days.listed))}`
    }
    out.push({ paise: groups.listed, words, still: false })
  }
  if (days.nav.length > 0) {
    const [from, to] = [Math.min(...days.nav), Math.max(...days.nav)]
    const words =
      from === to
        ? `Funds at the NAV of ${dayText(from)}`
        : `Funds at NAVs of ${dayText(from)} to ${dayText(to)}`
    out.push({ paise: groups.nav, words, still: true })
  }
  if (days.hand.length > 0) {
    out.push({ paise: groups.hand, words: `As entered ${onDays(days.hand)}`, still: true })
  }
  if (unpriced > 0) {
    out.push({
      paise: groups.cost,
      words: `${unpriced} holding${unpriced === 1 ? '' : 's'} at cost: no price yet`,
      still: true,
    })
  }
  return out
}

/** "A", "A and B", "A, B and C". */
export function listed(names: readonly string[]): string {
  return names.length < 2
    ? (names[0] ?? '')
    : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`
}
