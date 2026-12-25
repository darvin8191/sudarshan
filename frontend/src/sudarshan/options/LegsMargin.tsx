/**
 * The margin the picked legs need together (M11.7, N11.3), as one line: under the payoff, and in the
 * confirmation that places them all. The rules are in `PayoffTrade.tsx`'s head: the app's own
 * calculator asked once for the whole list, 400 ms after the last change, never on a tick.
 */
import { TriangleAlert, Wallet } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { apiClient } from '@/api/client'
import { formatRupees } from '@/sudarshan/dashboard/format'
import { type HeldBook, heldTicket } from '@/sudarshan/ticket/held'
import { MARGIN_SETTLE_MS, readAvailable } from '@/sudarshan/ticket/MarginLine'
import { type MarginRow, marginRows, type PayoffLeg } from './payoff'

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
  productOf,
  warnShort = false,
}: {
  apiKey: string | null
  legs: readonly PayoffLeg[]
  sandbox: boolean
  /** The product each leg is asked in, where the screen has its own pick (the legs together). */
  productOf?: (leg: PayoffLeg) => string
  /** Say when the set needs more than is available. It holds nothing back. */
  warnShort?: boolean
  /**
   * v0.25.0: the positions, for the product each leg's ticket opens with; absent, every leg is
   * priced in the ticket's own rule. While they are first read, the margin waits for them.
   */
  held?: HeldBook | null
}) {
  const rows = marginRows(
    legs,
    productOf ?? ((leg) => heldTicket(held ?? null, leg.symbol, leg.exchange).product)
  )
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
  const short =
    warnShort &&
    fresh &&
    margin.value !== null &&
    typeof available === 'number' &&
    margin.value > available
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
        {short && (
          <span
            data-margin-short
            className="mt-1 flex items-start gap-1.5 font-semibold text-[color:var(--warning-text)]"
          >
            <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            <span className="min-w-0">
              That is more than is available, so a leg may be refused after others have filled.
            </span>
          </span>
        )}
      </span>
    </p>
  )
}
