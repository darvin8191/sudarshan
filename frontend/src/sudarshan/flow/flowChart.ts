/**
 * Order flow's host for the chart engine (M4.19, D17). Two views of one day's bars:
 *
 * - **delta**: candles; under them each bar's delta as a column above or below zero; under those the
 *   day's cumulative delta as a line;
 * - **footprint**: the engine's own footprint tier (`openalgo-charts/profile`), three or four bars in
 *   sight: in every cell what was sold at the bid x bought at the ask, the row of most volume framed,
 *   an imbalanced cell filled and pointed at.
 *
 * It opens no socket and reads nothing: the page hands it the bars (`show`), on every push. Panned and
 * pinched as the phone chart. The bar under a finger is told back (`onTouch`), never drawn over.
 */
import {
  type Chart,
  createChart,
  InvalidationLevel,
  type IPrimitive,
  type PriceLine,
  type PrimitiveRenderContext,
  type SeriesApi,
  withAlpha,
} from 'openalgo-charts'
import type { Footprint, FootprintBar } from 'openalgo-charts/profile'
import { chartMotionOptions } from '@/lib/trading/chartMotion'
import { buildChartTheme, resolveCssColor } from '@/lib/trading/chartTheme'
import type { AppMode } from '@/stores/themeStore'
import { CHART_BRANDING } from '@/sudarshan/brand'
import { formatCompact, groupedNumber } from '@/sudarshan/dashboard/format'
import { holdTouchMoves } from '@/sudarshan/touchHold'
import { type FlowBar, filled, rowMiddle } from './bars'
import { AXIS_PX, FOOTPRINT_SLOT_PX, IMBALANCE_RATIO, ROW_PX } from './room'
import type { Gap } from './types'

export type FlowView = 'delta' | 'footprint'

/** Candles in sight when the delta view opens, and the room it keeps while there are only a few. */
export const DELTA_BARS = 60
const FEWEST_SLOTS = 24
const CELL_FONT_PX = 11

export interface FlowChartData {
  /** Changes with the instrument, the day and the timeframe: the view then starts again at its end. */
  key: string
  bars: readonly FlowBar[]
  /** A drawn row's height in rupees; null while no price was judged. */
  height: number | null
  tick: number
  gaps: readonly Gap[]
  /** The timeframe in seconds. */
  span: number
}

/** The bar under the finger, and the price there on the candles' pane; null for nothing touched. */
export interface Touched {
  time: number
  price: number | null
}

/** The bars as the engine's footprint takes them: a cell stands at the middle of its row. */
export function footprintBars(
  bars: readonly FlowBar[],
  height: number,
  tick: number
): FootprintBar[] {
  return bars.map((bar) => ({
    time: bar.time,
    cells: filled(bar.cells).map(([row, sold, bought]) => ({
      price: rowMiddle(row, height, tick),
      bidVol: sold,
      askVol: bought,
    })),
    delta: bar.delta,
    rowSize: height,
    open: bar.open,
    high: bar.high,
    low: bar.low,
    close: bar.close,
  }))
}

/**
 * What a cell must hold to be called an imbalance: no less than an average cell of these bars. A whole
 * quantity, so a push seldom changes it.
 */
export function imbalanceFloor(bars: readonly FlowBar[]): number {
  let total = 0
  let sides = 0
  for (const bar of bars) {
    for (const [, sold, bought] of bar.cells) {
      total += sold + bought
      sides += (sold > 0 ? 1 : 0) + (bought > 0 ? 1 : 0)
    }
  }
  return sides > 0 ? Math.round(total / sides) : 0
}

/** The day's cumulative delta at each bar. */
export function cumulative(bars: readonly FlowBar[]): number[] {
  let sum = 0
  return bars.map((bar) => {
    sum += bar.delta
    return sum
  })
}

const WHOLE = groupedNumber({ maximumFractionDigits: 0 })
/** "+1,240", "−310", "0" on the lower panes' axes, and "−1.2L" where the figure is too long for them. */
export function axisWords(value: number): string {
  const size = Math.round(Math.abs(value))
  if (size === 0) return '0'
  return `${value > 0 ? '+' : '−'}${size < 100_000 ? WHOLE.format(size) : formatCompact(size)}`
}

/** A dashed line and two words where a stretch was not seen (the bars beside it are whole). */
class GapMarks implements IPrimitive {
  private times: number[] = []
  zOrder() {
    return 'bottom' as const
  }
  set(times: number[]): void {
    this.times = times
  }
  draw(ctx: CanvasRenderingContext2D, rc: PrimitiveRenderContext): void {
    const { dpr } = rc
    for (const time of this.times) {
      const index = rc.dataLayer.timeToIndex(time)
      if (index === undefined) continue
      const x = rc.timeScale.indexToX(index) - rc.timeScale.barSpacing / 2
      if (x < 0 || x > rc.plotWidth) continue
      ctx.save()
      ctx.strokeStyle = rc.theme.axisText
      ctx.lineWidth = dpr
      ctx.setLineDash([4 * dpr, 4 * dpr])
      ctx.beginPath()
      ctx.moveTo(Math.round(x * dpr) + 0.5, 0)
      ctx.lineTo(Math.round(x * dpr) + 0.5, rc.plotHeight * dpr)
      ctx.stroke()
      ctx.font = `600 ${11 * dpr}px Barlow, sans-serif`
      ctx.textBaseline = 'top'
      const words = 'Not seen'
      const wide = ctx.measureText(words).width / dpr + 8
      const left = x + wide > rc.plotWidth ? x - wide : x
      ctx.fillStyle = rc.theme.background
      ctx.fillRect((left + 1) * dpr, 3 * dpr, (wide - 2) * dpr, 16 * dpr)
      ctx.fillStyle = rc.theme.axisText
      ctx.fillText(words, (left + 4) * dpr, 5 * dpr)
      ctx.restore()
    }
  }
}

/** A quiet band behind the bar a tap chose, in every pane. */
class ChosenBand implements IPrimitive {
  time: number | null = null
  private readonly colour: string
  constructor(colour: string) {
    this.colour = colour
  }
  zOrder() {
    return 'bottom' as const
  }
  draw(ctx: CanvasRenderingContext2D, rc: PrimitiveRenderContext): void {
    const index = this.time === null ? undefined : rc.dataLayer.timeToIndex(this.time)
    if (index === undefined) return
    const wide = rc.timeScale.barSpacing
    const left = Math.max(0, rc.timeScale.indexToX(index) - wide / 2)
    const right = Math.min(rc.plotWidth, rc.timeScale.indexToX(index) + wide / 2)
    if (right <= left) return
    ctx.fillStyle = this.colour
    ctx.fillRect(left * rc.dpr, 0, (right - left) * rc.dpr, rc.plotHeight * rc.dpr)
  }
}

type Tier = typeof import('openalgo-charts/profile')

/**
 * What a cell is, drawn over the engine's cells so it is told without a colour: a frame in ink around
 * the row of most volume, and in the outer top corner of an imbalanced cell a small wedge on the side
 * that pressed (left sold, right bought), clear of the figure in the middle (E99). Both rules are the engine's own.
 */
class CellMarks implements IPrimitive {
  private bars: readonly FootprintBar[] = []
  floor = 0
  private readonly tier: Tier
  private readonly cells: Footprint
  private readonly ink: string
  constructor(tier: Tier, cells: Footprint, ink: string) {
    this.tier = tier
    this.cells = cells
    this.ink = ink
  }
  zOrder() {
    return 'top' as const
  }
  set(bars: readonly FootprintBar[], floor: number): void {
    this.bars = bars
    this.floor = floor
  }
  draw(ctx: CanvasRenderingContext2D, rc: PrimitiveRenderContext): void {
    const { dpr, timeScale, priceScale } = rc
    const wide = timeScale.barSpacing * WIDTH_FACTOR
    if (wide < 40) return
    const range = timeScale.visibleRange()
    const stats = this.cells.stats()
    ctx.save()
    ctx.beginPath()
    ctx.rect(0, 0, rc.plotWidth * dpr, rc.plotHeight * dpr)
    ctx.clip()
    this.bars.forEach((bar, at) => {
      const index = rc.dataLayer.timeToIndex(bar.time)
      if (index === undefined || index < range.from - 1 || index > range.to + 1) return
      const height = bar.rowSize ?? 0
      const x = timeScale.indexToX(index)
      const edges = (price: number) => {
        const one = priceScale.priceToY(price - height / 2)
        const two = priceScale.priceToY(price + height / 2)
        return { top: Math.min(one, two), tall: Math.abs(one - two) }
      }
      if (stats[at]?.volume > 0) {
        const { top, tall } = edges(stats[at].poc)
        ctx.strokeStyle = this.ink
        ctx.lineWidth = 1.5 * dpr
        ctx.strokeRect((x - wide / 2 + 1) * dpr, top * dpr, (wide - 2) * dpr, tall * dpr)
      }
      if (wide < 56) return
      const found = this.tier.diagonalImbalances(
        bar.cells,
        IMBALANCE_RATIO,
        height || undefined,
        this.floor
      )
      for (const each of found) {
        const { top, tall } = edges(each.price)
        if (tall < ROW_PX - 3) continue
        const buy = each.side === 'buy'
        const edge = buy ? x + wide / 2 - 2 : x - wide / 2 + 2
        const leg = Math.min(7, Math.max(4, (tall - CELL_FONT_PX) / 2))
        const inward = buy ? edge - leg : edge + leg
        const y = top + 1.5
        ctx.fillStyle = rc.theme.background
        ctx.beginPath()
        ctx.moveTo(edge * dpr, y * dpr)
        ctx.lineTo(inward * dpr, y * dpr)
        ctx.lineTo(edge * dpr, (y + leg) * dpr)
        ctx.closePath()
        ctx.fill()
      }
    })
    ctx.restore()
  }
}

const WIDTH_FACTOR = 0.94

export interface BarsInSight {
  from: number
  to: number
  away: boolean
}

/** A pan is over once this long has passed without a move. */
const REST_MS = 150
/** Bars on each side of the ones in sight whose cells are ready before a pan comes to them. */
const REACH_BARS = 24

export interface FlowChartOptions {
  container: HTMLElement
  appMode: AppMode
  view: FlowView
  onTouch(touched: Touched | null): void
  /**
   * The bars in sight, by their index, once a pan or a pinch has come to rest or a bar was added;
   * `away`: the newest one is not among them.
   */
  onView(view: BarsInSight): void
  /** The footprint's drawing could not be loaded: the page says so and offers to try again. */
  onFailed(): void
}

export class FlowChart {
  private readonly container: HTMLElement
  private readonly opts: FlowChartOptions
  private appMode: AppMode
  private view: FlowView
  private chart: Chart
  private price!: SeriesApi
  private delta: SeriesApi | null = null
  private cvd: SeriesApi | null = null
  /** The cumulative delta now, as a line with its figure on the axis. */
  private cvdNow: PriceLine | null = null
  private readonly gaps = new GapMarks()
  private bands: ChosenBand[] = []
  private tier: Tier | null = null
  private footprint: Footprint | null = null
  private marks: CellMarks | null = null
  /** The bars whose cells the footprint has, from the first to the one after the last. */
  private reach = { from: 0, to: 0 }
  private data: FlowChartData | null = null
  /** What is on the chart now, so a push moves the last bar instead of drawing all of them again. */
  private drawn: { key: string; height: number | null; times: number[] } | null = null
  /** The bar a tap chose; a mouse only hovers. */
  private chosen: { time: number; row: number | null } | null = null
  private resting: ReturnType<typeof setTimeout> | undefined
  private told = ''
  private destroyed = false
  private readonly offs: Array<() => void> = []

  constructor(opts: FlowChartOptions) {
    this.opts = opts
    this.container = opts.container
    this.appMode = opts.appMode
    this.view = opts.view
    this.chart = this.build()
    this.offs.push(holdTouchMoves(this.container))
    if (this.view === 'footprint') void this.loadTier()
  }

  /** The day's bars as they are now. */
  show(data: FlowChartData): void {
    if (this.destroyed) return
    this.data = data
    this.draw()
  }

  setView(view: FlowView): void {
    if (view === this.view || this.destroyed) return
    this.view = view
    this.rebuild()
    if (view === 'footprint' && !this.tier) void this.loadTier()
  }

  /** Analyze mode came on or went off: drawn again in its colours, the view kept. */
  setAppMode(mode: AppMode): void {
    if (mode === this.appMode || this.destroyed) return
    this.appMode = mode
    const range = this.drawn ? this.chart.getVisibleLogicalRange() : null
    this.rebuild()
    if (range) this.chart.setVisibleLogicalRange(range)
  }

  /** The tops of the panes, for their names. */
  paneTops(): number[] {
    return this.chart.panes().map((_, i) => this.chart.plotRect(i)?.top ?? 0)
  }

  /** Back to the newest bars. */
  toEnd(): void {
    if (this.destroyed || !this.data) return
    this.toNewest(this.data.bars.length)
    this.tellView()
  }

  destroy(): void {
    if (this.destroyed) return
    this.destroyed = true
    clearTimeout(this.resting)
    for (const off of this.offs.splice(0)) off()
    this.chart.destroy()
  }

  /** The footprint's tier, read once and only when this view is asked for. */
  async loadTier(): Promise<void> {
    try {
      this.tier = await import('openalgo-charts/profile')
    } catch {
      if (!this.destroyed) this.opts.onFailed()
      return
    }
    if (!this.destroyed && this.view === 'footprint') this.rebuild()
  }

  private rebuild(): void {
    this.chart.destroy()
    this.chart = this.build()
    this.draw()
  }

  private build(): Chart {
    this.container.innerHTML = ''
    this.drawn = null
    this.chosen = null
    this.delta = null
    this.cvd = null
    this.cvdNow = null
    this.footprint = null
    this.marks = null
    const footprint = this.view === 'footprint'
    const chart = createChart(this.container, {
      theme: buildChartTheme('light', this.appMode),
      priceAxisWidth: AXIS_PX,
      navigation: footprint
        ? { defaultBarSpacing: FOOTPRINT_SLOT_PX }
        : { defaultVisibleBars: DELTA_BARS },
      timeScale: footprint
        ? { maxBarSpacing: 240, rightOffset: 0.1 }
        : { maxBarSpacing: 60, rightOffset: 1 },
      axisChrome: { barCountdown: false },
      // The rows of bars out of sight must not press the ones in sight flat.
      priceOnlyAutoScale: footprint,
      shortcuts: false,
      ...chartMotionOptions(),
      // Behind the bars and without its plate: the cells reach every corner.
      branding: {
        ...CHART_BRANDING,
        // Under the CVD's own name, which stands at that pane's top left (E98).
        position: footprint ? 'top-left' : 'bottom-left',
        height: 16,
        opacity: footprint ? 0.25 : 0.4,
        zOrder: 'bottom',
        background: 'none',
        borderColor: 'none',
      },
      legendOffset: { top: -10_000, left: 8 },
    })
    const theme = chart.theme()
    this.price = chart.addSeries('candlestick', {
      // The footprint draws the bar; the candles only give it its scale.
      ...(footprint
        ? { style: { bodyVisible: false, wickVisible: false, borderVisible: false } }
        : {}),
    })
    chart.addPrimitive(this.gaps, 0)
    this.bands = (footprint ? [0] : [0, 1, 2]).map((pane) => {
      const band = new ChosenBand(withAlpha(theme.lineColor, 0.16))
      if (pane === 0) chart.addPrimitive(band, pane)
      return band
    })
    if (footprint && this.tier) {
      const drawing = new this.tier.Footprint({
        displayMode: 'imbalance',
        widthFactor: WIDTH_FACTOR,
        font: CELL_FONT_PX,
        minTextHeight: CELL_FONT_PX + 1,
        showCandle: false,
        showEmptyRows: false, // filled here: the engine's own filler expects rows at whole heights
        showDeltaLabels: true,
        showPoc: false, // framed by CellMarks, over the rows beside it
        imbalanceRatio: IMBALANCE_RATIO,
        stackedImbalances: 3,
        buyColor: theme.buy,
        sellColor: theme.sell,
        imbalanceBuyColor: theme.buy,
        imbalanceSellColor: theme.sell,
        candleUpColor: theme.upColor,
        candleDownColor: theme.downColor,
      })
      const marks = new CellMarks(this.tier, drawing, resolveCssColor('var(--text-primary)'))
      chart.addPrimitive(drawing, 0)
      chart.addPrimitive(marks, 0)
      this.footprint = drawing
      this.marks = marks
    }
    if (!footprint) {
      const quiet = { priceLineVisible: false, lastValueVisible: false }
      const axis = { type: 'custom' as const, formatter: axisWords }
      this.delta = chart.addSeries('histogram', { paneIndex: 1, style: quiet, priceFormat: axis })
      this.cvd = chart.addSeries('line', {
        paneIndex: 2,
        style: { ...quiet, color: theme.lineColor, lineWidth: 2 },
        priceFormat: axis,
      })
      chart.setPaneWeight(0, 5)
      chart.setPaneWeight(1, 2)
      chart.setPaneWeight(2, 2)
      for (const pane of [1, 2]) {
        chart.addPriceLine({ id: `zero-${pane}`, price: 0, color: theme.axisLine }, pane)
      }
      this.bands.slice(1).forEach((band, i) => chart.addPrimitive(band, i + 1))
      const now = { id: 'cvd-now', price: 0, color: theme.lineColor, dashed: true }
      this.cvdNow = chart.addPriceLine(now, 2)
    }
    for (const event of ['pan', 'zoom'] as const) {
      chart.on(event, () => {
        if (!this.destroyed && chart === this.chart) this.moved()
      })
    }
    // A finger cannot hover: a tap chooses a bar (and the row under it), and the crosshair stays on it;
    // a second tap there, or beside the bars, goes back to the newest one.
    chart.on('click', ({ point, price, paneIndex }) => {
      if (this.destroyed || chart !== this.chart) return
      const index = Math.round(chart.timeScale.xToIndex(point.x))
      const time = chart.dataLayer.indexToTime(index)
      const at = paneIndex === 0 ? price : null
      const row = at !== null && this.data?.height ? Math.floor(at / this.data.height) : null
      const again = this.chosen?.time === time && this.chosen?.row === row
      this.choose(time === undefined || again ? null : { time, price: at, row, index })
    })
    chart.subscribeCrosshairMove((event) => {
      if (this.destroyed || chart !== this.chart || event.source === 'linked') return
      if (event.pointerType === 'touch' || this.chosen) return
      if (event.time === null) this.opts.onTouch(null)
      else
        this.opts.onTouch({ time: event.time, price: event.paneIndex === 0 ? event.price : null })
    })
    return chart
  }

  private choose(
    bar: { time: number; price: number | null; row: number | null; index: number } | null
  ): void {
    this.chosen = bar
    for (const band of this.bands) band.time = bar?.time ?? null
    this.chart.invalidate((mask) => mask.invalidateGlobal(InvalidationLevel.Light))
    this.opts.onTouch(bar && { time: bar.time, price: bar.price })
  }

  private toNewest(count: number): void {
    const wide = this.chart.plotRect(0)?.width ?? 0
    const slots = wide > 0 ? wide / FOOTPRINT_SLOT_PX : 3.5
    this.chart.setVisibleLogicalRange(
      this.view === 'footprint'
        ? { from: count - slots - 0.4, to: count - 0.4 }
        : { from: Math.max(-1, count - DELTA_BARS), to: Math.max(count, FEWEST_SLOTS) }
    )
  }

  /**
   * The view moved over the bars, by a finger or by this page (the engine tells of both): it needs the
   * cells it came to, and the page hears where it comes to rest.
   */
  private moved(): void {
    const { from, to } = this.inSight()
    if (from < this.reach.from || to > this.reach.to) this.drawCells()
    clearTimeout(this.resting)
    this.resting = setTimeout(() => this.tellView(), REST_MS)
  }

  /** The bars in sight, wholly or in part: from the first to the one after the last. */
  private inSight(): { from: number; to: number } {
    const { from, to } = this.chart.getVisibleLogicalRange()
    const all = this.data?.bars.length ?? 0
    return { from: Math.max(0, Math.floor(from)), to: Math.min(all, Math.ceil(to) + 1) }
  }

  /**
   * The cells of the bars in sight and of those near them. The engine works out every bar it is given,
   * at each push: a whole day of them would cost a phone more than the push itself.
   */
  private drawCells(): void {
    const { data } = this
    if (!data || !this.footprint || !this.marks) return
    const { from, to } = this.inSight()
    const beside = Math.max(REACH_BARS, to - from)
    this.reach = { from: Math.max(0, from - beside), to: Math.min(data.bars.length, to + beside) }
    const near = data.bars.slice(this.reach.from, this.reach.to)
    const columns = data.height === null ? [] : footprintBars(near, data.height, data.tick)
    const floor = imbalanceFloor(data.bars)
    if (floor !== this.marks.floor) this.footprint.setOptions({ imbalanceThreshold: floor })
    this.footprint.setBars(columns)
    this.marks.set(columns, floor)
  }

  private tellView(): void {
    if (this.destroyed || !this.data) return
    const range = this.chart.getVisibleLogicalRange()
    const last = this.data.bars.length - 1
    const from = Math.max(0, Math.round(range.from))
    const to = Math.min(last, Math.round(range.to))
    const told = `${this.data.key}|${from}|${to}|${last}`
    if (told === this.told) return
    this.told = told
    this.opts.onView({ from, to, away: last > range.to + 0.5 })
  }

  private draw(): void {
    const { data, chart } = this
    if (!data) return
    const { bars, tick, height } = data
    const theme = chart.theme()
    if (tick > 0) chart.setPriceScaleOptions({ minMove: tick }, 'primary')
    const column = (bar: FlowBar) => ({
      time: bar.time,
      open: 0,
      high: Math.max(0, bar.delta),
      low: Math.min(0, bar.delta),
      close: bar.delta,
      color: bar.delta < 0 ? theme.sell : theme.buy,
    })
    // Under a footprint the candles only give the scale its range: to the edges of the drawn rows.
    const rows = this.view === 'footprint' ? height : null
    const candle = ({ time, open, high, low, close, cells }: FlowBar) => {
      if (rows === null || cells.length === 0) return { time, open, high, low, close }
      const top = (cells[cells.length - 1][0] + 1) * rows
      return {
        time,
        open,
        high: Math.max(high, top),
        low: Math.min(low, cells[0][0] * rows),
        close,
      }
    }
    const line = cumulative(bars)
    const times = bars.map((bar) => bar.time)
    const before = this.drawn
    const last = bars.length - 1
    // Only the last bar moved, or one opened after it: the rest stands as it is drawn.
    const same = (upTo: number) =>
      before !== null &&
      before.key === data.key &&
      before.height === height &&
      before.times.length === upTo &&
      before.times[upTo - 1] === times[upTo - 1]
    if (last >= 1 && (same(last + 1) || same(last))) {
      for (const i of same(last + 1) ? [last] : [last - 1, last]) {
        this.price.update(candle(bars[i]))
        this.delta?.update(column(bars[i]))
        this.cvd?.update({ time: times[i], value: line[i] })
      }
    } else {
      const fresh = before === null || before.key !== data.key
      if (fresh && this.chosen) this.choose(null)
      const range = fresh ? null : chart.getVisibleLogicalRange()
      // Several bars at once (after the phone slept): a view at the newest bar stays at the newest.
      const more = before === null ? 0 : bars.length - before.times.length
      const moved = range !== null && before && range.to >= before.times.length - 1.5 ? more : 0
      this.price.setData(bars.map(candle))
      this.delta?.setData(bars.map(column))
      this.cvd?.setData(bars.map((bar, i) => ({ time: bar.time, value: line[i] })))
      if (bars.length > 0) {
        if (range) chart.setVisibleLogicalRange({ from: range.from + moved, to: range.to + moved })
        else this.toNewest(bars.length)
      }
    }
    this.cvdNow?.setPrice(line[last] ?? 0)
    this.drawn = { key: data.key, height, times }
    this.tellView()
    this.gaps.set(gapBars(data.gaps, times, data.span))
    this.drawCells()
  }
}

/** The bars before which a gap is marked: the one that holds its end, else the first after it. */
export function gapBars(gaps: readonly Gap[], times: readonly number[], span: number): number[] {
  const out = new Set<number>()
  for (const gap of gaps) {
    const end = gap.to_ms / 1000
    const at = times.find((time) => time + span > end)
    if (at !== undefined) out.add(at)
  }
  return [...out]
}
