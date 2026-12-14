import { useQuery } from '@tanstack/react-query'
import {
  BellPlus,
  CandlestickChart,
  Clock,
  Copy,
  FolderInput,
  Layers,
  ListPlus,
  Pencil,
  Pin,
  PinOff,
  Trash2,
} from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { oiProfileApi } from '@/api/oi-profile'
import type { WatchlistItem } from '@/api/watchlist'
import type { DepthLevel } from '@/lib/MarketDataManager'
import { cn } from '@/lib/utils'
import type { AlertPrefill } from '@/sudarshan/alerts/AlertForm'
import { isCovered, NOT_FOR } from '@/sudarshan/alerts/words'
import { UNAVAILABLE, useWhyNot, WhyNot } from '@/sudarshan/books/cards/parts'
import { chartPath } from '@/sudarshan/chart/prefs'
import { formatAmount, formatPrice } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { ago, keyOf, STALE_MS } from '@/sudarshan/dashboard/live'
import { type FeedState, useFrameLines, useMarketDataManager } from '@/sudarshan/live/useFrameLines'
import { foExchange, optionsPath } from '@/sudarshan/options/words'
import type { PinControl } from '@/sudarshan/screener/feed'
import { heldSheetWords, useHeldOf } from '@/sudarshan/ticket/held'
import {
  PRODUCT_MEANING,
  type Product,
  productsFor,
  rememberProduct,
  ticketProduct,
} from '@/sudarshan/ticket/productPref'
import { type Contract, contractOf } from './api'
import { BottomSheet } from './BottomSheet'
import { chainOf, describe, isIndex, priceDecimals, statusLine } from './rows'
import { SymbolMarks } from './SymbolMarks'
import type { LiveRow } from './useLiveRows'
import type { FlagName } from './v2/types'
import { Figures, figuresOf } from './WatchlistRows'

/** A second button into the alert form, opening it on `kind` (M10.2 types 5 to 7). */
export interface AlertOn {
  label: string
  kind: NonNullable<AlertPrefill['kind']>
}

/** An underlying's option chain; a strike row names its expiry and strike as well. */
export interface ChainTarget {
  exchange: string
  underlying: string
  expiry?: string | null
  strike?: number | null
}

/**
 * The option chain an instrument opens. A strike row names its expiry and strike, and opens the
 * phone's chain on them (`/options`, O9); an instrument alone opens the option chain tool.
 */
export function chainPath(chain: ChainTarget): string {
  if (chain.expiry && chain.strike != null && foExchange(chain.exchange) !== 'MCX')
    return optionsPath(chain.exchange, chain.underlying, {
      expiry: chain.expiry,
      strike: chain.strike,
    })
  const query = new URLSearchParams({ exchange: chain.exchange, underlying: chain.underlying })
  return `/optionchain?${query}`
}

/** F5: what the symbol sheet offers an own list in v2. */
export interface ArrangeActions {
  /** Absent while the list has no sections. */
  onSection?: (item: WatchlistItem) => void
  onCopy: (item: WatchlistItem) => void
}

/** F11: the sheet of a row that follows the price, which stays on the contract it opened with. */
export interface FollowSheet {
  title: string
  detail: string
  chip: string
  /** The ATM chip's help text. */
  help: string | null
  /** The row has moved on: what it follows now, and Show to switch the sheet to it. */
  moved: { words: string; onShow: () => void } | null
  onEdit: () => void
  onRemove: () => void
}

/** F11: Add ATM row and Add current-month FUT row, for an underlying with options. */
export interface FollowOffer {
  onAdd: (kind: 'atm_option' | 'month_future', item: WatchlistItem) => void
}

/** The exchanges a row can follow (the server refuses the rest in words). */
const UNDERLYING_EXCHANGES = new Set(['NSE_INDEX', 'NSE', 'BSE_INDEX', 'BSE'])

const ACTION =
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] px-4 text-[0.9375rem] font-semibold outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50'
const OUTLINED = cn(ACTION, 'border border-input bg-card text-foreground hover:bg-accent')

/**
 * The option chain an instrument opens, when it has one: its underlying must
 * be in the exchange's list of underlyings with options, read once a session.
 */
function useOptionChain(item: WatchlistItem) {
  const chain = chainOf(item.symbol, item.exchange)
  const listed = useQuery({
    queryKey: ['sudarshan', 'option-underlyings', chain?.exchange],
    queryFn: () => oiProfileApi.getUnderlyings(chain?.exchange ?? ''),
    enabled: chain !== null,
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  })
  if (!chain || listed.data?.status !== 'success') return null
  return listed.data.underlyings.includes(chain.underlying) ? chain : null
}

/** One side of one level: quantity then price for a bid, price then quantity for an ask. */
function Level({
  level,
  side,
  stale,
  decimals,
}: {
  level: DepthLevel | undefined
  side: 'bid' | 'ask'
  stale: boolean
  decimals: number
}) {
  const shown = level !== undefined && level.price > 0
  const tone = stale
    ? 'text-[color:var(--stale)]'
    : side === 'bid'
      ? 'text-[color:var(--buy-solid)]'
      : 'text-[color:var(--sell-solid)]'
  const cells = [
    <td
      key="qty"
      className={cn(
        'px-2 py-2',
        stale ? 'text-[color:var(--stale)]' : 'text-[color:var(--text-secondary)]'
      )}
    >
      {shown ? formatAmount(level.quantity, 0) : '—'}
    </td>,
    <td key="price" className={cn('px-2 py-2 font-semibold', shown && tone)}>
      {shown ? formatPrice(level.price, decimals) : '—'}
    </td>,
  ]
  return <>{side === 'bid' ? cells : cells.reverse()}</>
}

/**
 * Five levels of the order book, tick by tick, on the instrument's own Depth
 * subscription, open only while the sheet is.
 *
 * The book the shared cache line already holds when the sheet opens is from an
 * earlier visit: LTP ticks keep that line moving but carry no book, and after a
 * reconnect only the list's LTP subscriptions are sent again. So nothing is
 * shown until a depth frame arrives after the sheet opens (the manager makes a
 * new book object for each one); with the market closed, the sheet says so
 * rather than waiting. Its age runs from the last change of the book,
 * not from the last LTP tick: a book that has not changed for `STALE_MS` while
 * the market is open shows how old it is, and is stale, greyed, once the
 * socket is down as well. While the socket is up an unchanged book is the
 * current one: the broker sends a new frame whenever it changes.
 */
function Depth({
  item,
  marketOpen,
  now,
}: {
  item: WatchlistItem
  marketOpen: boolean | null
  now: number
}) {
  const manager = useMarketDataManager()
  const [bookAtOpen] = useState(() => manager.getCachedData(item.symbol, item.exchange)?.data.depth)
  const instruments = useMemo(
    () => [{ symbol: item.symbol, exchange: item.exchange }],
    [item.symbol, item.exchange]
  )
  const { lines, feed } = useFrameLines({ instruments, mode: 'Depth' })
  const line = lines.get(keyOf(item.symbol, item.exchange))
  const depth = line?.data.depth

  const changed = useRef<{ book: unknown; at: number } | null>(null)
  if (depth && depth !== bookAtOpen && changed.current?.book !== depth) {
    changed.current = { book: depth, at: line?.lastUpdate ?? now }
  }
  const book = changed.current ? depth : undefined
  const age = changed.current ? now - changed.current.at : null
  const old = age !== null && marketOpen === true && age > STALE_MS
  const stale = old && !feed.connected
  const decimals = priceDecimals(item.exchange)

  return (
    <section aria-labelledby="sd-depth-title" className="flex flex-col gap-1">
      <div className="flex min-h-8 items-center justify-between gap-2">
        <h3 id="sd-depth-title" className="text-sm font-bold">
          Market depth
        </h3>
        {old && age !== null && (
          <span
            data-depth-age={stale ? 'stale' : 'old'}
            className={cn(
              'inline-flex items-center gap-1 text-xs font-semibold',
              stale ? 'text-[color:var(--warning-text)]' : 'text-muted-foreground'
            )}
          >
            <Clock aria-hidden="true" className="size-3.5" />
            {stale ? 'Stale · updated' : 'Updated'} {ago(age)}
          </span>
        )}
      </div>
      {book ? (
        <table
          data-stale={stale || undefined}
          className="w-full table-fixed border-collapse text-right text-sm"
        >
          <thead>
            <tr className="text-xs font-semibold text-[color:var(--text-tertiary)]">
              <th scope="col" className="px-2 pb-1 font-semibold">
                Bid qty
              </th>
              <th scope="col" className="px-2 pb-1 font-semibold text-[color:var(--buy-solid)]">
                Bid
              </th>
              <th scope="col" className="px-2 pb-1 font-semibold text-[color:var(--sell-solid)]">
                Ask
              </th>
              <th scope="col" className="px-2 pb-1 font-semibold">
                Ask qty
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[color:var(--divider)]">
            {[0, 1, 2, 3, 4].map((index) => (
              <tr key={index}>
                <Level level={book.buy?.[index]} side="bid" stale={stale} decimals={decimals} />
                <Level level={book.sell?.[index]} side="ask" stale={stale} decimals={decimals} />
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="py-1 text-sm font-medium text-muted-foreground">
          {marketOpen === false
            ? 'Market closed. Depth shows when it opens.'
            : 'Waiting for market depth.'}
        </p>
      )}
    </section>
  )
}

/**
 * Which product the order ticket opens with on this device for this segment
 * (`sudarshan/ticket/productPref`, `ticketProduct`): Intraday for derivatives and
 * Delivery for cash until one is picked; the ticket itself can still change it
 * for one order.
 */
function ProductPick({
  exchange,
  product,
  onPick,
}: {
  exchange: string
  product: Product | undefined
  onPick: (product: Product) => void
}) {
  const choices = productsFor(exchange)
  if (choices.length === 0) return null
  const current = product ?? choices[0]
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="pb-1 text-xs font-semibold text-[color:var(--text-secondary)]">
        The ticket opens with
      </legend>
      <div className="grid grid-cols-2 gap-1 rounded-[0.875rem] bg-[color:var(--surface-2)] p-1">
        {choices.map((choice) => {
          const on = choice === current
          return (
            <button
              key={choice}
              type="button"
              aria-pressed={on}
              onClick={() => onPick(choice)}
              className={cn(
                'flex min-h-12 flex-col items-center justify-center rounded-[0.6875rem] px-2 text-center outline-none focus-visible:ring-2 focus-visible:ring-ring',
                on
                  ? 'border border-primary bg-card font-bold text-primary shadow-[var(--shadow-card)]'
                  : 'font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              <span className="text-sm leading-tight">{choice}</span>
              <span className="text-[0.6875rem] leading-tight font-medium">
                {PRODUCT_MEANING[choice]}
              </span>
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

/** "CE" or "PE" for an option contract, as the held line names it; null for anything else. */
const optionSide = (symbol: string, exchange: string) =>
  /^(NSE|BSE)$/i.test(exchange) ? null : (/\d(CE|PE)$/.exec(symbol.toUpperCase())?.[1] ?? null)

export type OrderRequest = {
  item: WatchlistItem
  action: 'BUY' | 'SELL'
  contract: Contract
  /** Undefined until a product is picked on this device, so the ticket keeps its default. */
  product: Product | undefined
}

/**
 * The sheet a row opens: the instrument's level and change, its own status
 * line, Buy and Sell (the app's order ticket, `PlaceOrderDialog`), the product
 * the ticket opens with, its chart, its option chain when it has one, a
 * market alert on it (M10.2), five levels of depth, and taking it out of the
 * list. An index has no order book and cannot be traded, so it gets the
 * chart, the option chain and the alert only.
 */
export function SymbolSheet({
  row,
  listName,
  apiKey,
  marketOpen,
  feed,
  now,
  onClose,
  onOrder,
  onAlert,
  onRemove,
  onAddToList,
  pin,
  arrange,
  flags,
  readOnly,
  follow,
  offer,
  chartWith,
  alertOn,
}: {
  row: LiveRow | null
  listName: string
  apiKey: string | null
  /** Whether this instrument's market is open. */
  marketOpen: boolean | null
  feed: FeedState
  now: number
  onClose: () => void
  onOrder: (order: OrderRequest) => void
  /** The market alert form on this instrument, from its snapped live price. */
  onAlert: (alert: AlertPrefill) => void
  /** Absent where the instrument is not in a list the owner keeps (a screener's results). */
  onRemove?: (item: WatchlistItem) => void
  /** Where the instrument is not a list's row (an option leg on the options screen): "Add to watchlist", drawn only when given. */
  onAddToList?: (item: WatchlistItem) => void
  /** A row a screener put here: Pin keeps it in the list while it stops matching (M9 UI7). */
  pin?: PinControl | null
  /** v2 (F5): Move to section and Copy to another list; absent where the list is not an own one. */
  arrange?: ArrangeActions
  /** v2 (F8): the five flag names; present while the switch is on. The flag and note block shows only then. */
  flags?: readonly FlagName[]
  /** v2 (F8): a family render. The flag, the note and everything private are absent, not disabled. */
  readOnly?: boolean
  /** v2 (F11): this is a follow row's sheet. */
  follow?: FollowSheet
  /** v2 (F11): the underlying's sheet offers the two follow rows. */
  offer?: FollowOffer
  /** M4.13 N1.5: a combination's chart beside this one ("Chart with the other side"). */
  chartWith?: { label: string; to: string }
  /** M10.2: a second way into the alert form, on a kind of its own (an option leg's figures). */
  alertOn?: AlertOn
}) {
  if (!row) return null
  return (
    <Sheet
      key={follow ? row.key : row.item.id} // F11: a follow row's sheet is the contract it shows
      row={row}
      listName={listName}
      apiKey={apiKey}
      marketOpen={marketOpen}
      feed={feed}
      now={now}
      onClose={onClose}
      onOrder={onOrder}
      onAlert={onAlert}
      onRemove={onRemove}
      onAddToList={onAddToList}
      pin={pin}
      arrange={arrange}
      flags={flags}
      readOnly={readOnly}
      follow={follow}
      offer={offer}
      chartWith={chartWith}
      alertOn={alertOn}
    />
  )
}

function Sheet({
  row,
  listName,
  apiKey,
  marketOpen,
  feed,
  now,
  onClose,
  onOrder,
  onAlert,
  onRemove,
  onAddToList,
  pin,
  arrange,
  flags,
  readOnly,
  follow,
  offer,
  chartWith,
  alertOn,
}: Parameters<typeof SymbolSheet>[0] & { row: LiveRow }) {
  const { item } = row
  const named = follow
    ? { title: follow.title, detail: follow.detail }
    : describe(item.symbol, item.exchange)
  const tradable = !isIndex(item.exchange)
  const chain = useOptionChain(item)
  // An order on something already held uses its product (`ticket/held.ts`): the picker starts
  // on the product that holds the contract, and a product picked here stands. Starting on it is
  // not a pick, so nothing is remembered for the segment. Not held: the ticket's own rule.
  const [usual] = useState(() => ticketProduct(item.exchange))
  const [picked, setPicked] = useState<Product | undefined>(undefined)
  const held = useHeldOf(item.symbol, item.exchange)
  const product = picked ?? held?.product ?? usual
  const heldWords =
    held && tradable
      ? heldSheetWords(
          [
            {
              side: optionSide(item.symbol, item.exchange),
              exchange: item.exchange,
              marks: held.marks,
              picked,
            },
          ],
          held.unread
        )
      : null
  const contract = useQuery({
    queryKey: ['sudarshan', 'contract', item.exchange, item.symbol],
    queryFn: () => contractOf(apiKey ?? '', item.symbol, item.exchange),
    enabled: tradable && apiKey !== null,
    staleTime: 6 * 60 * 60_000,
    retry: false,
  })
  const line = statusLine({
    now,
    marketOpen,
    lastTickAt: row.tickAt,
    lastUpdateAt: row.view.at,
    connected: feed.connected,
    fallback: feed.fallback,
  })
  const order = (action: 'BUY' | 'SELL') => {
    if (contract.data) onOrder({ item, action, contract: contract.data, product })
  }
  // M10.2: market alerts cover NSE, BSE, NFO, BFO and their indices; anything else says why.
  const alertWhy = useWhyNot(isCovered(item.exchange) ? null : NOT_FOR.exchange)
  const alertPrefill = (): AlertPrefill => ({
    symbol: item.symbol,
    exchange: item.exchange,
    tick: contract.data?.tickSize ?? null,
    price: row.view.ltp,
  })
  const setAlert = () => onAlert(alertPrefill())

  return (
    <BottomSheet
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={named.title}
      description={named.detail}
      wrap
      aside={
        <div className="pt-1.5">
          <Figures {...figuresOf(row)} size="sheet" decimals={priceDecimals(item.exchange)} />
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        <LiveLine line={line} now={now} className="flex" />

        {follow && (
          <div data-follow-sheet="true" className="flex flex-col gap-2">
            <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-[color:var(--text-secondary)]">
              <span className="rounded-md bg-[color:var(--primary-tint)] px-1.5 py-0.5 text-xs font-bold text-primary">
                {follow.chip}
              </span>
              {follow.help}
            </p>
            {follow.moved && (
              <output className="flex items-center justify-between gap-2 rounded-[0.875rem] bg-[color:var(--surface-2)] px-3 py-2">
                <span className="text-sm font-semibold">{follow.moved.words}</span>
                <button
                  type="button"
                  onClick={follow.moved.onShow}
                  className={cn(OUTLINED, 'shrink-0')}
                >
                  Show
                </button>
              </output>
            )}
          </div>
        )}

        {tradable && (
          <div className="flex flex-col gap-2">
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={!contract.data}
                onClick={() => order('BUY')}
                className={cn(
                  ACTION,
                  'bg-[color:var(--buy-solid)] font-bold tracking-wide text-white hover:opacity-90 disabled:opacity-50'
                )}
              >
                BUY
              </button>
              <button
                type="button"
                disabled={!contract.data}
                onClick={() => order('SELL')}
                className={cn(
                  ACTION,
                  'bg-[color:var(--sell-solid)] font-bold tracking-wide text-white hover:opacity-90 disabled:opacity-50'
                )}
              >
                SELL
              </button>
            </div>
            {contract.isPending && apiKey !== null && (
              <p className="text-xs font-medium text-muted-foreground">Reading the lot size.</p>
            )}
            {contract.isError && (
              <p className="flex flex-wrap items-center gap-x-2 text-xs font-medium text-[color:var(--warning-text)]">
                The lot size could not be read, so the order ticket stays shut.
                <button
                  type="button"
                  onClick={() => void contract.refetch()}
                  className="min-h-12 font-semibold text-[color:var(--brand)] underline underline-offset-2"
                >
                  Try again
                </button>
              </p>
            )}
            {heldWords && (
              <p
                data-held-line="true"
                className="text-sm font-semibold text-[color:var(--text-secondary)]"
              >
                {heldWords}
              </p>
            )}
            <ProductPick
              exchange={item.exchange}
              product={product}
              onPick={(choice) => {
                rememberProduct(item.exchange, choice)
                setPicked(choice)
              }}
            />
          </div>
        )}

        <div className="grid grid-cols-2 gap-2">
          <Link to={chartPath(item.symbol, item.exchange)} className={OUTLINED}>
            <CandlestickChart aria-hidden="true" className="size-5" />
            Chart
          </Link>
          {chartWith && (
            <Link to={chartWith.to} className={OUTLINED}>
              <CandlestickChart aria-hidden="true" className="size-5" />
              {chartWith.label}
            </Link>
          )}
          {chain && (
            <Link to={chainPath(chain)} className={OUTLINED}>
              <Layers aria-hidden="true" className="size-5" />
              Option chain
            </Link>
          )}
          <button
            type="button"
            {...alertWhy.button(setAlert)}
            className={alertWhy.why ? UNAVAILABLE : OUTLINED}
          >
            <BellPlus aria-hidden="true" className="size-5" />
            Set alert
          </button>
          {alertOn && !alertWhy.why && (
            <button
              type="button"
              onClick={() => onAlert({ ...alertPrefill(), kind: alertOn.kind })}
              className={cn(OUTLINED, 'col-span-2')}
            >
              <BellPlus aria-hidden="true" className="size-5" />
              {alertOn.label}
            </button>
          )}
          {onAddToList && !readOnly && (
            <button type="button" onClick={() => onAddToList(item)} className={OUTLINED}>
              <ListPlus aria-hidden="true" className="size-5" />
              Add to watchlist
            </button>
          )}
        </div>
        <WhyNot why={alertWhy.why} id={alertWhy.id} told={alertWhy.told} />

        {tradable && apiKey !== null && <Depth item={item} marketOpen={marketOpen} now={now} />}

        {offer && !follow && !readOnly && chain && UNDERLYING_EXCHANGES.has(item.exchange) && (
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => offer.onAdd('atm_option', item)}
              className={OUTLINED}
            >
              Add ATM row
            </button>
            <button
              type="button"
              onClick={() => offer.onAdd('month_future', item)}
              className={OUTLINED}
            >
              Add current-month FUT row
            </button>
          </div>
        )}

        {follow && (
          <div className="grid grid-cols-2 gap-2">
            <button type="button" onClick={follow.onEdit} className={OUTLINED}>
              <Pencil aria-hidden="true" className="size-5" />
              Edit row
            </button>
            <button
              type="button"
              onClick={follow.onRemove}
              className={cn(OUTLINED, 'text-[color:var(--down)]')}
            >
              <Trash2 aria-hidden="true" className="size-5" />
              Remove row
            </button>
          </div>
        )}

        {pin && !follow && (
          <div className="flex flex-col gap-1">
            <button
              type="button"
              disabled={pin.pending}
              onClick={pin.onToggle}
              className={cn(ACTION, 'justify-start px-1 hover:bg-accent')}
            >
              {pin.pinned ? (
                <PinOff aria-hidden="true" className="size-5" />
              ) : (
                <Pin aria-hidden="true" className="size-5" />
              )}
              {pin.pinned ? 'Unpin: let the screen remove it' : 'Pin: keep it in the list'}
            </button>
            {pin.problem && (
              <p role="alert" className="px-1 text-[0.8125rem] font-semibold text-destructive">
                {pin.problem}
              </p>
            )}
          </div>
        )}

        {arrange && !follow && (
          <div className="grid grid-cols-2 gap-2">
            {arrange.onSection && (
              <button type="button" onClick={() => arrange.onSection?.(item)} className={OUTLINED}>
                <FolderInput aria-hidden="true" className="size-5" />
                Move to section
              </button>
            )}
            <button type="button" onClick={() => arrange.onCopy(item)} className={OUTLINED}>
              <Copy aria-hidden="true" className="size-5" />
              Copy to another list
            </button>
          </div>
        )}

        {flags && !readOnly && !follow && (
          <SymbolMarks k={`${item.exchange}:${item.symbol}`.toUpperCase()} names={flags} /> // F8
        )}

        {onRemove && !follow && (
          <button
            type="button"
            onClick={() => onRemove(item)}
            className={cn(ACTION, 'justify-start px-1 text-[color:var(--down)] hover:bg-accent')}
          >
            <Trash2 aria-hidden="true" className="size-5" />
            Remove from {listName}
          </button>
        )}
      </div>
    </BottomSheet>
  )
}
