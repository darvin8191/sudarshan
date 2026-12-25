/**
 * The previous close a change is measured from, for every row and tile that shows one (v0.26.0).
 *
 * Upstox gives one field for it, on every frame and quote. It is the close before the session only
 * while that session runs: after the close it moves on to the session's own close (a row then read
 * a confident 0.00%), a quote carries 0 there, and from about 09:00 it is yesterday's close while
 * a price that has not traded yet is still yesterday's own. So a change belongs to the session of
 * the price beside it, and nothing changes on a row but with its price:
 *
 * - While the exchange trades that is today's session, and the field of a frame received then is
 *   its base, also when the price stands on it (a true 0.00%). It is kept, on the phone too, for
 *   the evening and the next morning; a field that has moved on to the price never replaces it.
 * - While it is shut, the price's own trade says the session, or the exchange's last session when
 *   the instrument did not trade in it. The base kept from that session is used. Where none was
 *   seen, the field counts unless it is the price itself, until the last daily close before that
 *   session settles it (`useBaseReads.ts`).
 * - With no base there is no change, never a zero.
 *
 * `sudarshan/tests/previous_close_vectors.json` pins what a frame's field names, here and in
 * `sudarshan/journal/periods.py` (`cp_close`).
 */
import type { SymbolData } from '@/lib/MarketDataManager'
import { istDay, keyOf, usableClose } from '@/sudarshan/dashboard/live'
import type { Snapshot } from '@/sudarshan/watchlist/rows'

/** One frame or quote, as far as its previous close goes. */
export interface Reading {
  level: number | null
  prevClose: unknown
  /** The price's own trade (epoch ms); null when the reading does not say, as no quote does. */
  tradedAt: number | null
  /** When it was received (epoch ms). */
  at: number
  /** Whether the exchange was trading then; null while its hours are not known. */
  open: boolean | null
}

/**
 * A previous close, the session (its date in India) it is the base of, and how it was learnt: from
 * the session itself, from daily candles, or from the field while the market was shut.
 */
export interface Base {
  session: string
  close: number
  from: 'session' | 'candles' | 'shut'
}

const RANK: Record<Base['from'], number> = { session: 2, candles: 1, shut: 0 }
const IST_MS = 19_800_000
/** The cash market's pre-open, 09:00 to 09:15: the field has moved on to yesterday's close. */
const PRE_OPEN = [9 * 3_600_000, 9.25 * 3_600_000] as const
/** A frame this old, of an earlier day's trade, is not taken for one the open market sent. */
const FRESH_MS = 60_000

const positive = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null

function inPreOpen(at: number): boolean {
  const clock = (at + IST_MS) % 86_400_000
  return clock >= PRE_OPEN[0] && clock < PRE_OPEN[1]
}

/** The session a reading's previous close is the base of, or null when it says nothing. */
export function readBase({ level, prevClose, tradedAt, at, open }: Reading): Base | null {
  const close = positive(prevClose)
  if (close === null) return null
  const today = istDay(at)
  const traded = tradedAt === null ? null : istDay(tradedAt)
  const preOpen = open !== true && inPreOpen(at)
  if (open === true || (preOpen && traded === today))
    return { session: today, close, from: 'session' }
  // Shut: a quote names no day, the price itself is the session's own close, and in the pre-open
  // the field has moved on while this price has not.
  if (traded === null || close === level || preOpen) return null
  return { session: traded, close, from: 'shut' }
}

/** Which of two bases of one session stands: the better source; of one session's own, the newest. */
export function betterBase(held: Base, next: Base, level: number | null): Base {
  if (RANK[next.from] !== RANK[held.from]) return RANK[next.from] > RANK[held.from] ? next : held
  // In the session the newest frame is right, but for one that moved on to the price before the end.
  return next.from === 'session' && next.close !== level ? next : held
}

/**
 * The session the price shown belongs to. `ran` is the newest session known to have run on its
 * exchange: an instrument that did not trade in it stands where it stood. A quote alone says no
 * day: the day's facts do, when the caller has them (`openedToday`): today's session once it has
 * opened, else the one before today (`before:` and the day, whose date is not known).
 */
export function sessionOf({
  tradedAt,
  now,
  open,
  ran = null,
  openedToday = null,
}: {
  tradedAt: number | null
  now: number
  open: boolean | null
  ran?: string | null
  openedToday?: boolean | null
}): string | null {
  if (open === true) return istDay(now)
  if (tradedAt !== null) {
    const own = istDay(tradedAt)
    return ran !== null && ran > own ? ran : own
  }
  if (openedToday === null) return null
  return openedToday ? istDay(now) : `before:${istDay(now)}`
}

/** The day a session is of, or comes before. */
const dayOf = (session: string) => session.slice(-10)

/** The last daily close before `session`: what its change is measured from. Null without one. */
export function closeBefore(
  bars: ReadonlyArray<{ day: string; close: number | null }>,
  session: string
): number | null {
  const closes = bars
    .filter((bar) => bar.day < dayOf(session) && positive(bar.close) !== null)
    .sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0))
  // The session before a day is that of the last bar: its base is the close before it.
  return closes.at(session.startsWith('before:') ? -2 : -1)?.close ?? null
}

/** When the price in a cache line traded. A quote written into the line keeps the last tick's time. */
export function tradedAt(line: SymbolData | undefined): number | null {
  const at = positive(line?.data.last_trade_time) ?? positive(line?.data.ltt)
  if (at === null || line?.updateSource !== 'rest') return at
  return line.lastUpdate !== undefined && istDay(at) === istDay(line.lastUpdate) ? at : null
}

export const STORE_KEY = 'sudarshan-session-bases'
/** Instruments kept; the longest unchanged go first. */
export const MAX_KEPT = 600
/** Sessions kept for one instrument: the last one's base serves until its price is a new session's. */
const SESSIONS = 3
const SAVE_AFTER_MS = 1_000

/** An index trades with its exchange. */
const venueOf = (key: string) => key.split(':')[0].replace(/_INDEX$/, '')

/**
 * The bases this phone has seen, one store for the tab, so a tile, a row and a sheet of one
 * instrument agree. Each frame is judged once, by the market's state when it came.
 */
export class SessionBases {
  private held: Map<string, Base[]> | null = null
  private readonly ran = new Map<string, string>()
  private judged = new WeakMap<object, boolean | null>()
  private saving: ReturnType<typeof setTimeout> | null = null

  /** A cache line, as it stands now. */
  noteLine(key: string, line: SymbolData | undefined, open: boolean | null, now: number): void {
    if (!line || line.lastUpdate === undefined || !this.fresh(line, open)) return
    const stream = line.updateSource === 'websocket'
    const at = stream ? tradedAt(line) : null
    if (
      open === true &&
      now - line.lastUpdate > FRESH_MS &&
      (at === null || istDay(at) !== istDay(now))
    )
      return
    this.note(key, {
      level: positive(line.data.ltp),
      prevClose: line.data.prev_close,
      tradedAt: at,
      at: line.lastUpdate,
      open,
    })
  }

  /** A quote read over REST: it names a base only while the exchange trades. */
  noteQuote(key: string, snapshot: Snapshot | undefined, open: boolean | null, now: number): void {
    if (!snapshot || open !== true || !this.fresh(snapshot.quote, open)) return
    if (now - snapshot.at > FRESH_MS || this.of(key, istDay(now)) !== null) return
    const { ltp, prev_close } = snapshot.quote
    this.note(key, { level: ltp, prevClose: prev_close, tradedAt: null, at: snapshot.at, open })
  }

  note(key: string, reading: Reading): void {
    const traded = reading.tradedAt === null ? null : istDay(reading.tradedAt)
    const session = reading.open === true ? istDay(reading.at) : traded
    if (session !== null && reading.open !== null && (reading.open || !inPreOpen(reading.at))) {
      const venue = venueOf(key)
      if (session > (this.ran.get(venue) ?? '')) this.ran.set(venue, session)
    }
    const base = readBase(reading)
    if (base) this.keep(key, base, reading.level)
  }

  /** The last daily close before a session, read for it. */
  settle(key: string, session: string, close: number): void {
    this.keep(key, { session, close, from: 'candles' }, null)
  }

  of(key: string, session: string | null): Base | null {
    if (session === null) return null
    return (
      this.all()
        .get(key)
        ?.find((base) => base.session === session) ?? null
    )
  }

  /** The newest session known to have run on an instrument's exchange. */
  lastRan(key: string): string | null {
    return this.ran.get(venueOf(key)) ?? null
  }

  /** Forget everything, storage included. For tests. */
  reset(): void {
    if (this.saving !== null) clearTimeout(this.saving)
    this.saving = null
    this.held = null
    this.ran.clear()
    this.judged = new WeakMap()
    try {
      window.localStorage.removeItem(STORE_KEY)
    } catch {
      // storage refused: there is nothing to forget
    }
  }

  /** Whether an update has not been judged yet, or only while the market's hours were not known. */
  private fresh(update: object, open: boolean | null): boolean {
    const before = this.judged.get(update)
    if (before !== undefined && (before !== null || open === null)) return false
    this.judged.set(update, open)
    return true
  }

  private keep(key: string, base: Base, level: number | null): void {
    const all = this.all()
    const bases = all.get(key) ?? []
    const before = bases.find((each) => each.session === base.session)
    const next = before ? betterBase(before, base, level) : base
    if (before && next.close === before.close && next.from === before.from) return
    all.delete(key) // the newest change goes last, so the longest unchanged are dropped first
    all.set(
      key,
      [next, ...bases.filter((each) => each !== before)]
        .sort((a, b) => (dayOf(a.session) < dayOf(b.session) ? 1 : -1))
        .slice(0, SESSIONS)
    )
    for (const oldest of all.keys()) {
      if (all.size <= MAX_KEPT) break
      all.delete(oldest)
    }
    this.saving ??= setTimeout(() => this.save(), SAVE_AFTER_MS)
  }

  private all(): Map<string, Base[]> {
    if (this.held) return this.held
    this.held = new Map()
    try {
      const saved = JSON.parse(window.localStorage.getItem(STORE_KEY) ?? '{}') as unknown
      for (const [key, rows] of Object.entries((saved ?? {}) as Record<string, unknown>)) {
        if (!Array.isArray(rows)) continue
        const bases = rows.filter(
          (row): row is Base =>
            typeof row?.session === 'string' && positive(row.close) !== null && row.from in RANK
        )
        if (bases.length > 0) this.held.set(key, bases)
      }
    } catch {
      // storage refused or unreadable: this visit's memory is all there is
    }
    return this.held
  }

  private save(): void {
    this.saving = null
    try {
      window.localStorage.setItem(STORE_KEY, JSON.stringify(Object.fromEntries(this.all())))
    } catch {
      // kept in memory for the visit
    }
  }
}

export const sessionBases = new SessionBases()

/** What the change beside a price is measured from, and the session it is the change of. */
export interface ShownBase {
  close: number | null
  session: string | null
  /** The daily candles would settle it: no base is known, or one read while the market was shut. */
  ask: boolean
}

/** Note an instrument's newest frame and quote, and say what its change is measured from. */
export function baseShown({
  symbol,
  exchange,
  line,
  snapshot,
  open,
  now,
  openedToday = null,
}: {
  symbol: string
  exchange: string
  line: SymbolData | undefined
  snapshot: Snapshot | undefined
  open: boolean | null
  now: number
  openedToday?: boolean | null
}): ShownBase {
  const key = keyOf(symbol, exchange)
  sessionBases.noteLine(key, line, open, now)
  sessionBases.noteQuote(key, snapshot, open, now)
  const traded = tradedAt(line)
  const session = sessionOf({
    tradedAt: traded,
    now,
    open,
    ran: sessionBases.lastRan(key),
    openedToday,
  })
  const base = sessionBases.of(key, session)
  if (base) return { close: base.close, session, ask: base.from === 'shut' && open === false }
  const quote = snapshot?.quote
  // While the exchange trades a frame or the quote read brings one within moments: the candles are
  // asked only once a quote read just now has come without it, never at 09:15 for a whole list.
  const without = open === true && snapshot !== undefined && now - snapshot.at <= FRESH_MS
  return {
    close: usableClose(quote?.prev_close, quote?.ltp ?? null),
    session,
    ask: session !== null && (open === false || without),
  }
}
