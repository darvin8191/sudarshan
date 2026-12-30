// SUDARSHAN M4.19 (D17): the footprint's measures, apart from the chart engine so the page can work out
// how wide the rows must be before the chart is there.

/** A footprint bar's width: three and a half on a phone, room for "12.3K" and a mark on each side. */
export const FOOTPRINT_SLOT_PX = 94
/** The smallest row whose figures can be read. */
export const ROW_PX = 14
/** The price axis, the time axis, and the share of the plot the price scale fills. */
export const AXIS_PX = 58
const TIME_PX = 26
const PLOT_SHARE = 0.8
/** One side is this many times the other, one row apart, before a cell is called an imbalance. */
export const IMBALANCE_RATIO = 3

/** How many rows of figures a chart this large has room for, and how many bars stand side by side. */
export function roomOf(width: number, height: number): { rows: number; bars: number } {
  return {
    rows: Math.max(6, Math.floor(((height - TIME_PX) * PLOT_SHARE) / ROW_PX)),
    bars: Math.max(2, Math.ceil((width - AXIS_PX) / FOOTPRINT_SLOT_PX)),
  }
}
