/**
 * The fields of an alert on a position (M10.2, D9): which of the open positions, a profit or a
 * loss, and how much. The positions are the app's own book (Live or the sandbox, as the app is
 * now), read once as the form opens and after an order event, and priced by the ticks as on the
 * Positions page. Each control is at least 48 dp.
 */
import { LoaderCircle, RefreshCw } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { usePriceAccess } from '@/sudarshan/access'
import { Money, OUTLINED, useSandbox, WarningLine } from '@/sudarshan/books/cards/parts'
import { useFramePrices } from '@/sudarshan/books/cards/useFramePrices'
import { useMarketCalendar } from '@/sudarshan/books/market'
import { usePositionsBook } from '@/sudarshan/books/useSideBook'
import { formatNumber, formatRupees } from '@/sudarshan/dashboard/format'
import { describe } from '@/sudarshan/watchlist/rows'
import type { Position } from '@/types/trading'
import { BOX, Choices, FIELD, Field, type KindFieldsProps, LEGEND, marksOf } from './fields'
import { amountOf, amountWords, canWatch, type PositionForm, quantityOf, reached } from './position'
import { isOther } from './words'

export function PositionKind({
  own,
  set,
  errorOf,
  invalid,
  inputId,
  instrument,
  pickInstrument,
  editing = false,
}: KindFieldsProps<PositionForm>) {
  const { apiKey } = usePriceAccess()
  const sandbox = useSandbox()
  const { isOpen } = useMarketCalendar()
  const book = usePositionsBook({ apiKey })
  const items = useMemo(() => book.rows.filter(canWatch), [book.rows])
  const elsewhere = book.rows.some((each) => quantityOf(each) !== 0 && isOther(each.exchange))
  const [choosing, setChoosing] = useState(false)
  const { rows } = useFramePrices({ items, bookAt: book.at, marketOpen: isOpen })
  const onInstrument = rows.filter(
    ({ item }) => item.symbol === instrument?.symbol && item.exchange === instrument.exchange
  )
  const picked = onInstrument.find(({ item }) => item.product === own.product) ?? null
  // The form's instrument is held in one product only: that is the position meant.
  const only = own.product === null && onInstrument.length === 1 ? onInstrument[0].item : null
  useEffect(() => {
    if (only) set({ product: only.product }, 'product')
  }, [only, set])

  const bad = own.amount !== '' && amountOf(own.amount) === null
  const { errorAt, markAt } = marksOf(
    { amount: bad ? amountWords(own.side) : null },
    errorOf,
    invalid,
    inputId
  )
  const shown = picked && !choosing ? [picked] : editing ? [] : rows
  const pnl = picked?.pnl ?? null
  return (
    <>
      <fieldset className={FIELD}>
        <legend className={LEGEND}>{sandbox ? 'Sandbox position' : 'Position'}</legend>
        {shown.map(({ item, pnl: now, live }) => (
          <button
            key={`${item.exchange}:${item.symbol}:${item.product}`}
            type="button"
            aria-pressed={item === picked?.item}
            onClick={() => {
              pickInstrument?.(item.symbol, item.exchange)
              set({ product: item.product }, 'product')
              setChoosing(false)
            }}
            className={cn(
              'flex min-h-14 w-full flex-wrap items-center justify-between gap-x-3 gap-y-0.5 rounded-[0.875rem] border bg-card px-3 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring',
              item === picked?.item && 'border-primary'
            )}
          >
            <span className="flex min-w-0 flex-col">
              <span className="text-sm font-bold">
                {describe(item.symbol, item.exchange).title}
              </span>
              <span className="text-xs font-medium text-[color:var(--text-secondary)]">
                {whichOne(item)}
              </span>
            </span>
            <Money value={now} stale={!live} className="text-sm font-semibold" />
          </button>
        ))}
        {shown.length === 0 && (
          <Unread
            state={book.failed ? 'failed' : book.at === null ? 'reading' : 'read'}
            text={
              editing
                ? `Your open positions do not show this one under ${own.product} now.`
                : elsewhere
                  ? 'Your open positions are on MCX or in currency, where a profit or a loss is not followed yet. Set a price alert on the contract instead.'
                  : `You have no open position${sandbox ? ' in the sandbox' : ''} to set an alert on.`
            }
            again={() => void book.refresh()}
          />
        )}
        {picked && !choosing && !editing && rows.length > 1 && (
          <button
            type="button"
            onClick={() => setChoosing(true)}
            className="min-h-12 self-start text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2"
          >
            Pick another position
          </button>
        )}
        {errorOf('product')}
      </fieldset>

      <Choices
        legend="Alert at a"
        value={own.side}
        options={[
          { value: 'profit' as const, label: 'Profit' },
          { value: 'loss' as const, label: 'Loss' },
        ]}
        onPick={(side) => set({ side }, 'side')}
        error={errorOf('side')}
      />
      <Field
        id={inputId('amount')}
        label={`${own.side === 'profit' ? 'Profit' : 'Loss'} in ₹, this much or more`}
        after={errorAt('amount')}
      >
        <Input
          id={inputId('amount')}
          inputMode="decimal"
          autoComplete="off"
          value={own.amount}
          onChange={(event) => set({ amount: event.target.value }, 'amount')}
          className={BOX}
          {...markAt('amount')}
        />
      </Field>
      {pnl !== null &&
        (reached(own, pnl) ? (
          <WarningLine
            text={`${nowWords(pnl)} already: the alert goes at once, or at the next trade.`}
          />
        ) : (
          <p className="-mt-2 text-sm font-medium text-[color:var(--text-secondary)]">
            {nowWords(pnl)}.
          </p>
        ))}
    </>
  )
}

/** "NFO · 29 Dec 2026 · NRML · long 65": the same strike can be held in two expiries. */
function whichOne(item: Position): string {
  const quantity = quantityOf(item)
  const { detail } = describe(item.symbol, item.exchange)
  return `${detail} · ${item.product} · ${quantity > 0 ? 'long' : 'short'} ${formatNumber(Math.abs(quantity))}`
}

/** "Now a profit of ₹3,120.00", "Now a loss of ₹542.75". */
function nowWords(pnl: number): string {
  if (Math.abs(pnl) < 0.005) return 'Now neither a profit nor a loss'
  return `Now a ${pnl > 0 ? 'profit' : 'loss'} of ${formatRupees(Math.abs(pnl))}`
}

function Unread({
  state,
  text,
  again,
}: {
  state: 'reading' | 'failed' | 'read'
  text: string
  again: () => void
}) {
  if (state === 'reading') {
    return (
      <p className="flex min-h-12 items-center gap-2 text-sm font-medium text-muted-foreground">
        <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
        Reading your positions
      </p>
    )
  }
  return (
    <>
      <p className="py-1 text-sm font-medium text-[color:var(--text-secondary)]">
        {state === 'failed' ? 'Your positions could not be read.' : text}
      </p>
      {state === 'failed' && (
        <button type="button" onClick={again} className={OUTLINED}>
          <RefreshCw aria-hidden="true" className="size-4" />
          Try again
        </button>
      )}
    </>
  )
}
