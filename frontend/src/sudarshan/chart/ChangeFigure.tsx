import { formatPoints, formatRupees } from '@/sudarshan/dashboard/format'

/**
 * The change on the previous close, as the chart's header and its strip on its side write it: in
 * rupees for what trades, in points for an index, which moves in points (v0.25.0). The word is said
 * to a screen reader only; the eye reads "+88.00", as a broker's app writes it.
 */
export function ChangeFigure({
  change,
  decimals,
  points,
}: {
  change: number
  decimals: number
  points: boolean
}) {
  if (!points) return <>{formatRupees(change, { decimals, signed: true })}</>
  return (
    <>
      {formatPoints(change, decimals)}
      <span className="sr-only"> points</span>
    </>
  )
}
