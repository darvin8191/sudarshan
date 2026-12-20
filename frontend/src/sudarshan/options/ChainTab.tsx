import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import type { ComboLeg } from '@/sudarshan/chart/combination'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { FeedLine } from '@/sudarshan/dashboard/live'
import { useHeaderHeight } from '@/sudarshan/layout/headerHeight'
import type { TickDirection } from '@/sudarshan/watchlist/rows'
import { ChainRow, type ChainView, rowSignature } from './ChainRow'
import { SpotChange } from './Header'
import type { ChainModel } from './model'
import { PickBar, useFoldedBar } from './PickBar'
import { MAX_PICKS, type Pick, picksText, readPicks } from './payoff'
import { clockTime } from './TimedRefresh'
import type { LiveChain } from './useChainModel'
import type { HeldMark } from './useHeldRows'
import { around, SHOWN_SIDE } from './window'
import { expiryLabel } from './words'

const VIEWS: Array<{ view: ChainView; label: string }> = [
  { view: 'price', label: 'Price' },
  { view: 'oi', label: 'OI' },
  { view: 'greeks', label: 'Greeks' },
]

const MORE =
  'inline-flex min-h-12 w-full items-center justify-center rounded-[0.875rem] border border-input bg-card text-sm font-semibold outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring'

const dash = (
  <>
    <span aria-hidden="true">&mdash;</span>
    <span className="sr-only">not available</span>
  </>
)

/** What the chain's bar says once the header has scrolled away (N15.3). */
export interface ChainContext {
  underlying: string
  /** ISO. */
  expiry: string
  spot: LiveChain['spot']
  /** The followed window's state, the header's own line. */
  line: FeedLine
  now: number
}

/**
 * The chain's heading (N15.3): the underlying and its spot with the day's change, the expiry with
 * the days left, the feed's state in words, and which side is calls and which is puts, in the
 * rows' own columns. Once the chain is scrolled it sticks below the app's header, and below the
 * picked legs' bar when there is one (`top`), never under either: the chain opens scrolled to the
 * money, where the header is out of sight. Its words wrap rather than run off a narrow screen.
 * Below 360 px with Larger text (`tight`) it gives up the space between its lines, as the picked
 * legs' bar folds there (v0.24.0 phone review L6): every pixel there is the rows'.
 */
function ChainBar({
  context,
  dim,
  top,
  tight,
}: {
  context: ChainContext
  dim: boolean
  top: number
  tight: boolean
}) {
  const { spot } = context
  return (
    <div
      data-chain-bar="true"
      style={{ top }}
      className={cn(
        'sticky z-10 flex flex-col rounded-[0.875rem] border bg-card px-2 shadow-[var(--shadow-card)]',
        tight ? 'pt-0.5 pb-px' : 'gap-0.5 pt-1 pb-0.5'
      )}
    >
      <p
        className={cn(
          'flex flex-wrap items-center gap-x-2 text-sm leading-tight',
          !tight && 'gap-y-0.5'
        )}
      >
        <span className="font-bold whitespace-nowrap">
          {context.underlying}{' '}
          <span data-chain-spot="true" className={cn('tabular-nums', dim && GREY_TEXT)}>
            {spot.ltp === null ? dash : formatPrice(spot.ltp)}
          </span>
        </span>
        <SpotChange change={spot.change} changePct={spot.changePct} quiet={dim} />
        <span
          data-chain-expiry="true"
          className="text-xs font-semibold whitespace-nowrap text-[color:var(--text-secondary)]"
        >
          <span className="sr-only">Expiry </span>
          {expiryLabel(context.expiry, context.now)}
        </span>
        <LiveLine line={context.line} now={context.now} className="ml-auto" />
      </p>
      <p
        aria-hidden="true"
        className={cn(
          'grid grid-cols-[minmax(0,1fr)_5.25rem_minmax(0,1fr)] text-xs font-bold text-[color:var(--text-tertiary)]',
          tight && 'leading-tight'
        )}
      >
        <span>CALL</span>
        <span className="text-center">STRIKE</span>
        <span className="text-right">PUT</span>
      </p>
    </div>
  )
}

const GREY_TEXT = 'text-[color:var(--stale)]'

/**
 * The Chain tab (M11.1, O5): the strikes around the money, the calls on the left and the puts on
 * the right. Ten strikes either side are drawn first; "Show more strikes" draws the rest of the
 * followed window, and then the far strikes, which are the snapshot's and grey, with their time.
 * The list opens with the at-the-money row in view and does not move under the reader after that.
 * Its bar (N15.3) keeps the spot, the expiry and the sides on screen wherever the list stands.
 */
export function ChainTab({
  model,
  chainKey,
  context,
  directions,
  dim,
  startAt = null,
  onOpen,
  onStraddle,
  onCombine,
  picks: asked,
  onPicks,
  heldLegs,
  heldUnread = false,
}: {
  model: ChainModel
  /** Changes with the underlying or the expiry: the list starts again around the money. */
  chainKey: string
  /** What the bar over the rows says (N15.3). */
  context: ChainContext
  directions: ReadonlyMap<string, TickDirection>
  /** The followed figures are not current (the socket is down, or they are stale). */
  dim: boolean
  /** The strike the address named: the list opens around it instead of the money. */
  startAt?: number | null
  onOpen: (strike: number, side: 'ce' | 'pe') => void
  /** Tapping a strike opens its straddle. */
  onStraddle?: (strike: number) => void
  /** The legs picked by a press, on the full chart together (M4.13, N1.5). Absent, no picking. */
  onCombine?: (legs: ComboLeg[]) => void
  /**
   * N11.4: the picked legs as the address holds them (`payoff.ts` `picksText`), and what to do
   * when they change, so the picks survive a reload. Left out, they are kept here for this visit.
   */
  picks?: string | null
  onPicks?: (text: string) => void
  /** N15.4: the open positions by contract (EXCHANGE:SYMBOL), marked on the legs held. */
  heldLegs?: ReadonlyMap<string, readonly HeldMark[]>
  /** N15.4: the last read of the positions failed, so a strike held may not be marked. */
  heldUnread?: boolean
}) {
  const [view, setView] = useState<ChainView>('price')
  const [shown, setShown] = useState<{ key: string; stage: 'near' | 'window' | 'all' }>({
    key: chainKey,
    stage: 'near',
  })
  const stage = shown.key === chainKey ? shown.stage : 'near'
  const strikes = useMemo(() => model.rows.map((row) => row.strike), [model.rows])
  // The rows drawn are fixed when the chain opens: the money walking does not move the list.
  const [anchor, setAnchor] = useState<{ key: string; strike: number } | null>(null)
  const anchored = anchor !== null && anchor.key === chainKey
  const start = startAt !== null && strikes.includes(startAt) ? startAt : model.atm
  const anchorStrike = anchored ? anchor.strike : start
  useEffect(() => {
    if (!anchored && start !== null) setAnchor({ key: chainKey, strike: start })
  }, [anchored, chainKey, start])
  const near = useMemo(
    () => new Set(around(strikes, anchorStrike, SHOWN_SIDE)),
    [strikes, anchorStrike]
  )
  const rows = model.rows.filter((row) =>
    stage === 'all'
      ? true
      : stage === 'window'
        ? row.live || near.has(row.strike)
        : near.has(row.strike)
  )
  const hiddenLive = model.rows.some((row) => row.live && !near.has(row.strike))
  const wings = model.rows.filter((row) => !row.live).length
  const maxOi = Math.max(0, ...rows.flatMap((row) => [row.ce?.oi ?? 0, row.pe?.oi ?? 0]))

  // Legs picked by a press (N1.5), each with a side and lots (N11.4): four at most, of this chain
  // only. A pick whose contract this chain does not list is not shown and is dropped on the next
  // change.
  const [own, setOwn] = useState<{ key: string; picks: Pick[] }>({ key: chainKey, picks: [] })
  const legOf = useMemo(() => {
    const byKey = new Map<string, { strike: number; side: 'ce' | 'pe'; lot: number | null }>()
    for (const row of model.rows)
      for (const side of ['ce', 'pe'] as const) {
        const leg = row[side]
        if (leg) byKey.set(leg.key, { strike: row.strike, side, lot: leg.lot })
      }
    return (pick: Pick) => byKey.get(`${pick.exchange}:${pick.symbol}`) ?? null
  }, [model.rows])
  const held = onPicks ? (readPicks(asked ?? null) ?? []) : own.key === chainKey ? own.picks : []
  const picks = held.filter((each) => legOf(each) !== null)
  const pickedKeys = new Set(picks.map((each) => `${each.exchange}:${each.symbol}`))
  const state = useRef({ picks, onPicks, chainKey, rows: model.rows })
  state.current = { picks, onPicks, chainKey, rows: model.rows }
  const setPicks = useCallback((next: Pick[]) => {
    const now = state.current
    if (now.onPicks) now.onPicks(picksText(next))
    else setOwn({ key: now.chainKey, picks: next })
  }, [])
  const pick = useCallback(
    (strike: number, side: 'ce' | 'pe') => {
      const now = state.current
      const leg = now.rows.find((row) => row.strike === strike)?.[side]
      if (!leg) return
      const had = now.picks.some(
        (each) => each.symbol === leg.symbol && each.exchange === leg.exchange
      )
      setPicks(
        had
          ? now.picks.filter((each) => each.symbol !== leg.symbol || each.exchange !== leg.exchange)
          : [
              ...now.picks,
              { exchange: leg.exchange, symbol: leg.symbol, side: 1 as const, lots: 1 },
            ].slice(-MAX_PICKS)
      )
    },
    [setPicks]
  )
  const isPicked = (strike: number, side: 'ce' | 'pe') => {
    const leg = model.rows.find((row) => row.strike === strike)?.[side]
    return leg ? pickedKeys.has(leg.key) : false
  }

  // N15.3: the bar sticks below the app's header and, when legs are picked, below their bar,
  // whose height is measured: it wraps with the text size and the number of legs.
  const under = useHeaderHeight()
  const tight = useFoldedBar()
  const section = useRef<HTMLElement>(null)
  const pickedShown = onCombine !== undefined && picks.length > 0
  const [picked, setPicked] = useState(0)
  useLayoutEffect(() => {
    const bar = pickedShown
      ? section.current?.querySelector<HTMLElement>('[data-picked-bar]')
      : null
    if (!bar) {
      setPicked(0)
      return
    }
    const measure = () => setPicked(Math.ceil(bar.getBoundingClientRect().height))
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(bar)
    return () => observer.disconnect()
  }, [pickedShown])

  const list = useRef<HTMLUListElement>(null)
  // biome-ignore lint/correctness/useExhaustiveDependencies: once for each chain, when its rows are first drawn
  useEffect(() => {
    const row = list.current?.querySelector(`[data-strike="${anchorStrike}"]`)
    row?.scrollIntoView?.({ block: 'center' })
  }, [chainKey])

  return (
    <section ref={section} aria-label="Option chain" className="flex flex-col gap-2">
      <fieldset className="grid grid-cols-3 gap-1 rounded-[0.875rem] bg-[color:var(--surface-2)] p-1">
        <legend className="sr-only">What the second line shows</legend>
        {VIEWS.map((each) => (
          <button
            key={each.view}
            type="button"
            aria-pressed={view === each.view}
            onClick={() => setView(each.view)}
            className={cn(
              'min-h-12 rounded-[0.625rem] text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring',
              view === each.view
                ? 'bg-card font-bold text-primary underline underline-offset-4 shadow-[var(--shadow-card)]'
                : 'text-[color:var(--text-secondary)]'
            )}
          >
            {each.label}
          </button>
        ))}
      </fieldset>
      {onCombine &&
        (picks.length === 0 ? (
          <p className="px-1 text-xs font-medium text-[color:var(--text-tertiary)]">
            Press and hold a call or put to pick it, for its payoff; pick two to chart them
            together.
            <span className="sr-only">
              {' '}
              With a keyboard or a screen reader, use the Pick button after each call and put.
            </span>
          </p>
        ) : (
          <PickBar
            picks={picks}
            lotOf={(each) => legOf(each)?.lot ?? null}
            onChange={setPicks}
            onCombine={onCombine}
          />
        ))}
      <ChainBar
        context={context}
        dim={dim}
        top={under + (pickedShown ? picked : 0)}
        tight={tight}
      />
      {heldUnread && (
        <p data-held-note="true" className="text-xs font-semibold text-[color:var(--warning-text)]">
          Your positions could not be read, so a strike you hold may not be marked. Check Positions.
        </p>
      )}
      {view === 'oi' && model.oiFromSnapshot && (
        <p data-oi-as-of="true" className="text-xs font-semibold text-[color:var(--stale)]">
          Open interest as of {clockTime(model.asOf)} · prices move with ticks
        </p>
      )}
      <ul ref={list} data-chain-rows={stage} className="flex flex-col">
        {rows.map((row) => {
          const extra = {
            ceTick: (row.live && row.ce ? directions.get(row.ce.key) : null) ?? null,
            peTick: (row.live && row.pe ? directions.get(row.pe.key) : null) ?? null,
            grey: dim || !row.live,
            maxOi,
            itm:
              model.spot === null || row.strike === model.spot
                ? null
                : row.strike < model.spot
                  ? ('ce' as const)
                  : ('pe' as const),
          }
          return (
            <ChainRow
              key={row.strike}
              row={row}
              view={view}
              {...extra}
              onOpen={onOpen}
              onStraddle={onStraddle}
              onPick={onCombine ? pick : undefined}
              pickedCe={isPicked(row.strike, 'ce')}
              pickedPe={isPicked(row.strike, 'pe')}
              heldCe={row.ce ? heldLegs?.get(row.ce.key) : undefined}
              heldPe={row.pe ? heldLegs?.get(row.pe.key) : undefined}
              signature={rowSignature(row, view, extra)}
            />
          )
        })}
      </ul>
      {stage === 'all' && wings > 0 && model.wingsAsOf !== null && (
        <p data-wings-note="true" className="text-xs font-semibold text-muted-foreground">
          Far strikes are as of {clockTime(model.wingsAsOf)} · not real-time
        </p>
      )}
      {stage === 'near' && hiddenLive && (
        <button
          type="button"
          onClick={() => setShown({ key: chainKey, stage: 'window' })}
          className={MORE}
        >
          Show more strikes
        </button>
      )}
      {(stage === 'window' || (stage === 'near' && !hiddenLive)) && wings > 0 && (
        <button
          type="button"
          onClick={() => setShown({ key: chainKey, stage: 'all' })}
          className={MORE}
        >
          Show {wings} far strikes (not real-time)
        </button>
      )}
    </section>
  )
}
