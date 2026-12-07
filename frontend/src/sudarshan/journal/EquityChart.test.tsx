/** The equity chart: the engine is loaded when it shows; the curve and its drawdown are in words too. */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

const lib = vi.hoisted(() => {
  const made: Array<{
    type: string
    options: { paneIndex?: number; style: Record<string, unknown> }
    setData: ReturnType<typeof vi.fn>
  }> = []
  const chart = {
    addSeries: vi.fn(
      (type: string, options: { paneIndex?: number; style: Record<string, unknown> }) => {
        const s = { type, options, setData: vi.fn() }
        made.push(s)
        return s
      }
    ),
    setPaneWeight: vi.fn(),
    addPrimitive: vi.fn(),
    setVisibleLogicalRange: vi.fn(),
    destroy: vi.fn(),
  }
  class PaneLegend {
    constructor(readonly options: { id: string; title: string; actions?: unknown[] }) {}
  }
  return { made, chart, PaneLegend, createChart: vi.fn((_el: unknown, _options: unknown) => chart) }
})
vi.mock('openalgo-charts', () => ({
  createChart: lib.createChart,
  PaneLegend: lib.PaneLegend,
  lightTheme: {},
  darkTheme: {},
}))

import { CHART_BRANDING } from '@/sudarshan/brand'
import { dayTime, EquityChart } from './EquityChart'
import { analytics } from './fixtures'

describe('EquityChart', () => {
  it('draws the equity above and the drawdown below it in the loss colour, then goes with the widget', async () => {
    lib.made.length = 0
    const { unmount } = render(<EquityChart equity={analytics().equity} />)
    await waitFor(() => expect(lib.made.length).toBe(2))
    const [curve, under] = lib.made
    expect(curve.type).toBe('area')
    expect(curve.options.paneIndex).toBe(0)
    expect(curve.setData.mock.calls[0][0]).toEqual([
      { time: dayTime(20261110), value: 487.5 },
      { time: dayTime(20261112), value: -512.5 },
      { time: dayTime(20261113), value: 397.5 },
    ])
    // A day's point sits at 00:00 IST on it, as a day's bar does.
    expect(dayTime(20261113)).toBe(Date.UTC(2026, 10, 12, 18, 30) / 1000)
    expect(under.type).toBe('baseline')
    expect(under.options.paneIndex).toBe(1)
    expect(under.options.style.topColor).toBe('#C3282E')
    expect(under.options.style.baseValue).toBe(0)
    expect(under.setData.mock.calls[0][0].map((p: { value: number }) => p.value)).toEqual([
      0, -1000, -90,
    ])
    expect(lib.chart.setPaneWeight).toHaveBeenCalledWith(0, 5)
    expect(lib.chart.setPaneWeight).toHaveBeenCalledWith(1, 3)
    // Each pane named in its own corner, with no buttons (v0.19.0 phone review M1).
    const legends = lib.chart.addPrimitive.mock.calls.map(
      ([legend, pane]: [{ options: { title: string; actions: unknown[] } }, number]) => [
        legend.options.title,
        legend.options.actions,
        pane,
      ]
    )
    expect(legends).toEqual([
      ['Equity', [], 0],
      ['Drawdown', [], 1],
    ])
    // The three days spread across the plot, half a day's room at each end.
    expect(lib.chart.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: -0.5, to: 2.5 })
    unmount()
    expect(lib.chart.destroy).toHaveBeenCalled()
  })

  it('is drawn as a report: no pan or zoom, the card for its ground, SUDARSHAN in its corner', async () => {
    lib.made.length = 0
    lib.createChart.mockClear()
    render(<EquityChart equity={analytics().equity} />)
    await waitFor(() => expect(lib.made.length).toBe(2))
    const options = lib.createChart.mock.calls[0][1] as Record<string, unknown>
    expect(options.navigation).toEqual({ panEnabled: false, zoomEnabled: false })
    expect(options.branding).toBe(CHART_BRANDING)
    expect(options.timeScale).toMatchObject({ rightOffset: 0 })
    expect(options.shortcuts).toBe(false)
    expect(options.timeNavigator).toBe(false)
  })

  it('draws a single day as a marked point in both panes, in the middle of the plot', async () => {
    lib.made.length = 0
    const equity = analytics().equity
    render(<EquityChart equity={{ ...equity, points: equity.points.slice(0, 1) }} />)
    await waitFor(() => expect(lib.made.length).toBe(2))
    const [curve, under] = lib.made
    expect([curve.type, curve.options.style.markers]).toEqual(['line', true])
    expect([under.type, under.options.style.markers]).toEqual(['line', true])
    expect(under.options.style.color).toBe('#C3282E')
    expect(lib.chart.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: -0.5, to: 0.5 })
  })

  it('swaps the loss red for its orange in colour-blind mode', async () => {
    lib.made.length = 0
    document.documentElement.dataset.cvd = '1'
    try {
      render(<EquityChart equity={analytics().equity} />)
      await waitFor(() => expect(lib.made.length).toBe(2))
      expect(lib.made[1].options.style.topColor).toBe('#AC5700')
      // and the legend's swatch says what the chart draws (review L7)
      const swatch = screen.getByTestId('drawdown-label').querySelector('line')
      expect(swatch?.getAttribute('stroke')).toBe('#AC5700')
    } finally {
      delete document.documentElement.dataset.cvd
    }
  })

  it('labels the equity and the drawdown in words, with the deepest point', () => {
    render(<EquityChart equity={analytics().equity} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe(
      'Equity +₹397.50. Deepest drawdown −₹1,000.'
    )
    const label = screen.getByTestId('drawdown-label').textContent ?? ''
    expect(label).toContain('deepest −₹1,000')
    expect(label).toContain('−2.00%')
    expect(label).toContain('Thu 12 Nov 2026')
    expect(label).toContain('still in drawdown')
  })

  it('says a recovery, and no drawdown when there was none', () => {
    const equity = analytics().equity
    const { rerender } = render(
      <EquityChart
        equity={{
          ...equity,
          drawdown: {
            ...equity.drawdown,
            duration_state: 'recovered',
            duration_days: 4,
            recovered_day: 20261118,
          },
        }}
      />
    )
    expect(screen.getByTestId('drawdown-label').textContent).toContain(
      'recovered after 4 trading days'
    )
    rerender(
      <EquityChart
        equity={{
          ...equity,
          drawdown: {
            ...equity.drawdown,
            max_drawdown_paise: 0,
            max_drawdown_pct: null,
            duration_state: 'none',
          },
        }}
      />
    )
    expect(screen.getByTestId('drawdown-label').textContent).toContain('none')
  })

  it('says it starts with the first closed trade when there are no points', () => {
    render(<EquityChart equity={{ ...analytics().equity, points: [] }} />)
    expect(screen.getByText('The curve starts with your first closed trade.')).toBeTruthy()
  })
})

describe('EquityChart and the finger', () => {
  // v0.21.0 polish: the engine makes the host take the finger (`touch-action: none`), and a swipe
  // let go while moving left Chromium a fling that swallowed the next tap on the page.
  it('takes the touch moves of a finger on the chart while it shows, and lets go with the widget', async () => {
    lib.createChart.mockClear()
    const { unmount } = render(<EquityChart equity={analytics().equity} />)
    await waitFor(() => expect(lib.createChart).toHaveBeenCalled())
    const host = lib.createChart.mock.calls[0][0] as HTMLElement
    const moved = () => {
      const event = new Event('touchmove', { bubbles: true, cancelable: true })
      host.dispatchEvent(event)
      return event.defaultPrevented
    }
    expect(moved()).toBe(true)
    unmount()
    expect(moved()).toBe(false)
  })
})
