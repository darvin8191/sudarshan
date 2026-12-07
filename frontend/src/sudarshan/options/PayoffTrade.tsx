/**
 * Under a payoff of picked legs (M11.7, N11.3): the margin for all the legs together, and "Trade
 * the legs".
 *
 * The margin is the app's own calculator (`POST /api/v1/margin`) asked once for the whole list, so
 * a hedge is priced with what it hedges. It is read when the legs, their sides or their lots
 * change, 400 ms after the last change and one read at a time, never on a tick and never on a
 * timer: it is not market data. What could not be read says "not read", never ₹0. The line only
 * informs; nothing waits for it.
 *
 * "Trade the legs" is an entry point, not an order path: it opens the app's existing order ticket
 * for one leg at a time, every bought leg before any sold one. Each ticket is opened by its own
 * tap and sends only from its own Place; closing it without placing skips that leg. The ticket is
 * a history entry, so the phone's Back closes it and stays on the payoff. No order code here.
 */
import { Wallet } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { apiClient } from '@/api/client'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import { formatRupees } from '@/sudarshan/dashboard/format'
import { MARGIN_SETTLE_MS, readAvailable } from '@/sudarshan/ticket/MarginLine'
import { ticketProduct } from '@/sudarshan/ticket/productPref'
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
}: {
  apiKey: string | null
  legs: readonly PayoffLeg[]
  sandbox: boolean
}) {
  const rows = marginRows(legs, ticketProduct)
  // Sides, lots and products: a price is not in it, so a tick asks nothing.
  const key = JSON.stringify(rows)
  const ready = apiKey !== null && rows.length > 0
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
    if (!ready) return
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
  }, [key, ready])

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

type Outcome = 'placed' | 'skipped'
const OUTCOME_WORDS: Record<Outcome, string> = {
  placed: 'Placed: see Orders for what became of it',
  skipped: 'Skipped: no order sent',
}

const BUTTON =
  'inline-flex min-h-12 items-center justify-center rounded-[0.875rem] px-4 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring'

export function TradeLegs({ legs, sandbox }: { legs: readonly PayoffLeg[]; sandbox: boolean }) {
  const ordered = tradeOrder(legs)
  const of = ordered.map((leg) => `${leg.key}*${leg.side * leg.lots}`).join(',')
  const [run, setRun] = useState<{ of: string; done: Record<string, Outcome> } | null>(null)
  // The ticket is a history entry, as every sheet of the options page is: Back closes it.
  const sheets = useSheets()
  const open = sheets.sheet?.sheet === 'payoffLeg' ? sheets.sheet.key : null
  /** Whether the open ticket's order went: set by the ticket before it closes. */
  const placed = useRef(false)
  // Other legs are another set: what was placed or skipped of the old one is not carried over.
  const mine = run !== null && run.of === of ? run : null
  const next = mine ? (ordered.find((leg) => !(leg.key in mine.done)) ?? null) : null
  const ticket = ordered.find((leg) => leg.key === open) ?? null

  const start = (leg: PayoffLeg) => {
    placed.current = false
    sheets.open({ sheet: 'payoffLeg', key: leg.key })
  }
  // However the ticket closed (its own button, Place, the phone's Back), the leg is settled once.
  const was = useRef<string | null>(null)
  useEffect(() => {
    const before = was.current
    was.current = open
    if (before === null || open !== null) return
    const outcome: Outcome = placed.current ? 'placed' : 'skipped'
    setRun((current) =>
      current === null || before in current.done
        ? current
        : { ...current, done: { ...current.done, [before]: outcome } }
    )
  }, [open])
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
          <button
            type="button"
            onClick={() => setRun({ of, done: {} })}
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
                    {outcome ? OUTCOME_WORDS[outcome] : leg === next ? 'Next' : 'Waiting'}
                  </span>
                </li>
              )
            })}
          </ol>
          <div className="flex flex-wrap gap-2">
            {next ? (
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
                Every leg has been placed or skipped.
              </p>
            )}
            <button
              type="button"
              onClick={() => setRun(null)}
              className={cn(BUTTON, 'border border-input bg-card hover:bg-accent')}
            >
              {next ? 'Stop' : 'Done'}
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
        product={ticket ? ticketProduct(ticket.exchange) : undefined}
        strategy="Payoff"
        onSuccess={() => {
          placed.current = true
        }}
      />
    </section>
  )
}
