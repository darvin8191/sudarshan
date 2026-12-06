import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { type ComboLeg, MAX_LEGS } from '@/sudarshan/chart/combination'
import type { TickDirection } from '@/sudarshan/watchlist/rows'
import { ChainRow, type ChainView, rowSignature } from './ChainRow'
import type { ChainModel } from './model'
import { clockTime } from './TimedRefresh'
import { around, SHOWN_SIDE } from './window'
import { strikeWords } from './words'

const VIEWS: Array<{ view: ChainView; label: string }> = [
  { view: 'price', label: 'Price' },
  { view: 'oi', label: 'OI' },
  { view: 'greeks', label: 'Greeks' },
]

const MORE =
  'inline-flex min-h-12 w-full items-center justify-center rounded-[0.875rem] border border-input bg-card text-sm font-semibold outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring'

/**
 * The Chain tab (M11.1, O5): the strikes around the money, the calls on the left and the puts on
 * the right. Ten strikes either side are drawn first; "Show more strikes" draws the rest of the
 * followed window, and then the far strikes, which are the snapshot's and grey, with their time.
 * The list opens with the at-the-money row in view and does not move under the reader after that.
 */
export function ChainTab({
  model,
  chainKey,
  directions,
  dim,
  startAt = null,
  onOpen,
  onStraddle,
  onCombine,
}: {
  model: ChainModel
  /** Changes with the underlying or the expiry: the list starts again around the money. */
  chainKey: string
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

  // Legs picked by a press for one chart (N1.5): kept for this chain only, four at most.
  const [picks, setPicks] = useState<{
    key: string
    legs: Array<{ strike: number; side: 'ce' | 'pe' }>
  }>({ key: chainKey, legs: [] })
  const picked = picks.key === chainKey ? picks.legs : []
  const pick = useCallback(
    (strike: number, side: 'ce' | 'pe') =>
      setPicks((before) => {
        const legs = before.key === chainKey ? before.legs : []
        const had = legs.some((each) => each.strike === strike && each.side === side)
        const next = had
          ? legs.filter((each) => each.strike !== strike || each.side !== side)
          : [...legs, { strike, side }].slice(-MAX_LEGS)
        return { key: chainKey, legs: next }
      }),
    [chainKey]
  )
  const pickedLegs = picked.flatMap((each) => {
    const leg = model.rows.find((row) => row.strike === each.strike)?.[each.side]
    return leg ? [{ ...each, leg }] : []
  })
  const isPicked = (strike: number, side: 'ce' | 'pe') =>
    picked.some((each) => each.strike === strike && each.side === side)

  const list = useRef<HTMLUListElement>(null)
  // biome-ignore lint/correctness/useExhaustiveDependencies: once for each chain, when its rows are first drawn
  useEffect(() => {
    const row = list.current?.querySelector(`[data-strike="${anchorStrike}"]`)
    row?.scrollIntoView?.({ block: 'center' })
  }, [chainKey])

  return (
    <section aria-label="Option chain" className="flex flex-col gap-2">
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
      <p
        aria-hidden="true"
        className="grid grid-cols-[minmax(0,1fr)_5.25rem_minmax(0,1fr)] px-2 text-xs font-bold text-[color:var(--text-tertiary)]"
      >
        <span>CALL</span>
        <span className="text-center">STRIKE</span>
        <span className="text-right">PUT</span>
      </p>
      {onCombine &&
        (pickedLegs.length === 0 ? (
          <p className="px-1 text-xs font-medium text-[color:var(--text-tertiary)]">
            Press and hold a call or put to pick it; pick two to chart them together.
            <span className="sr-only">
              {' '}
              With a keyboard or a screen reader, use the Pick button after each call and put.
            </span>
          </p>
        ) : (
          <div
            data-picked-bar="true"
            className="sticky top-0 z-10 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-[0.875rem] border bg-card px-3 py-1 shadow-[var(--shadow-card)]"
          >
            <output className="min-w-0 flex-1 text-sm font-semibold">
              Picked:{' '}
              {pickedLegs
                .map((each) => `${strikeWords(each.strike)} ${each.side === 'ce' ? 'CE' : 'PE'}`)
                .join(', ')}
            </output>
            {pickedLegs.length >= 2 && (
              <button
                type="button"
                onClick={() =>
                  onCombine(
                    pickedLegs.map(({ leg }) => ({
                      exchange: leg.exchange,
                      symbol: leg.symbol,
                      side: 1,
                      ratio: 1,
                    }))
                  )
                }
                className="inline-flex min-h-12 items-center rounded-[0.875rem] bg-primary px-3 text-sm font-semibold text-primary-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                Chart together
              </button>
            )}
            <button
              type="button"
              onClick={() => setPicks({ key: chainKey, legs: [] })}
              className="inline-flex min-h-12 items-center rounded-[0.875rem] px-3 text-sm font-semibold text-primary outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
            >
              Clear
            </button>
          </div>
        ))}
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
