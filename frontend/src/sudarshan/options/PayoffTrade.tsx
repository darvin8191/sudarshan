/**
 * Under a payoff of picked legs (M11.7, N11.3): the margin for all the legs together, and "Trade
 * the legs".
 *
 * The margin is the app's own calculator (`POST /api/v1/margin`) asked once for the whole list, so
 * a hedge is priced with what it hedges. It is read when the legs, their sides or their lots
 * change, 400 ms after the last change and one read at a time, never on a tick and never on a
 * timer: it is not market data. What could not be read says "not read", never ₹0. The line only
 * informs; nothing waits for it. v0.25.0: each leg is priced in the product its ticket will open
 * with, a held leg in its own (`ticket/held.ts`), so the positions are read with the payoff
 * (`PickedLegsTrade`), and the margin once they have answered.
 *
 * "Trade the legs" is an entry point, not an order path: it opens the app's existing order ticket
 * for one leg at a time, every bought leg before any sold one. Each ticket is opened by its own
 * tap and sends only from its own Place; closing it with Place never pressed skips that leg. The
 * ticket is a history entry, so the phone's Back closes it and stays on the payoff. No order code
 * here.
 *
 * A leg whose Place was pressed and got no answer, or an answer that may have reached the broker,
 * reads "Not confirmed: check Orders" (v0.23.0 review H1), never "Skipped": its ticket closes so
 * Place is not pressed on top of it, and the next leg is not offered until the trader says to go
 * on. What a run placed is kept for the visit, so a second run of the same legs says which were
 * placed already and when (review M3).
 */
import { TriangleAlert, Wallet } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { apiClient } from '@/api/client'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import { formatRupees } from '@/sudarshan/dashboard/format'
import { type HeldBook, heldTicket } from '@/sudarshan/ticket/held'
import { MARGIN_SETTLE_MS, readAvailable } from '@/sudarshan/ticket/MarginLine'
import { useHeldTickets } from '@/sudarshan/ticket/useHeldTickets'
import { legWords, type MarginRow, marginRows, type PayoffLeg, tradeOrder } from './payoff'
import { useSheets } from './sheets'

const READ_TIMEOUT_MS = 10_000

/** The margin the legs need together, or null when it could not be read. */
export async function readLegsMargin(apiKey: string, rows: MarginRow[]): Promise<number | null> {
  try {
    const response = await apiClient.post(
      '/margin',
      { apikey: apiKey, positions: rows },
      { timeout: READ_TIMEOUT_MS }
    )
    const body = response.data as { status?: unknown; data?: { total_margin_required?: unknown } }
    if (body?.status !== 'success') return null
    const raw = body.data?.total_margin_required
    const needed = typeof raw === 'string' ? Number(raw) : raw
    return typeof needed === 'number' && Number.isFinite(needed) && needed >= 0 ? needed : null
  } catch {
    return null
  }
}

export function MarginAll({
  apiKey,
  legs,
  sandbox,
  held,
}: {
  apiKey: string | null
  legs: readonly PayoffLeg[]
  sandbox: boolean
  /**
   * v0.25.0: the positions, for the product each leg's ticket opens with; absent, every leg is
   * priced in the ticket's own rule. While they are first read, the margin waits for them.
   */
  held?: HeldBook | null
}) {
  const rows = marginRows(legs, (leg) => heldTicket(held ?? null, leg.symbol, leg.exchange).product)
  // Sides, lots and products: a price is not in it, so a tick asks nothing.
  const key = JSON.stringify(rows)
  const ready = apiKey !== null && rows.length > 0
  const waiting = held?.unread === 'reading'
  const [margin, setMargin] = useState<{ key: string; value: number | null } | null>(null)
  const [available, setAvailable] = useState<number | null | 'reading'>('reading')
  const latest = useRef({ apiKey, rows, key })
  useLayoutEffect(() => {
    latest.current = { apiKey, rows, key }
  })
  const alive = useRef(true)
  const reading = useRef(false)
  const again = useRef(false)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  useEffect(() => {
    if (apiKey === null) return
    let current = true
    setAvailable('reading')
    void readAvailable(apiKey).then((value) => {
      if (current) setAvailable(value)
    })
    return () => {
      current = false
    }
  }, [apiKey])

  // biome-ignore lint/correctness/useExhaustiveDependencies: `key` stands for the whole list
  useEffect(() => {
    if (!ready || waiting) return
    const timer = setTimeout(async () => {
      if (reading.current) {
        again.current = true
        return
      }
      reading.current = true
      try {
        do {
          again.current = false
          const asked = latest.current
          if (asked.apiKey === null || asked.rows.length === 0) break
          const value = await readLegsMargin(asked.apiKey, asked.rows)
          if (!alive.current) return
          setMargin({ key: asked.key, value })
        } while (again.current)
      } finally {
        reading.current = false
      }
    }, MARGIN_SETTLE_MS)
    return () => clearTimeout(timer)
  }, [key, ready, waiting])

  const fresh = margin !== null && margin.key === key
  const needed = !ready
    ? '-'
    : fresh
      ? margin.value === null
        ? 'not read'
        : formatRupees(margin.value)
      : margin?.value != null
        ? formatRupees(margin.value)
        : 'reading'
  const funds =
    available === 'reading' ? 'reading' : available === null ? 'not read' : formatRupees(available)
  return (
    <p
      data-payoff-margin={fresh ? 'read' : 'reading'}
      className="flex items-start gap-2 rounded-lg bg-[color:var(--surface-2)] px-3 py-2 text-sm"
    >
      <Wallet aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <span className="min-w-0">
        <span className="text-[color:var(--text-secondary)]">
          {legs.length > 1 ? 'Margin for all legs together ' : 'Margin for this leg '}
        </span>
        <span className="font-semibold">{needed}</span>
        {ready && !fresh && margin?.value != null && (
          <span className="text-[color:var(--text-tertiary)]"> updating</span>
        )}
        <span className="text-[color:var(--text-secondary)]">
          {sandbox ? ' · available in the sandbox ' : ' · available '}
        </span>
        <span className="font-semibold">{funds}</span>
      </span>
    </p>
  )
}

/**
 * What became of a leg's ticket. `unconfirmed`: Place was pressed and the order may have reached
 * the broker (no answer, or one the app could not confirm). `refused`: the app said no before
 * anything was sent. `skipped`: closed with Place never pressed.
 */
export type Outcome = 'placed' | 'skipped' | 'unconfirmed' | 'refused'
const OUTCOME_WORDS: Record<Outcome, string> = {
  placed: 'Placed: see Orders for what became of it',
  skipped: 'Skipped: no order sent',
  unconfirmed: 'Not confirmed: check Orders before placing this leg again',
  refused: 'Not placed: the order was refused',
}

/** What earlier runs of the same legs placed, or may have placed, and when: kept for the visit. */
type Earlier = Record<string, { outcome: 'placed' | 'unconfirmed'; at: number }>
const remembered = new Map<string, Earlier>()

/** Tests only: forget what earlier runs placed. */
export function resetTradeMemoryForTests(): void {
  remembered.clear()
}

const clock = (at: number): string =>
  new Date(at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })

const earlierWords = (was: Earlier[string]): string =>
  was.outcome === 'placed'
    ? `placed at ${clock(was.at)} already`
    : `sent at ${clock(was.at)}, not confirmed`

const BUTTON =
  'inline-flex min-h-12 items-center justify-center rounded-[0.875rem] px-4 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring'

export function TradeLegs({
  legs,
  sandbox,
  apiKey = null,
  held,
}: {
  legs: readonly PayoffLeg[]
  sandbox: boolean
  /** For the positions read of a run (v0.25.0); without it nothing is read. */
  apiKey?: string | null
  /** v0.25.0: the positions the screen has read already (`PickedLegsTrade`): none read here. */
  held?: HeldBook | null
}) {
  const ordered = tradeOrder(legs)
  const of = `${sandbox ? 'sandbox' : 'broker'}:${ordered.map((leg) => `${leg.key}*${leg.side * leg.lots}`).join(',')}`
  const [run, setRun] = useState<{
    of: string
    done: Record<string, Outcome>
    /** The not-confirmed legs the trader has said to go on past. */
    past: readonly string[]
    /** What earlier runs had placed when this one began. */
    earlier: Earlier
  } | null>(null)
  // The ticket is a history entry, as every sheet of the options page is: Back closes it.
  const sheets = useSheets()
  const open = sheets.sheet?.sheet === 'payoffLeg' ? sheets.sheet.key : null
  /** What the open ticket's Place came to, if it was pressed: set by the ticket's own callbacks. */
  const result = useRef<{ key: string; outcome: Outcome | 'sending' } | null>(null)
  // Other legs are another set: what was placed or skipped of the old one is not carried over.
  const mine = run !== null && run.of === of ? run : null
  const next = mine ? (ordered.find((leg) => !(leg.key in mine.done)) ?? null) : null
  const ticket = ordered.find((leg) => leg.key === open) ?? null
  // v0.25.0: an order on something already held uses its product (`ticket/held.ts`). A picked
  // leg the positions show held in one product opens its ticket in it, and the ticket says so;
  // decided as the ticket opens, never changed under it. Not held: the ticket's own rule. The
  // positions are read once a run is started (then after an order event, on a reconnect and on
  // return), never for a payoff that is only looked at.
  const own = useHeldTickets({ apiKey, enabled: run !== null && held === undefined })
  const book = held === undefined ? own.book : held
  const openedWith = useRef<{
    key: string
    product: string | undefined
    note: string | undefined
  }>(null)
  if (!ticket) openedWith.current = null
  else if (openedWith.current?.key !== ticket.key)
    openedWith.current = { key: ticket.key, ...heldTicket(book, ticket.symbol, ticket.exchange) }
  // A leg that may be at the broker: the next is not offered until the trader says to go on.
  const unsure = mine
    ? ordered.filter((leg) => mine.done[leg.key] === 'unconfirmed' && !mine.past.includes(leg.key))
    : []
  const before = remembered.get(of) ?? {}
  const beforeCount = Object.keys(before).length

  const start = (leg: PayoffLeg) => {
    result.current = null
    sheets.open({ sheet: 'payoffLeg', key: leg.key })
  }
  const settle = (key: string, outcome: Outcome, late = false) => {
    if (outcome === 'placed' || outcome === 'unconfirmed') {
      remembered.set(of, { ...(remembered.get(of) ?? {}), [key]: { outcome, at: Date.now() } })
    }
    setRun((current) =>
      current === null || current.of !== of || (!late && key in current.done)
        ? current
        : { ...current, done: { ...current.done, [key]: outcome } }
    )
  }
  // However the ticket closed (its own button, Place, the phone's Back), the leg is settled once.
  const was = useRef<string | null>(null)
  useEffect(() => {
    const closed = was.current
    was.current = open
    if (closed === null || open !== null) return
    const came = result.current?.key === closed ? result.current.outcome : null
    // Closed while its Place was still on its way: the order may have gone.
    settle(closed, came === null ? 'skipped' : came === 'sending' ? 'unconfirmed' : came)
  })
  if (ordered.length === 0) return null
  return (
    <section
      aria-label="Trade the legs"
      className="flex flex-col gap-2 rounded-[1.125rem] border border-[color:var(--border-subtle)] bg-card px-4 py-3 shadow-[var(--shadow-card)]"
    >
      {mine === null ? (
        <>
          <p className="text-sm font-semibold text-[color:var(--text-secondary)]">
            Opens the order ticket for each leg in turn, bought legs first
            {sandbox ? ', in the sandbox' : ''}. Nothing is sent until you press Place on a ticket.
          </p>
          {beforeCount > 0 && (
            <p
              data-trade-earlier
              className="flex items-start gap-1.5 text-sm font-semibold text-[color:var(--warning-text)]"
            >
              <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span className="min-w-0">
                {ordered
                  .filter((leg) => leg.key in before)
                  .map((leg) => `${legWords(leg)} was ${earlierWords(before[leg.key])}`)
                  .join('. ')}
                . Trading the legs again would place {beforeCount === 1 ? 'it' : 'them'} a second
                time.
              </span>
            </p>
          )}
          <button
            type="button"
            onClick={() => setRun({ of, done: {}, past: [], earlier: before })}
            className={cn(BUTTON, 'bg-primary text-primary-foreground hover:bg-primary/90')}
          >
            Trade the legs
          </button>
        </>
      ) : (
        <>
          <ol className="flex flex-col">
            {ordered.map((leg, i) => {
              const outcome = mine.done[leg.key]
              const earlier = mine.earlier[leg.key]
              const waiting = leg === next ? 'Next' : 'Waiting'
              return (
                <li
                  key={leg.key}
                  data-trade-leg={leg.symbol}
                  data-trade-state={outcome ?? (leg === next ? 'next' : 'waiting')}
                  className="flex flex-wrap items-baseline justify-between gap-x-3 border-b border-[color:var(--divider)] py-1.5 last:border-b-0"
                >
                  <span className="text-[0.9375rem] font-bold">
                    {i + 1}. {legWords(leg)}
                  </span>
                  <span className="text-sm font-semibold text-[color:var(--text-secondary)]">
                    {outcome
                      ? OUTCOME_WORDS[outcome]
                      : earlier
                        ? `${waiting} · ${earlierWords(earlier)}`
                        : waiting}
                  </span>
                </li>
              )
            })}
          </ol>
          {unsure.length > 0 && (
            <p
              data-trade-unsure
              className="flex flex-wrap items-center gap-x-2 text-sm font-semibold text-[color:var(--warning-text)]"
            >
              <TriangleAlert aria-hidden="true" className="size-4 shrink-0" />
              <span className="min-w-0 flex-1">
                {unsure.map((leg) => legWords(leg)).join(', ')} is not confirmed: it may have
                reached {sandbox ? 'the sandbox' : 'Upstox'}. Check Orders before
                {next ? ' the next leg' : ' placing it again'}.
              </span>
              <Link
                to="/orderbook"
                className="inline-flex min-h-12 items-center text-[color:var(--brand)] underline underline-offset-2"
              >
                Open Orders
              </Link>
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {next && unsure.length > 0 ? (
              <button
                type="button"
                onClick={() =>
                  setRun(
                    (current) =>
                      current && {
                        ...current,
                        past: [...current.past, ...unsure.map((leg) => leg.key)],
                      }
                  )
                }
                className={cn(BUTTON, 'flex-1 border border-input bg-card hover:bg-accent')}
              >
                I have checked Orders: go on
              </button>
            ) : next ? (
              <button
                type="button"
                onClick={() => start(next)}
                className={cn(
                  BUTTON,
                  'flex-1 text-white',
                  next.side === 1 ? 'bg-[color:var(--buy-solid)]' : 'bg-[color:var(--sell-solid)]'
                )}
              >
                Open the ticket: {legWords(next)}
              </button>
            ) : (
              <p className="flex-1 self-center text-sm font-semibold">
                {ordered.every((leg) => mine.done[leg.key] === 'placed')
                  ? 'Every leg has been placed.'
                  : 'Every leg has been gone through: see each line above.'}
              </p>
            )}
            <button
              type="button"
              onClick={() => setRun(null)}
              className={cn(BUTTON, 'border border-input bg-card hover:bg-accent')}
            >
              {next ? 'End run' : 'Done'}
            </button>
          </div>
        </>
      )}
      {/* The app's own order ticket: one leg, sent only by its own Place. */}
      <PlaceOrderDialog
        open={ticket !== null}
        onOpenChange={(shown) => {
          if (!shown) sheets.close()
        }}
        symbol={ticket?.symbol ?? ''}
        exchange={ticket?.exchange ?? ''}
        action={ticket?.side === -1 ? 'SELL' : 'BUY'}
        quantity={ticket ? ticket.lots * ticket.lotSize : undefined}
        lotSize={ticket?.lotSize ?? 1}
        tickSize={ticket?.tickSize ?? 0.05}
        product={openedWith.current?.product as 'MIS' | 'NRML' | 'CNC' | undefined}
        heldNote={openedWith.current?.note}
        strategy="Payoff"
        onSend={() => {
          if (ticket) result.current = { key: ticket.key, outcome: 'sending' }
        }}
        onSuccess={() => {
          const sent = result.current
          if (!sent) return
          sent.outcome = 'placed'
          // The answer came after the ticket was closed: the leg's line is put right.
          if (was.current !== sent.key) settle(sent.key, 'placed', true)
        }}
        onError={(_message, outcome = 'refused') => {
          const sent = result.current
          if (!sent) return
          sent.outcome = outcome === 'refused' ? 'refused' : 'unconfirmed'
          if (was.current !== sent.key) {
            if (outcome === 'refused') settle(sent.key, 'refused', true)
            return
          }
          // It may have reached the broker: the ticket closes, so Place is not pressed on top
          // of it, and the leg reads "Not confirmed".
          if (outcome !== 'refused') sheets.close()
        }}
      />
    </section>
  )
}

/**
 * Under a payoff of picked legs (v0.25.0): the margin line and Trade the legs on one read of the
 * positions, so the margin prices each leg in the product its ticket will open with, a held leg in
 * its own, and the tickets open in those products. Read when the payoff opens, after an order
 * event, on a reconnect and on return; never on a timer.
 */
export function PickedLegsTrade({
  apiKey,
  legs,
  sandbox,
}: {
  apiKey: string | null
  legs: readonly PayoffLeg[]
  sandbox: boolean
}) {
  const { book } = useHeldTickets({ apiKey, enabled: apiKey !== null && legs.length > 0 })
  return (
    <>
      <MarginAll apiKey={apiKey} legs={legs} sandbox={sandbox} held={book} />
      <TradeLegs legs={legs} sandbox={sandbox} apiKey={apiKey} held={book} />
    </>
  )
}
