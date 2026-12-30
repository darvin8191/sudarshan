import { Wallet } from 'lucide-react'
import { useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { apiClient } from '@/api/client'
import { type PositionTicket, sameHolding } from '@/sudarshan/books/positionOrders'
import { formatRupees } from '@/sudarshan/dashboard/format'
import { HeldContext, type Holding, holdingOf } from '@/sudarshan/ticket/held'

/**
 * The order ticket's margin line (B5: M5.9): "Margin needed ₹x · available ₹y". The margin is
 * the app's own calculator (`POST /api/v1/margin`, Upstox's) for the order as it stands in the
 * ticket, read when the ticket opens and again whenever its side, quantity, price, type or
 * product changes, 400 ms after the last change and one read at a time. The funds
 * (`POST /api/v1/funds`) are read once when the ticket opens. This is not market data, so a
 * read on change is within the real-time rule.
 *
 * What could not be read says "not read", never ₹0: Upstox's funds answer with zeros outside
 * their hours (00:00 to 05:30), and an empty answer is not a balance of nothing. The line only
 * informs: it never holds the ticket's button back.
 *
 * The calculator is not told what is held, so it prices a stop or a target like a new short. An
 * order opened from a position is therefore weighed against it first (E45): what it closes needs
 * no margin of its own, and only the rest is priced. One opened elsewhere is weighed against what
 * the screen under it holds of the contract (E52, `holdingOf`). Shares sold for delivery are not
 * priced at all (v0.30.0): such a sale is only taken of shares that are owned.
 */

/** How long after the last change the margin is read again. */
export const MARGIN_SETTLE_MS = 400

/** How long one read may take before it counts as not read. */
const READ_TIMEOUT_MS = 10_000

export interface MarginOrder {
  symbol: string
  exchange: string
  action: 'BUY' | 'SELL'
  quantity: number
  pricetype: 'MARKET' | 'LIMIT' | 'SL' | 'SL-M'
  product: string
  price: number
  triggerPrice: number
}

/** Whether the ticket holds an order the calculator can price: what it needs is filled in. */
export function priceable(order: MarginOrder): boolean {
  if (!order.symbol || !order.exchange || !(order.quantity > 0)) return false
  if ((order.pricetype === 'LIMIT' || order.pricetype === 'SL') && !(order.price > 0)) return false
  if ((order.pricetype === 'SL' || order.pricetype === 'SL-M') && !(order.triggerPrice > 0)) {
    return false
  }
  return true
}

/** How many units need margin of their own, and why, for the line's words. */
export interface NewMargin {
  units: number
  /**
   * `opens` a position or adds to one; `beside` another exit still waiting; `closes` only, or
   * closes where it is not known whether another exit waits (`alone`), or closes what may cover a
   * leg that is sold (`uncovers`); `delivery` sells shares that are owned.
   */
  why: 'opens' | 'beside' | 'closes' | 'alone' | 'uncovers' | 'delivery'
}

/**
 * Whether an order is a sale of shares for delivery. Upstox and the sandbox take one only of shares
 * in the holdings or bought today, never as a short, so it opens nothing: Holdings' own Sell read
 * "Margin needed ₹4,108.80" of shares already owned.
 */
const sellsShares = (order: Partial<Pick<MarginOrder, 'action' | 'product' | 'exchange'>>) =>
  order.action === 'SELL' &&
  order.product === 'CNC' &&
  (order.exchange === 'NSE' || order.exchange === 'BSE')

/**
 * What of the order needs margin of its own. The sandbox asks none for a closing order. In Live,
 * a second exit beside one that waits can together sell more than is held, and Upstox may ask
 * margin for it as for a new position; and a bought leg closed under a sold one leaves that one
 * without its cover. An order in another product or on another exchange closes nothing, and shares
 * sold out of the holdings are bought again at their price. With the books not read, the whole
 * order is priced.
 */
export function newMargin(
  from: Holding | undefined,
  order: Pick<MarginOrder, 'action' | 'quantity'> &
    Partial<Pick<MarginOrder, 'product' | 'exchange'>>,
  sandbox: boolean
): NewMargin {
  const whole: NewMargin = sellsShares(order)
    ? { units: 0, why: 'delivery' }
    : { units: order.quantity, why: 'opens' }
  if (!from || from.held === 0 || order.action !== (from.held > 0 ? 'SELL' : 'BUY')) return whole
  if (!sameHolding(from, order) || (order.product === 'CNC' && from.held < 0)) return whole
  const held = Math.abs(from.held)
  const beside = sandbox ? { resting: 0, sold: null } : from.beside
  if (!beside) return whole
  const units = Math.max(0, order.quantity - Math.max(0, held - (beside.resting ?? 0)))
  if (units === 0) {
    if (from.held > 0 && beside.sold) return { units, why: 'uncovers' }
    return { units, why: beside.resting === null ? 'alone' : 'closes' }
  }
  if (order.quantity > held) return sellsShares(order) ? whole : { units, why: 'opens' }
  return { units, why: 'beside' }
}

/** A rupee figure from an answer, or null when it gives none. */
function rupees(value: unknown): number | null {
  const number = typeof value === 'string' ? Number(value) : value
  return typeof number === 'number' && Number.isFinite(number) ? number : null
}

/** The margin the order needs, or null when it could not be read. */
export async function readMargin(apiKey: string, order: MarginOrder): Promise<number | null> {
  try {
    const response = await apiClient.post(
      '/margin',
      {
        apikey: apiKey,
        positions: [
          {
            symbol: order.symbol,
            exchange: order.exchange,
            action: order.action,
            quantity: String(order.quantity),
            product: order.product,
            pricetype: order.pricetype,
            price: String(
              order.pricetype === 'LIMIT' || order.pricetype === 'SL' ? order.price : 0
            ),
            trigger_price: String(order.triggerPrice || 0),
          },
        ],
      },
      { timeout: READ_TIMEOUT_MS }
    )
    const body = response.data as { status?: unknown; data?: { total_margin_required?: unknown } }
    if (body?.status !== 'success') return null
    const needed = rupees(body.data?.total_margin_required)
    return needed !== null && needed >= 0 ? needed : null
  } catch {
    return null
  }
}

/**
 * The cash available for a new order, or null when it could not be read. An answer of all
 * zeros is Upstox's out-of-hours stand-in, and an empty one a failed read: neither is a balance.
 */
export async function readAvailable(apiKey: string): Promise<number | null> {
  try {
    const response = await apiClient.post(
      '/funds',
      { apikey: apiKey },
      { timeout: READ_TIMEOUT_MS }
    )
    const body = response.data as { status?: unknown; data?: Record<string, unknown> }
    if (body?.status !== 'success' || !body.data) return null
    const figures = [
      'availablecash',
      'collateral',
      'utiliseddebits',
      'm2mrealized',
      'm2munrealized',
    ]
      .map((name) => rupees(body.data?.[name]))
      .filter((value): value is number => value !== null)
    if (figures.length === 0 || figures.every((value) => value === 0)) return null
    return rupees(body.data.availablecash)
  } catch {
    return null
  }
}

/** One read of the margin, for the order as it stood when asked. */
interface MarginRead {
  key: string
  value: number | null
}

export function MarginLine({
  apiKey,
  order: ticketOrder,
  sandbox,
  from: position,
}: {
  apiKey: string | null
  order: MarginOrder
  /** Analyze mode: the funds are the sandbox's, and the line says so. */
  sandbox: boolean
  /** The position the ticket was opened from, if it was. */
  from?: PositionTicket
}) {
  const book = useContext(HeldContext)
  const from = position ?? holdingOf(book, ticketOrder)
  const { units, why } = newMargin(from, ticketOrder, sandbox)
  // The calculator is asked only for what needs margin of its own; for nothing, it is not asked.
  const order = { ...ticketOrder, quantity: units }
  const key = JSON.stringify(order)
  const ready = apiKey !== null && priceable(order)
  const [margin, setMargin] = useState<MarginRead | null>(null)
  const [available, setAvailable] = useState<number | null | 'reading'>('reading')

  // The order as it stands, for the read that runs after the wait.
  const latest = useRef({ apiKey, order, key })
  useLayoutEffect(() => {
    latest.current = { apiKey, order, key }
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

  // biome-ignore lint/correctness/useExhaustiveDependencies: `key` stands for the whole order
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
          if (asked.apiKey === null || !priceable(asked.order)) break
          const value = await readMargin(asked.apiKey, asked.order)
          if (!alive.current) return
          setMargin({ key: asked.key, value })
        } while (again.current)
      } finally {
        reading.current = false
      }
    }, MARGIN_SETTLE_MS)
    return () => clearTimeout(timer)
  }, [key, ready])

  // Nothing to price: the words stand alone. An empty quantity box is no answer to that.
  const nothing =
    (units === 0 && why !== 'opens') ||
    (why === 'beside' && margin?.key === key && margin.value === 0)
  const lead =
    why === 'uncovers'
      ? `You have also sold ${from?.beside?.sold}: without this leg Upstox may ask more margin for it`
      : why === 'delivery'
        ? 'No margin needed: a delivery sale is of shares you own'
        : nothing
          ? `No new margin: this closes what you hold${why === 'alone' ? ', unless another exit of it still waits' : ''}`
          : why === 'beside'
            ? 'Your other exit still waits, so Upstox may ask margin for this one: '
            : 'Margin needed '
  const fresh = margin !== null && margin.key === key
  let needed: string
  let updating = false
  if (!ready) needed = '-'
  else if (fresh) needed = margin.value === null ? 'not read' : formatRupees(margin.value)
  else if (margin?.value != null) {
    needed = formatRupees(margin.value)
    updating = true
  } else needed = 'reading'
  const funds =
    available === 'reading' ? 'reading' : available === null ? 'not read' : formatRupees(available)

  return (
    <p
      data-testid="margin-line"
      className="flex items-start gap-2 rounded-lg bg-[color:var(--surface-2)] px-3 py-2 text-sm"
    >
      <Wallet aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <span className="min-w-0">
        <span className="text-[color:var(--text-secondary)]">{lead}</span>
        {!nothing && <span className="font-semibold">{needed}</span>}
        {!nothing && updating && (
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
