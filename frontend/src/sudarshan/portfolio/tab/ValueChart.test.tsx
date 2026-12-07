/** The value chart (M7.29): the engine is loaded when the widget shows; no history is a sentence. */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

const lib = vi.hoisted(() => {
  const series = (style: Record<string, unknown>) => ({
    style,
    setData: vi.fn(),
    update: vi.fn(),
    applyOptions: vi.fn(),
  })
  const made: ReturnType<typeof series>[] = []
  const chart = {
    addSeries: vi.fn((_type: string, options: { style: Record<string, unknown> }) => {
      const s = series(options.style)
      made.push(s)
      return s
    }),
    setVisibleLogicalRange: vi.fn(),
    destroy: vi.fn(),
  }
  return { made, chart, createChart: vi.fn((_el: unknown, _options: unknown) => chart) }
})
vi.mock('openalgo-charts', () => ({
  createChart: lib.createChart,
  lightTheme: {},
  darkTheme: {},
}))

import { CHART_BRANDING } from '@/sudarshan/brand'
import { report } from './fixtures'
import { dayTime, ValueChart } from './ValueChart'

describe('ValueChart', () => {
  it('draws the value and the money put in, then moves today on a live value', async () => {
    lib.made.length = 0
    const { rerender, unmount } = render(
      <ValueChart report={report()} today={20261104} liveValuePaise={12_000_000} />
    )
    await waitFor(() => expect(lib.made.length).toBe(2))
    const [putIn, value] = lib.made
    // Two days of history and today from the live value.
    expect(value.setData.mock.calls[0][0]).toHaveLength(3)
    expect(screen.getByText(/Net money put in/)).toBeTruthy()
    rerender(<ValueChart report={report()} today={20261104} liveValuePaise={12_050_000} />)
    await waitFor(() => expect(value.update).toHaveBeenCalled())
    expect(value.update.mock.calls.at(-1)?.[0]).toEqual({ time: dayTime(20261104), value: 120500 })
    expect(putIn.update).toHaveBeenCalled()
    unmount()
    expect(lib.chart.destroy).toHaveBeenCalled()
  })

  it('is drawn as a report: no pan or zoom, SUDARSHAN in its corner, the days spread', async () => {
    lib.made.length = 0
    lib.createChart.mockClear()
    render(<ValueChart report={report()} today={20261104} liveValuePaise={12_000_000} />)
    await waitFor(() => expect(lib.made.length).toBe(2))
    const options = lib.createChart.mock.calls[0][1] as Record<string, unknown>
    expect(options.navigation).toEqual({ panEnabled: false, zoomEnabled: false })
    expect(options.branding).toBe(CHART_BRANDING)
    expect(options.timeScale).toMatchObject({ rightOffset: 0 })
    expect(lib.made.map((s) => s.style.markers)).toEqual([false, false])
    expect(lib.chart.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: -0.5, to: 2.5 })
  })

  it("marks a tab's single day as a point, and draws lines once a second day comes", async () => {
    lib.made.length = 0
    const one = report({ series: report().series.slice(0, 1) })
    const { rerender } = render(<ValueChart report={one} today={20261102} liveValuePaise={null} />)
    await waitFor(() => expect(lib.made.length).toBe(2))
    expect(lib.made.map((s) => s.style.markers)).toEqual([true, true])
    expect(lib.chart.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: -0.5, to: 0.5 })
    rerender(<ValueChart report={one} today={20261103} liveValuePaise={11_950_000} />)
    await waitFor(() =>
      expect(lib.chart.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: -0.5, to: 1.5 })
    )
    for (const s of lib.made) expect(s.applyOptions).toHaveBeenLastCalledWith({ markers: false })
  })

  it('gives the series start sentence instead of a chart when there is no history', () => {
    render(
      <ValueChart
        report={report({
          series: [],
          series_words: 'Daily history starts once every holding here has a closing price.',
        })}
        today={20261104}
        liveValuePaise={null}
      />
    )
    expect(
      screen.getByText('Daily history starts once every holding here has a closing price.')
    ).toBeTruthy()
    expect(screen.queryByRole('img')).toBeNull()
  })
})

describe('ValueChart and the finger', () => {
  // v0.21.0 polish: the engine makes the host take the finger (`touch-action: none`), and a swipe
  // let go while moving left Chromium a fling that swallowed the next tap on the page.
  it('takes the touch moves of a finger on the chart while it shows, and lets go with the widget', async () => {
    lib.createChart.mockClear()
    const { unmount } = render(
      <ValueChart report={report()} today={20261104} liveValuePaise={12_000_000} />
    )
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
