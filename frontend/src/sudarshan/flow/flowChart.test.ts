/**
 * The Order flow page's host on the real chart engine and its real footprint tier, with only the
 * canvas replaced by one that writes down what is drawn: the figures of every cell in sight, the frame
 * around the busiest row, a triangle at each imbalance, the bar a tap chose, and a push that moves the
 * last bar without drawing the day again.
 */
import type { Chart, SeriesApi } from 'openalgo-charts'
import type { Footprint } from 'openalgo-charts/profile'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The token asked for, as written: jsdom has no stylesheet to resolve it through.
vi.mock('@/lib/trading/chartTheme', async (importOriginal) => {
  const real = await importOriginal<typeof import('@/lib/trading/chartTheme')>()
  return { ...real, resolveCssColor: (colour: string) => colour }
})

import { barsOf, PUSHES } from '@/test/flowAnswers'
import { sumBars } from './bars'
import {
  type BarsInSight,
  FlowChart,
  type FlowChartData,
  type FlowChartOptions,
  type FlowView,
  type Touched,
} from './flowChart'
import { roomOf } from './room'
import type { Minute } from './types'

const INK = 'var(--text-primary)'
interface Drawn {
  texts: string[]
  /** What was framed, by its colour, in the order it was drawn. */
  frames: string[]
  triangles: number
}
const paper: Drawn = { texts: [], frames: [], triangles: 0 }
const wipe = () => Object.assign(paper, { texts: [], frames: [], triangles: 0 })

function canvas(): CanvasRenderingContext2D {
  let lines = 0
  const own: Record<string, unknown> = {
    measureText: (text: string) => ({ width: text.length * 6.6 }),
    createLinearGradient: () => ({ addColorStop() {} }),
    getImageData: () => ({ data: new Uint8ClampedArray([0, 0, 0, 255]) }),
    fillText: (text: string) => paper.texts.push(text),
    strokeRect: () => paper.frames.push(String(own.strokeStyle)),
    beginPath: () => {
      lines = 0
    },
    lineTo: () => {
      lines += 1
    },
    closePath: () => {
      if (lines === 2) paper.triangles += 1
    },
  }
  return new Proxy(own, {
    get: (target, key) => (key in target ? target[key as string] : () => {}),
    set: (target, key, value) => {
      target[key as string] = value
      return true
    },
  }) as unknown as CanvasRenderingContext2D
}

const day = barsOf('bars')
const dataOf = (minutes: readonly Minute[], width = 1, key = 'a'): FlowChartData => ({
  key,
  bars: sumBars(minutes, 1, width),
  height: (day.row as number) * width,
  tick: day.instrument.tick as number,
  gaps: day.gaps,
  span: 60,
})

let host: FlowChart
let heard: { touched: Array<Touched | null>; views: BarsInSight[]; failed: number }
function mount(view: FlowView, size = { width: 384, height: 372 }): FlowChart {
  const container = document.createElement('div')
  Object.defineProperty(container, 'clientWidth', { configurable: true, value: size.width })
  Object.defineProperty(container, 'clientHeight', { configurable: true, value: size.height })
  document.body.appendChild(container)
  heard = { touched: [], views: [], failed: 0 }
  host = new FlowChart({
    container,
    appMode: 'live',
    view,
    onTouch: (touched) => heard.touched.push(touched),
    onView: (seen) => heard.views.push(seen),
    onFailed: () => {
      heard.failed += 1
    },
  })
  return host
}
/** One painted frame, from a clean sheet. */
const paint = () => {
  wipe()
  vi.advanceTimersByTime(40)
}
/** The host's own parts, for what it hands the engine. */
const privately = () =>
  host as unknown as {
    chart: Chart
    opts: FlowChartOptions
    price: SeriesApi
    delta: SeriesApi
    cvd: SeriesApi
    footprint: Footprint
  }
const engine = () => privately().chart

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(canvas())
})
afterEach(() => {
  host.destroy()
  document.body.innerHTML = ''
  vi.clearAllTimers()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('the footprint', () => {
  const footprint = async (data: FlowChartData) => {
    mount('footprint')
    await host.loadTier()
    host.show(data)
    paint()
  }

  it('writes the figures of every cell in sight, the zeros between them, and each delta', async () => {
    await footprint(dataOf(day.bars, 2))
    const seen = heard.views[heard.views.length - 1]
    expect(seen.away).toBe(false)
    const whole = dataOf(day.bars, 2).bars.slice(seen.from + 1)
    expect(whole.length).toBeGreaterThanOrEqual(3)
    // Three figures, as the engine writes them: 3,835 is 3.84K.
    const short = (value: number) =>
      value < 1000 ? String(value) : `${Number(value.toPrecision(3)) / 1000}K`
    for (const bar of whole) {
      for (const [, sold, bought] of bar.cells) {
        expect(paper.texts).toContain(short(sold))
        expect(paper.texts).toContain(short(bought))
      }
      expect(paper.texts).toContain(`${bar.delta < 0 ? '-' : '+'}${short(Math.abs(bar.delta))}`)
    }
  })

  it('frames the busiest row of each bar in ink, and points at every imbalance', async () => {
    const cell = (row: number, sold: number, bought: number) => [row, sold, bought] as const
    const start = day.bars[0][0]
    const minutes: Minute[] = [0, 1, 2].map((at) => [
      start + at * 60,
      50_010,
      50_019,
      50_000,
      50_015,
      0,
      // 1,900 bought over 100 sold one row lower, and 1,000 sold under 300 bought one row higher
      [cell(10_000, 100, 200), cell(10_001, 1_000, 1_900), cell(10_002, 300, 300)],
    ])
    await footprint({ ...dataOf(minutes), gaps: [] })
    expect(paper.frames.filter((colour) => colour === INK)).toHaveLength(3)
    expect(paper.triangles).toBe(6)
  })

  it('has the engine work out the bars in sight and near them, and more as a pan comes to them', async () => {
    const start = day.bars[0][0]
    // A whole day; each bar's figures are its own: 1,001 sold in the second, 1,002 in the third.
    const minutes: Minute[] = Array.from({ length: 375 }, (_, at) => [
      start + at * 60,
      50_010,
      50_019,
      50_000,
      50_015,
      0,
      [[10_000, at % 1000, 500] as const, [10_001, 700, 700] as const],
    ])
    await footprint({ ...dataOf(minutes), gaps: [] })
    const handed = () =>
      privately()
        .footprint.stats()
        .map((bar) => (bar.time - start) / 60)
    expect(handed()[handed().length - 1]).toBe(374)
    expect(handed().length).toBeLessThan(40)
    expect(paper.texts).toContain('373')

    const worked = vi.spyOn(privately().footprint, 'setBars')
    engine().setVisibleLogicalRange({ from: 360, to: 363.4 })
    engine().emit('pan', { deltaBars: 10 } as never)
    expect(worked).not.toHaveBeenCalled() // its cells are ready
    engine().setVisibleLogicalRange({ from: 120, to: 123.4 })
    engine().emit('pan', { deltaBars: 240 } as never)
    expect(worked).toHaveBeenCalledTimes(1) // before the pan comes to rest
    paint()
    expect(paper.texts).toContain('122')
    expect(handed()[0]).toBeGreaterThan(80)
    expect(handed()[handed().length - 1]).toBeLessThan(160)

    // Another mode draws the chart anew at the same place; "Newest" leaves it, and says so at once.
    host.setAppMode('analyzer')
    paint()
    expect(paper.texts).toContain('122')
    vi.advanceTimersByTime(200)
    expect(heard.views[heard.views.length - 1].away).toBe(true)
    host.toEnd()
    expect(heard.views[heard.views.length - 1].away).toBe(false)
    paint()
    expect(paper.texts).toContain('373')
  })

  it('says so when its drawing cannot be read, and draws it once it can', async () => {
    mount('delta')
    const read = vi.spyOn(host, 'loadTier').mockImplementation(async () => {
      privately().opts.onFailed()
    })
    host.setView('footprint')
    host.show(dataOf(day.bars, 2))
    expect(heard.failed).toBe(1)
    read.mockRestore()
    await host.loadTier()
    paint()
    expect(paper.frames).toContain(INK)
  })
})

describe('the delta view', () => {
  it('has a pane for the candles, one for the deltas and one for their sum', () => {
    mount('delta')
    const data = dataOf(day.bars)
    host.show(data)
    paint()
    expect(engine().panes()).toHaveLength(3)
    const columns = privately().delta.getData()
    expect(columns.map((each) => each.close)).toEqual(data.bars.map((bar) => bar.delta))
    const { buy, sell } = engine().theme()
    expect(columns.every((each) => each.color === (each.close < 0 ? sell : buy))).toBe(true)
    const line = privately().cvd.getData()
    expect(line[line.length - 1].close).toBe(data.bars.reduce((sum, bar) => sum + bar.delta, 0))
    expect(paper.texts).toContain('Not seen')
  })

  it('a push moves the last bar, and a new one is added, with nothing drawn again', () => {
    mount('delta')
    host.show(dataOf(day.bars))
    const price = privately().price
    const again = vi.spyOn(price, 'setData')
    const update = vi.spyOn(price, 'update')
    const [moved, , ...rest] = PUSHES
    host.show(dataOf([...day.bars.slice(0, -1), ...moved.bars]))
    expect(update).toHaveBeenCalledTimes(1)
    const last = rest[rest.length - 1]
    host.show(dataOf([...day.bars, ...last.bars]))
    expect(update).toHaveBeenCalledTimes(3) // the one that closed, and the new one
    expect(again).not.toHaveBeenCalled()
    expect(price.getData()).toHaveLength(day.bars.length + 1)
  })
})

describe('the view', () => {
  it('at the newest bar stays there when several come at once, and one panned away stays put', () => {
    mount('delta')
    const some = day.bars.slice(0, 30)
    host.show(dataOf(some))
    engine().setVisibleLogicalRange({ from: 10, to: 30 })
    host.show(dataOf(day.bars))
    const moved = engine().getVisibleLogicalRange()
    expect(moved.to).toBeCloseTo(30 + day.bars.length - 30)
    expect(heard.views[heard.views.length - 1].away).toBe(false)
    host.show(dataOf(some, 1, 'b'))
    engine().setVisibleLogicalRange({ from: 0, to: 12 })
    host.show(dataOf(day.bars, 1, 'b'))
    expect(engine().getVisibleLogicalRange().to).toBeCloseTo(12)
    expect(heard.views[heard.views.length - 1]).toMatchObject({ to: 12, away: true })
    host.toEnd()
    expect(engine().getVisibleLogicalRange().to).toBeGreaterThan(day.bars.length - 1)
  })

  it('has room for three or four footprint bars and readable rows on a phone', () => {
    const { rows, bars } = roomOf(384, 372)
    expect([bars, rows]).toEqual([4, 19])
    expect(roomOf(320, 240).bars).toBe(3)
    expect(roomOf(0, 0)).toEqual({ rows: 6, bars: 2 })
  })
})

describe('a tap', () => {
  const tap = (index: number, price: number | null, paneIndex = 0) => {
    const x = engine().timeScale.indexToX(index)
    engine().emit('click', { id: null, price, time: 0, paneIndex, point: { x, y: 10 } })
  }

  it('chooses the bar and the row under it; again, or beside the bars, goes back', () => {
    mount('delta')
    const data = dataOf(day.bars)
    host.show(data)
    tap(40, 25_001)
    tap(40, 25_002) // the same row
    tap(41, 25_001)
    tap(500, 25_001)
    tap(41, null, 1) // a pane without prices
    expect(heard.touched).toEqual([
      { time: data.bars[40].time, price: 25_001 },
      null,
      { time: data.bars[41].time, price: 25_001 },
      null,
      { time: data.bars[41].time, price: null },
    ])
    host.show(dataOf(day.bars, 1, 'another day'))
    expect(heard.touched[heard.touched.length - 1]).toBeNull()
  })
})
