/**
 * All the picked legs from one confirmation (M11.7), under "Trade the legs". Shown only where the
 * server's setting offers it (`SUDARSHAN_LEGS_TOGETHER`, off as shipped).
 *
 * The confirmation says everything that will be asked before anything is: every leg in the order
 * it goes, its price rule, its product, the margin for the set, and what happens when one leg does
 * not go. One tap then asks the server once (`legsRun.ts`); the server places the legs one at a
 * time with the app's own order call, bought legs first, and stops at the first that is refused,
 * not confirmed or not filled (sudarshan/books/legs.py).
 *
 * What became of each leg shows here as it happens, and stays when the sheet or the page is left.
 * Nothing is undone by itself: a set that stopped says what filled and offers the app's own Exit
 * for each, the same call, the same question and the same hold as on Positions
 * (`closePositionSend`, `sendHeld`).
 */
import {
  Ban,
  CheckCircle2,
  Clock,
  Hourglass,
  Layers,
  LogOut,
  TriangleAlert,
  XCircle,
} from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { roundToTick, tickDecimals } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import {
  ACTION,
  ActionWords,
  BUY_FILL,
  Confirm,
  OUTLINED,
  SANDBOX_SENTENCE,
  SELL_FILL,
} from '@/sudarshan/books/cards/parts'
import { useOrderFeature } from '@/sudarshan/books/orderFeatures'
import { closePositionSend } from '@/sudarshan/books/orderSends'
import { exitMark, isHeld, sendHeld, sentMarksNow, useSentMarks } from '@/sudarshan/books/sent'
import { contractWords, formatAmount, formatRupees } from '@/sudarshan/dashboard/format'
import { type HeldBook, heldTicket } from '@/sudarshan/ticket/held'
import {
  PRODUCT_MEANING,
  type Product,
  productsFor,
  ticketProduct,
} from '@/sudarshan/ticket/productPref'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import type { Position } from '@/types/trading'
import { MarginAll } from './LegsMargin'
import { clearLegsRun, placeTogether, useLegsRun } from './legsRun'
import {
  endWords,
  filledLegs,
  type LegState,
  type PriceRule,
  type SetLeg,
  setOf,
  stateWords,
  type ToldLeg,
  toldName,
} from './legsTogether'
import { legWords, type PayoffLeg, tradeOrder } from './payoff'
import { useSheets } from './sheets'
import { earlierOf, earlierWords, setKeyOf } from './tradeMemory'

const units = (quantity: number) => formatAmount(Math.abs(quantity), 0)
const NOTE = 'text-sm leading-snug font-medium text-[color:var(--text-secondary)]'
const WARN = 'flex items-start gap-1.5 text-sm font-semibold text-[color:var(--warning-text)]'

const CHECK_ORDERS = 'Not confirmed: check Orders'

/** How long after a set is over the positions are read once more: Upstox's book can lag a fill. */
export const POSITIONS_AGAIN_MS = 2_000

// ---- what became of the legs ---------------------------------------------------------------------

const LOOK: Record<LegState, { icon: typeof Clock; tone: string }> = {
  waiting: { icon: Clock, tone: 'text-[color:var(--text-tertiary)]' },
  sending: { icon: Hourglass, tone: 'text-[color:var(--text-secondary)]' },
  sent: { icon: Hourglass, tone: 'text-[color:var(--warning-text)]' },
  working: { icon: Clock, tone: 'text-[color:var(--warning-text)]' },
  part: { icon: Clock, tone: 'text-[color:var(--warning-text)]' },
  filled: { icon: CheckCircle2, tone: 'text-[color:var(--up)]' },
  refused: { icon: XCircle, tone: 'text-[color:var(--down)]' },
  cancelled: { icon: Ban, tone: 'text-[color:var(--text-secondary)]' },
  unconfirmed: { icon: TriangleAlert, tone: 'text-[color:var(--warning-text)]' },
  not_sent: { icon: Ban, tone: 'text-[color:var(--text-tertiary)]' },
}

function ToldRow({
  number,
  name,
  state,
  words,
}: {
  number: number
  name: string
  state: LegState
  words: string
}) {
  const { icon: Icon, tone } = LOOK[state]
  return (
    <li
      data-set-leg={name}
      data-set-state={state}
      className="flex flex-col gap-0.5 border-b border-[color:var(--divider)] py-2 last:border-b-0"
    >
      <span className="text-[0.9375rem] font-bold">
        {number}. {name}
      </span>
      <span className={cn('flex items-start gap-1.5 text-sm font-semibold', tone)}>
        <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span className="min-w-0 [overflow-wrap:anywhere]">{words}</span>
      </span>
    </li>
  )
}

/** The app's own Exit for what one leg left open: asks first, sent once, held as on Positions. */
function LegExit({
  leg,
  position,
  sandbox,
  refresh,
}: {
  leg: ToldLeg
  position: Position | undefined
  sandbox: boolean
  refresh: () => Promise<void>
}) {
  const marks = useSentMarks()
  const [asked, setAsked] = useState<Position | null>(null)
  const name = contractWords(leg.symbol).name
  if (!position) {
    return (
      <p className={NOTE}>
        {name}: Positions does not show it yet. Its Exit is on{' '}
        <Link to="/positions" className="font-semibold text-[color:var(--brand)] underline">
          Positions
        </Link>
        .
      </p>
    )
  }
  const quantity = Number(position.quantity) || 0
  const id = `${position.exchange}:${position.symbol}:${position.product}`
  const held = isHeld(exitMark(marks, sandbox, id))
  const verb = quantity > 0 ? 'sell' : 'buy'
  const more = Math.abs(quantity) > leg.filled
  return (
    <>
      <button
        type="button"
        aria-haspopup="dialog"
        disabled={held}
        onClick={() => setAsked(position)}
        className={cn(ACTION, 'w-full', quantity > 0 ? SELL_FILL : BUY_FILL)}
      >
        <LogOut aria-hidden="true" className="size-4 shrink-0" />
        <ActionWords sandbox={sandbox}>
          {held ? `Exit sent: ${name}` : `Exit ${name}: ${verb} ${units(quantity)}`}
        </ActionWords>
      </button>
      <Confirm
        open={asked !== null}
        title={`Exit ${name}?`}
        description={`${quantity > 0 ? 'Sells' : 'Buys'} ${units(quantity)} (${position.product}) at market price${sandbox ? ' in the sandbox' : ''} to close this position.${more ? ` That is all you hold of it, more than the ${units(leg.filled)} of this set.` : ''} ${sandbox ? SANDBOX_SENTENCE : 'This cannot be undone.'}`}
        cancelLabel="Keep it"
        confirmLabel="Exit"
        confirmClassName={quantity > 0 ? SELL_FILL : BUY_FILL}
        onConfirm={() => {
          if (!asked || isHeld(exitMark(sentMarksNow(), sandbox, id))) return
          const target = {
            id,
            was: Number(asked.quantity) || 0,
            exchange: asked.exchange,
            symbol: asked.symbol,
            product: asked.product,
          }
          void sendHeld('exit', sandbox, [target], () =>
            closePositionSend(asked, () => void refresh())
          )
        }}
        onClose={() => setAsked(null)}
      />
    </>
  )
}

function Result({
  legs,
  sandbox,
  positions,
  refresh,
}: {
  legs: readonly PayoffLeg[]
  sandbox: boolean
  positions: readonly Position[] | null
  refresh: () => Promise<void>
}) {
  const run = useLegsRun()
  const card = useRef<HTMLDivElement | null>(null)
  const state = run?.state
  // The sheet has just closed over it: the first leg's line comes into view.
  useEffect(() => {
    if (state === 'placing') card.current?.scrollIntoView?.({ block: 'nearest' })
  }, [state])
  // What the set left open is read once it is over, and once more a moment later.
  const read = useRef(refresh)
  read.current = refresh
  useEffect(() => {
    if (state !== 'over' && state !== 'lost') return
    void read.current()
    const timer = setTimeout(() => void read.current(), POSITIONS_AGAIN_MS)
    return () => clearTimeout(timer)
  }, [state])
  if (!run) return null
  const told = run.told
  const lost = run.state === 'lost'
  const rows = told
    ? told.legs.map((leg) => {
        // An answer lost in the middle: what had not ended by then may have gone since.
        const known = !lost || leg.over
        return {
          name: toldName(leg, legs),
          state: known ? leg.state : 'unconfirmed',
          words: known ? stateWords(leg, sandbox) : CHECK_ORDERS,
        }
      })
    : tradeOrder(legs).map((leg) => ({
        name: legWords(leg),
        state: (lost ? 'unconfirmed' : 'waiting') as LegState,
        words: lost ? CHECK_ORDERS : 'Waiting for its turn',
      }))
  const open = told && run.state === 'over' && told.stopped !== '' ? filledLegs(told) : []
  const positionOf = (leg: ToldLeg) =>
    positions?.find(
      (row) =>
        row.symbol === leg.symbol &&
        row.exchange === leg.exchange &&
        row.product === leg.product &&
        Math.sign(Number(row.quantity) || 0) === (leg.action === 'BUY' ? 1 : -1)
    )
  return (
    <div ref={card} data-legs-run={run.state} className="flex flex-col gap-2">
      <div aria-live="polite" className="flex flex-col gap-1">
        {run.state === 'placing' && (
          <p className="flex items-start gap-1.5 text-sm font-semibold">
            <Hourglass aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            Placing the legs one after another. Do not place them again meanwhile.
          </p>
        )}
        {run.state === 'over' && told && (
          <p
            data-set-end={told.stopped || 'sent'}
            className={told.stopped ? WARN : 'text-sm font-semibold'}
          >
            {told.stopped && (
              <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            )}
            <span className="min-w-0">{endWords(told, legs, sandbox)}</span>
          </p>
        )}
        {(run.state === 'refused' || run.state === 'lost') && (
          <p data-set-end={run.state} className={WARN}>
            <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            <span className="min-w-0">{run.message}</span>
          </p>
        )}
      </div>
      {run.state !== 'refused' && (
        <ol className="flex flex-col">
          {rows.map((row, i) => (
            <ToldRow key={row.name} number={i + 1} {...row} />
          ))}
        </ol>
      )}
      {open.length > 0 && (
        <section aria-label="What this set left open" className="flex flex-col gap-2">
          <p className={NOTE}>
            {open.map((leg) => toldName(leg, legs)).join(', ')} {open.length === 1 ? 'is' : 'are'}{' '}
            filled and nothing is undone by itself. Keep {open.length === 1 ? 'it' : 'them'}, or
            exit here at market.
          </p>
          {open.map((leg) => (
            <LegExit
              key={leg.symbol}
              leg={leg}
              position={positionOf(leg)}
              sandbox={sandbox}
              refresh={refresh}
            />
          ))}
        </section>
      )}
      {run.state !== 'placing' && (
        <div className="flex flex-wrap gap-2">
          {run.state !== 'refused' && (
            <>
              <Link to="/orderbook" className={cn(OUTLINED, 'flex-1')}>
                Orders
              </Link>
              <Link to="/positions" className={cn(OUTLINED, 'flex-1')}>
                Positions
              </Link>
            </>
          )}
          <button type="button" onClick={clearLegsRun} className={cn(OUTLINED, 'flex-1')}>
            Done
          </button>
        </div>
      )}
    </div>
  )
}

// ---- the confirmation ----------------------------------------------------------------------------

function Choice<T extends string>({
  label,
  value,
  options,
  onPick,
}: {
  label: string
  value: T
  options: ReadonlyArray<{ value: T; name: string; meaning?: string }>
  onPick: (value: T) => void
}) {
  const id = useId()
  return (
    <fieldset className="flex flex-col gap-1">
      <legend id={id} className="pb-1 text-sm font-semibold text-[color:var(--text-secondary)]">
        {label}
      </legend>
      <div className="grid grid-cols-2 gap-2">
        {options.map((each) => (
          <label
            key={each.value}
            className={cn(
              'flex min-h-12 cursor-pointer items-center justify-center rounded-[0.875rem] border px-2 text-center text-sm leading-tight font-semibold has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring',
              each.value === value
                ? 'border-[color:var(--brand)] bg-[color:var(--brand-tint)] text-[color:var(--brand)]'
                : 'border-input bg-card'
            )}
          >
            <input
              type="radio"
              name={id}
              value={each.value}
              checked={each.value === value}
              onChange={() => onPick(each.value)}
              className="sr-only"
            />
            <span>
              {each.name}
              {each.meaning && (
                <span className="block text-xs font-medium text-[color:var(--text-secondary)]">
                  {each.meaning}
                </span>
              )}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

const typed = (words: string): number => Number(words.replace(/,/g, '').trim())

function Review({
  apiKey,
  legs,
  sandbox,
  held,
  onPlace,
  onClose,
}: {
  apiKey: string | null
  legs: readonly PayoffLeg[]
  sandbox: boolean
  held: HeldBook | null
  onPlace: (set: SetLeg[], again: boolean) => void
  onClose: () => void
}) {
  // The legs as they stood when the question opened: a tick moves no price that will be sent.
  const [asked] = useState(() => tradeOrder(legs))
  const exchange = asked[0].exchange
  const [rule, setRule] = useState<PriceRule>('MARKET')
  const [product, setProduct] = useState<Product>(() => ticketProduct(exchange) ?? 'MIS')
  const tickOf = (leg: PayoffLeg) => leg.tickSize ?? 0.05
  const said = (leg: PayoffLeg, price: number) =>
    roundToTick(price, tickOf(leg)).toFixed(tickDecimals(tickOf(leg)))
  const [prices, setPrices] = useState<Record<string, string>>(() =>
    Object.fromEntries(asked.map((leg) => [leg.key, said(leg, leg.last ?? leg.price)]))
  )
  const once = useRef(false)
  const reading = held?.unread === 'reading'
  // A leg already held goes in the product that holds it, as its own ticket would open.
  const holds = (leg: PayoffLeg) => {
    const marks = held?.marks.get(leg.key)
    const ticket = heldTicket(held, leg.symbol, leg.exchange, product)
    return marks && marks.length > 0 ? ticket : null
  }
  const productOf = (leg: PayoffLeg): string => holds(leg)?.product ?? product
  const priceOf = (leg: PayoffLeg) => roundToTick(typed(prices[leg.key] ?? ''), tickOf(leg))
  const missing = rule === 'LIMIT' ? asked.find((leg) => !(priceOf(leg) > 0)) : undefined
  const live = useMemo(() => new Map(legs.map((leg) => [leg.key, leg.last])), [legs])
  const before = earlierOf(setKeyOf(asked, sandbox))
  const placed = asked.filter((leg) => leg.key in before)
  const sold = asked.some((leg) => leg.side === -1)
  const bought = asked.some((leg) => leg.side === 1)
  const why = reading
    ? 'Your positions are still being read: a leg you hold goes in its own product.'
    : missing
      ? `Enter a limit price for ${legWords(missing)}.`
      : null
  return (
    <div className="flex flex-col gap-3">
      <Choice
        label="Price of every leg"
        value={rule}
        onPick={setRule}
        options={[
          { value: 'MARKET', name: 'Market', meaning: 'best price now' },
          { value: 'LIMIT', name: 'Limit', meaning: 'your price' },
        ]}
      />
      <Choice
        label="Product"
        value={product}
        onPick={setProduct}
        options={productsFor(exchange).map((each) => ({
          value: each,
          name: each,
          meaning: PRODUCT_MEANING[each],
        }))}
      />
      <section aria-label="The legs, in the order they go">
        <ol className="flex flex-col">
          {asked.map((leg, i) => {
            const note = holds(leg)?.note
            const last = live.get(leg.key) ?? leg.last
            return (
              <li
                key={leg.key}
                data-set-review={leg.symbol}
                className="flex flex-col gap-1 border-b border-[color:var(--divider)] py-2 last:border-b-0"
              >
                <span className="flex items-center justify-between gap-3">
                  <span className="min-w-0">
                    <span className="block text-[0.9375rem] font-bold">
                      {i + 1}. {legWords(leg)}
                    </span>
                    <span className="block text-sm font-medium text-[color:var(--text-secondary)]">
                      {units(leg.lots * leg.lotSize)} · {productOf(leg)} · last{' '}
                      {last === null ? 'not read' : formatRupees(last)}
                    </span>
                  </span>
                  {rule === 'MARKET' ? (
                    <span className="shrink-0 text-sm font-semibold">At market</span>
                  ) : (
                    <input
                      type="text"
                      inputMode="decimal"
                      enterKeyHint="done"
                      autoComplete="off"
                      aria-label={`Limit price for ${legWords(leg)}`}
                      value={prices[leg.key] ?? ''}
                      onChange={(event) =>
                        setPrices((all) => ({ ...all, [leg.key]: event.target.value }))
                      }
                      onBlur={() =>
                        setPrices((all) => {
                          const price = typed(all[leg.key] ?? '')
                          return price > 0 ? { ...all, [leg.key]: said(leg, price) } : all
                        })
                      }
                      className="h-12 w-28 shrink-0 rounded-[0.875rem] border border-input bg-card px-3 text-right text-base font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                  )}
                </span>
                {note && (
                  <span className={NOTE}>{note.replaceAll('its ticket opens', 'it goes')}</span>
                )}
              </li>
            )
          })}
        </ol>
      </section>
      <MarginAll
        apiKey={apiKey}
        legs={asked}
        sandbox={sandbox}
        held={held}
        productOf={productOf}
        warnShort
      />
      <section
        aria-label="If one leg does not go"
        className="flex flex-col gap-1 rounded-lg bg-[color:var(--surface-2)] px-3 py-2"
      >
        <h3 className="text-sm font-bold">If one leg does not go</h3>
        <ul className={cn(NOTE, 'flex list-disc flex-col gap-1 pl-4')}>
          {bought && sold && (
            <li>Bought legs go first. No sold leg goes until every bought one has filled.</li>
          )}
          <li>
            A leg that is refused, not confirmed{bought && sold ? ' or not filled in time' : ''}{' '}
            stops the set: nothing after it is sent.
          </li>
          <li>Nothing is undone by itself. You see what filled, with its Exit.</li>
        </ul>
      </section>
      {held?.unread === true && (
        <p className={WARN}>
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span className="min-w-0">
            Your positions could not be read just now, so check the product of a leg you hold.
          </span>
        </p>
      )}
      {placed.length > 0 && (
        <p data-set-earlier className={WARN}>
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span className="min-w-0">
            {placed
              .map((leg) => `${legWords(leg)} was ${earlierWords(before[leg.key])}`)
              .join('. ')}
            . This places {placed.length === 1 ? 'it' : 'them'} a second time.
          </span>
        </p>
      )}
      <p className={NOTE}>
        {sandbox ? SANDBOX_SENTENCE : 'Real orders go to Upstox. This cannot be undone.'}
      </p>
      {why && (
        <p data-set-why aria-live="polite" className={WARN}>
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span className="min-w-0">{why}</span>
        </p>
      )}
      <div className="flex gap-2">
        <button type="button" onClick={onClose} className={cn(OUTLINED, 'flex-1')}>
          Not now
        </button>
        <button
          type="button"
          disabled={why !== null || apiKey === null}
          onClick={() => {
            if (once.current) return // one tap, one set, however fast it is tapped
            once.current = true
            onPlace(setOf(asked, rule, productOf, priceOf), placed.length > 0)
          }}
          className={cn(
            ACTION,
            'flex-[1.4] bg-primary text-primary-foreground hover:bg-primary/90'
          )}
        >
          <ActionWords sandbox={sandbox}>Place {asked.length} legs</ActionWords>
        </button>
      </div>
    </div>
  )
}

export function PlaceTogether({
  apiKey,
  legs,
  sandbox,
  held,
  positions,
  refresh,
}: {
  apiKey: string | null
  legs: readonly PayoffLeg[]
  sandbox: boolean
  /** What is held, for the product a leg goes in (`ticket/held.ts`). */
  held: HeldBook | null
  /** The positions rows of the same read, for the exits of a set that stopped. */
  positions: readonly Position[] | null
  refresh: () => Promise<void>
}) {
  const offered = useOrderFeature('legs_together', sandbox)
  const run = useLegsRun()
  const sheets = useSheets()
  const open = sheets.sheet?.sheet === 'payoffSet'
  // The question only ever opens from a tap: one restored with the page (a reload, the phone
  // bringing the app back) is closed at once.
  const restored = useRef(open)
  const close = sheets.close
  useEffect(() => {
    if (!restored.current) return
    restored.current = false
    close()
  }, [close])
  // E53: "Place 2 legs in the sandbox" never becomes the question about Live's.
  const askedIn = useRef(sandbox)
  useEffect(() => {
    if (askedIn.current === sandbox) return
    askedIn.current = sandbox
    if (open) close()
  }, [sandbox, open, close])
  const set = setKeyOf(legs, sandbox)
  const mine = run !== null && run.set === set
  if ((!offered && !mine) || legs.length < 2) return null
  const first = contractWords(legs[0].symbol).name.split(' ')[0]
  return (
    <section
      aria-label="Place the legs together"
      className="flex flex-col gap-2 rounded-[1.125rem] border border-[color:var(--border-subtle)] bg-card px-4 py-3 shadow-[var(--shadow-card)]"
    >
      {mine ? (
        <Result legs={legs} sandbox={sandbox} positions={positions} refresh={refresh} />
      ) : (
        <>
          <p className="text-sm font-semibold text-[color:var(--text-secondary)]">
            Or place all {legs.length} from one confirmation{sandbox ? ', in the sandbox' : ''}.
            They go one after another, bought legs first, and stop at the first that does not go.
          </p>
          {run?.state === 'placing' && (
            <p className={WARN}>
              <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span className="min-w-0">Another set of legs is still being placed.</span>
            </p>
          )}
          <button
            type="button"
            aria-haspopup="dialog"
            disabled={run?.state === 'placing' || apiKey === null}
            onClick={() => sheets.open({ sheet: 'payoffSet' })}
            className={cn(OUTLINED, 'text-sm')}
          >
            <Layers aria-hidden="true" className="size-4 shrink-0" />
            Place all {legs.length} legs together
          </button>
        </>
      )}
      <BottomSheet
        open={open && !restored.current}
        onOpenChange={(next) => {
          if (!next) sheets.close()
        }}
        title={`Place ${legs.length} legs together?`}
        description={`${first} · one after another${sandbox ? ' · in the sandbox' : ''}`}
        wrap
      >
        <Review
          apiKey={apiKey}
          legs={legs}
          sandbox={sandbox}
          held={held}
          onClose={sheets.close}
          onPlace={(asked, again) => {
            placeTogether(set, sandbox, asked, again)
            sheets.close()
          }}
        />
      </BottomSheet>
    </section>
  )
}
