import { type CSSProperties, useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { formatAmount, formatPrice } from '@/sudarshan/dashboard/format'
import { useMarketDataManager } from '@/sudarshan/live/useFrameLines'
import {
  type Book,
  hasDeepBook,
  type Ladder,
  type Level,
  type Levels,
  ladderOf,
  leanWords,
  sentLevels,
} from './book'

/**
 * How long frames of five levels may still come after 30 were granted: the server collects subscribes
 * for half a second before it asks Upstox. Counted only while prices are current.
 */
export const DEEP_WAIT_MS = 4000

/**
 * Holds a symbol at 30 levels while `on`, and no longer: the sheet's own five-level reader stays
 * beside it and draws what arrives. Closing the sheet, leaving the page or going back to five lets go.
 * Returns the server's answer: 30, or 5 where Upstox gives no more; null until it has come.
 */
export function useThirtyLevels(symbol: string, exchange: string, on: boolean): number | null {
  const manager = useMarketDataManager()
  const [granted, setGranted] = useState<number | null>(null)
  useEffect(() => {
    if (!on) return
    const release = manager.subscribe(symbol, exchange, 'Depth', () => {}, setGranted)
    return () => {
      release()
      setGranted(null)
    }
  }, [manager, symbol, exchange, on])
  return granted
}

const CHOICES: readonly Levels[] = [5, 30]
const HEAD = 'px-2 pb-1 font-semibold'

/** A bar behind a quantity, growing away from the prices in the middle; the number says the same. */
function bar(level: Level | null, most: number, side: 'bid' | 'ask'): CSSProperties | undefined {
  if (!level || most <= 0) return undefined
  const share = `${((level.quantity / most) * 100).toFixed(1)}%`
  const ink = `color-mix(in srgb, var(--${side === 'bid' ? 'buy' : 'sell'}-solid) 16%, transparent)`
  const to = side === 'bid' ? 'left' : 'right'
  return { backgroundImage: `linear-gradient(to ${to}, ${ink} ${share}, transparent ${share})` }
}

/** What is bid and offered in the levels shown, and which is larger. */
function Totals({ ladder, count, grey }: { ladder: Ladder; count: Levels; grey: boolean }) {
  const { bid, ask } = ladder
  return (
    <div data-depth-total="true" className="flex flex-col gap-1 pb-1">
      <div className="flex flex-wrap justify-between gap-x-3 text-sm font-bold">
        <span className={cn(!grey && 'text-[color:var(--buy-solid)]')}>
          Bid {formatAmount(bid, 0)}
        </span>
        <span className={cn(!grey && 'text-[color:var(--sell-solid)]')}>
          Offered {formatAmount(ask, 0)}
        </span>
      </div>
      {bid + ask > 0 && (
        <div
          aria-hidden="true"
          className={cn('flex h-1.5 gap-px overflow-hidden rounded-full', grey && 'grayscale')}
        >
          <span className="bg-[color:var(--buy-solid)]" style={{ flexGrow: bid }} />
          <span className="bg-[color:var(--sell-solid)]" style={{ flexGrow: ask }} />
        </div>
      )}
      <p className="text-sm font-medium">{leanWords(bid, ask, count)}</p>
    </div>
  )
}

/**
 * One book, the same in the watchlist's symbol sheet and on the phone chart: the choice of 5 or 30
 * levels where Upstox has 30, what is bid and offered in them with the larger side in words, and the
 * levels with a bar behind each quantity. Whoever draws it feeds it a new `book` object on every
 * depth frame and only then, and holds 30 levels only while `levels` is 30.
 *
 * "Upstox is sending 5 levels" rests on the server's answer, or on frames of five levels that came
 * after 30 were granted; while prices are not current nothing is said of what Upstox sends.
 */
export function DepthLadder({
  book,
  exchange,
  decimals,
  grey,
  current,
  levels,
  granted,
  onLevels,
  empty,
}: {
  book: Book | null
  exchange: string
  decimals: number
  /** The book is not current: drawn grey (the screen around it says why). */
  grey: boolean
  /** Prices are arriving: the market is open and the feed is up. */
  current: boolean
  /** What the trader asked for. */
  levels: Levels
  /** The server's answer to 30 levels (30 or 5), null until it has come. */
  granted: number | null
  onLevels: (levels: Levels) => void
  /** Said while there is no book. */
  empty: string
}) {
  const sent = book ? sentLevels(book) : null
  const short = levels === 30 && sent === 5 && current
  /** The book on screen when 30 levels were asked for: it says nothing of what comes after. */
  const atAsk = useRef<Book | null>(null)
  const late = short && granted !== 5 && book !== atAsk.current
  const [waited, setWaited] = useState(false)
  useEffect(() => {
    if (!late) return
    const timer = setTimeout(() => setWaited(true), DEEP_WAIT_MS)
    return () => {
      clearTimeout(timer)
      setWaited(false)
    }
  }, [late])

  const shown: Levels = levels === 30 && sent === 30 ? 30 : 5
  const ladder = book ? ladderOf(book, shown) : null
  const quantity = cn('px-2', shown === 30 ? 'py-1' : 'py-2')
  const price = (level: Level | null, tone: string) => (
    <td className={cn(quantity, 'font-semibold', level && !grey && tone)}>
      {level ? formatPrice(level.price, decimals) : '—'}
    </td>
  )

  return (
    <div className="flex flex-col gap-2">
      {hasDeepBook(exchange) && (
        <fieldset className="grid grid-cols-2 gap-1 rounded-[0.875rem] bg-[color:var(--surface-2)] p-1">
          <legend className="sr-only">How many levels of depth</legend>
          {CHOICES.map((choice) => (
            <button
              key={choice}
              type="button"
              aria-pressed={choice === levels}
              onClick={() => {
                atAsk.current = book
                onLevels(choice)
              }}
              className={cn(
                'min-h-12 rounded-[0.6875rem] px-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring',
                choice === levels
                  ? 'border border-primary bg-card font-bold text-primary shadow-[var(--shadow-card)]'
                  : 'font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {choice} levels
            </button>
          ))}
        </fieldset>
      )}
      {short && (
        <output className="text-sm font-semibold text-[color:var(--text-secondary)]">
          {granted === 5 || waited ? 'Upstox is sending 5 levels.' : 'Asking Upstox for 30 levels.'}
        </output>
      )}
      {ladder ? (
        <>
          <Totals ladder={ladder} count={shown} grey={grey} />
          <table
            data-stale={grey || undefined}
            className={cn(
              'w-full table-fixed border-collapse text-right text-sm tabular-nums',
              grey && 'text-[color:var(--stale)]'
            )}
          >
            <thead>
              <tr className="text-xs font-semibold text-[color:var(--text-tertiary)]">
                <th scope="col" className={HEAD}>
                  Bid qty
                </th>
                <th scope="col" className={cn(HEAD, 'text-[color:var(--buy-solid)]')}>
                  Bid
                </th>
                <th scope="col" className={cn(HEAD, 'text-[color:var(--sell-solid)]')}>
                  Ask
                </th>
                <th scope="col" className={HEAD}>
                  Ask qty
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[color:var(--divider)]">
              {ladder.rows.map(({ bid, ask }, i) => (
                <tr key={i}>
                  <td className={quantity} style={grey ? undefined : bar(bid, ladder.most, 'bid')}>
                    {bid ? formatAmount(bid.quantity, 0) : '—'}
                  </td>
                  {price(bid, 'text-[color:var(--buy-solid)]')}
                  {price(ask, 'text-[color:var(--sell-solid)]')}
                  <td className={quantity} style={grey ? undefined : bar(ask, ladder.most, 'ask')}>
                    {ask ? formatAmount(ask.quantity, 0) : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : (
        <p className="py-1 text-sm font-medium text-muted-foreground">{empty}</p>
      )}
    </div>
  )
}
