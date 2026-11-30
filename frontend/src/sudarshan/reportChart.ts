// SUDARSHAN M14.3, M7.38 (v0.19.0 phone review M1): how a read-only report chart is drawn on
// openalgo-charts, the journal's equity curve and a portfolio tab's value, so they keep what
// v0.18.0's charts did on lightweight-charts. A thumb that lands on one while the page scrolls
// moves nothing (pan and zoom off, touch included); a few days spread across the card and one day
// sits in its middle; the plot lies on the card's own white; the corner carries SUDARSHAN's mark
// (M1.5), never the engine's link. Loaded with the engine, never before a chart shows.
import type { ChartOptions, ChartTheme } from 'openalgo-charts'
import { resolveCssColor } from '@/lib/trading/chartTheme'
import { CHART_BRANDING } from './brand'

/** The options a report chart is created with, on the app's chart theme. */
export function reportChartOptions(theme: ChartTheme): Partial<ChartOptions> {
  return {
    // The D tokens: the card the chart sits in (--surface-card) and the rules inside a card.
    theme: {
      ...theme,
      background: resolveCssColor('var(--surface-card)'),
      grid: resolveCssColor('var(--divider)'),
    },
    branding: CHART_BRANDING,
    // The keyboard belongs to the page, and the hover zoom rail is chrome a report does not need.
    shortcuts: false,
    timeNavigator: false,
    navigation: { panEnabled: false, zoomEnabled: false },
    // No empty days kept after the last one, and no width limit that would crowd a few days to
    // one side or keep a long history from fitting: spreadDays sets the spacing.
    timeScale: { rightOffset: 0, minBarSpacing: 0.01, maxBarSpacing: 100_000 },
  }
}

/** Shows `count` days across the whole plot: half a day's room at each end, one day centred. */
export function spreadDays(
  chart: { setVisibleLogicalRange: (range: { from: number; to: number }) => void },
  count: number
): void {
  chart.setVisibleLogicalRange({ from: -0.5, to: Math.max(1, count) - 0.5 })
}
