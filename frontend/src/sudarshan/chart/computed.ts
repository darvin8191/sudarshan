/**
 * A computed chart's arithmetic (M4.13, C11, N1.2), free of the DOM: an option combination of two
 * to four legs, each bought or sold at a whole ratio (`combination.ts`, owner decision C1). A
 * straddle is two legs bought once each.
 *
 * History. Each leg's candles are read as any instrument's, set on one clock by the combination's
 * rule (a bucket only once every leg has traded in that session, a leg with no candle carrying its
 * last close of that session), and folded by the chart engine's own expression evaluator on the
 * signed expression ("A+B", "2*A-B", "A+B-C-D"): open and close are the signed sums, high and low
 * the higher and lower of those two, because the legs' own highs need not have happened together.
 *
 * Live. One price per leg is kept (`ComboPrices`), and each tick of any leg gives one combined
 * tick: the signed sum of the latest prices, stamped with the later exchange time. The same
 * live-bar builder then forms the candle as it does for one instrument.
 *
 * A computed chart is not an instrument: it has no order book, no volume and cannot be traded.
 */
import type { Bar, BarsRequest, DataFeed } from 'openalgo-charts'
import type { SymbolData } from '@/lib/MarketDataManager'
import type { ServerClock } from '@/lib/trading/liveTicks'
import {
  alignLegs,
  type Combination,
  type ComboBar,
  type ComboLeg,
  expressionOf,
  istSession,
  LETTERS,
  MAX_LEGS,
  problem,
} from './combination'

export type ComputedLeg = ComboLeg
export type ComputedSpec = Combination

/** The most legs a computed chart takes on the phone. */
export const MAX_COMPUTED_LEGS = MAX_LEGS

/** Why a computed chart cannot be drawn from this, in a trader's words; null when it can. */
export const specProblem = (spec: ComputedSpec): string | null => problem(spec)

/**
 * What the history owner is asked for: one name for the combination, sides and ratios included,
 * so a load of another one (or the same legs at another ratio) is another request.
 */
export function computedKey(spec: ComputedSpec): string {
  return spec.legs.map((leg) => `${leg.side * leg.ratio}*${leg.exchange}:${leg.symbol}`).join(',')
}

type TransformTier = typeof import('openalgo-charts/transform')
/** What the fold needs of the engine's transform tier. */
export type Evaluator = Pick<TransformTier, 'evaluateExpression' | 'parseExpression'>

let tier: Promise<TransformTier> | null = null

/**
 * The engine's transform tier, downloaded the first time a computed chart is read and never with
 * the page (`tiers.test.ts`). A download that failed is asked for again by the next read.
 */
export function transformTier(): Promise<TransformTier> {
  tier ??= import('openalgo-charts/transform').catch((error) => {
    tier = null
    throw error
  })
  return tier
}

/** The legs' candles folded into the combination's line, by the engine's evaluator. */
export function foldBars(
  legBars: ReadonlyArray<readonly Bar[]>,
  spec: ComputedSpec,
  engine: Evaluator
): Bar[] {
  if (legBars.length !== spec.legs.length || problem(spec)) return []
  return foldAligned(alignLegs(legBars), spec, engine)
}

/** Legs already on one clock, folded by the engine's evaluator. */
function foldAligned(
  aligned: ReadonlyArray<readonly ComboBar[]>,
  spec: ComputedSpec,
  engine: Evaluator
): Bar[] {
  const named: Record<string, readonly ComboBar[]> = {}
  aligned.forEach((bars, i) => {
    named[LETTERS[i]] = bars
  })
  return engine
    .evaluateExpression(engine.parseExpression(expressionOf(spec)), named)
    .map((bar) => ({
      time: bar.time,
      open: bar.open,
      high: bar.high,
      low: bar.low,
      close: bar.close,
    }))
}

/**
 * One frame's reading of the server's clock (N1.2): the feed stamps each frame with its own time,
 * so that stamp less the moment the frame arrived is a floor under how far the phone's clock is
 * behind. A line that is not a tick off the stream, or carries no stamp, tells nothing.
 */
export function noteFrame(clock: ServerClock, line: SymbolData | undefined): void {
  if (!line || line.updateSource !== 'websocket' || line.lastUpdate === undefined) return
  const stamp = Number(line.data.timestamp)
  if (!Number.isFinite(stamp) || stamp <= 0) return
  clock.noteStamp(stamp > 1e12 ? stamp : stamp * 1000, line.lastUpdate)
}

/**
 * History for a computed chart: every leg through the inner feed (the warm cache in front of REST),
 * then folded. The loading controller sees one feed, so the first load, the repair after each bar
 * closes and paging back all work as they do for one instrument. A leg with no bars fails the
 * whole read: a straddle missing a side is not a chart with a gap.
 */
export class ComputedFeed implements DataFeed {
  /** Each leg's last close from the most recent read, for the first combined tick. */
  lastCloses: Array<number | null> = []
  private spec: ComputedSpec | null = null
  /** Each leg's own candles of the newest session read, by time, for the combined VWAP (N1.4). */
  private session: { day: string; legs: Array<Map<number, ComboBar>> } | null = null
  private readonly inner: DataFeed

  constructor(inner: DataFeed) {
    this.inner = inner
  }

  setSpec(spec: ComputedSpec): void {
    this.spec = spec
    this.lastCloses = []
    this.session = null
  }

  /** Each leg's own candles of the newest session read, oldest first, on one clock. */
  sessionLegs(): { day: string; legs: ComboBar[][] } | null {
    const session = this.session
    if (!session) return null
    return {
      day: session.day,
      legs: session.legs.map((bars) => [...bars.values()].sort((a, b) => a.time - b.time)),
    }
  }

  /** A read's candles of the newest session it covers, kept beside what earlier reads gave. */
  private keepSession(aligned: ComboBar[][]): void {
    const last = aligned[0]?.at(-1)
    if (!last) return
    const day = istSession(last.time)
    if (!this.session || day > this.session.day)
      this.session = { day, legs: aligned.map(() => new Map()) }
    if (day !== this.session.day) return
    const legs = this.session.legs
    aligned.forEach((bars, i) => {
      for (const bar of bars) if (istSession(bar.time) === day) legs[i].set(bar.time, bar)
    })
  }

  async getBars(req: BarsRequest): Promise<Bar[]> {
    const spec = this.spec
    if (!spec || req.symbol !== computedKey(spec)) return []
    const engine = await transformTier()
    const legs = await Promise.all(
      spec.legs.map(async (leg) => {
        const bars = await this.inner.getBars({
          ...req,
          symbol: leg.symbol,
          exchange: leg.exchange,
        })
        if (!bars.length) throw new Error(`No candles were returned for ${leg.symbol}`)
        return bars
      })
    )
    if (problem(spec)) return []
    const aligned = alignLegs(legs)
    if (this.spec === spec) {
      this.lastCloses = legs.map((bars) => bars[bars.length - 1].close)
      this.keepSession(aligned)
    }
    return foldAligned(aligned, spec, engine)
  }
}
