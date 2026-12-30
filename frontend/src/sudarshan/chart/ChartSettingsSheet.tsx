/**
 * The phone chart's settings (M4.15, N15.1): one sheet behind the settings button at the end of
 * the tools row, so the chart takes the height the rows under it used to take (about 100 px at
 * 360 x 800). What the rows did, each as it was: keep the screen on (with why when the phone
 * refuses), move orders by dragging (off until turned on, kept on this phone), the at-the-money
 * options under an index chart (on until turned off, kept on this phone), the instrument's order
 * flow (M4.19) and the same instrument in the full terminal. A row that does not apply here is left
 * out, as it was under the chart.
 */
import { ChevronRight, GripVertical, SunMedium } from 'lucide-react'
import { Link } from 'react-router'
import { Switch } from '@/components/ui/switch'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import type { WakeLockState } from './useWakeLock'

const ROW = 'flex min-h-12 items-center justify-between gap-3 py-1 text-sm font-medium'
const NOTE = 'block text-xs font-medium text-[color:var(--text-tertiary)]'

/** A setting this chart offers: whether it is on, and how to turn it. */
export interface Setting {
  on: boolean
  onChange(on: boolean): void
}

export function ChartSettingsSheet({
  open,
  onOpenChange,
  wake,
  drag,
  strip,
  flow = null,
  terminal,
}: {
  open: boolean
  onOpenChange(open: boolean): void
  wake: WakeLockState
  /** Moving a working order by sliding its label; null where nothing is ordered (an index). */
  drag: Setting | null
  /** The index's at-the-money call and put under its chart; null where the chart has none. */
  strip: Setting | null
  /** Who bought and who sold in this instrument (M4.19); null where order flow does not follow it. */
  flow?: string | null
  /** The same instrument in the full terminal. */
  terminal: string
}) {
  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title="Chart settings"
      description="For this phone"
    >
      <div
        data-chart-settings="true"
        className="flex flex-col divide-y divide-[color:var(--divider)]"
      >
        {wake.supported && (
          <div className="py-1">
            <label className={ROW}>
              <span className="flex min-w-0 items-center gap-2">
                <SunMedium aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
                Keep screen on
              </span>
              <Switch
                checked={wake.on}
                onCheckedChange={wake.setOn}
                aria-describedby={wake.refused ? 'chart-wake-refused' : undefined}
              />
            </label>
            {wake.refused && (
              <output
                id="chart-wake-refused"
                className="block pb-2 text-xs font-medium text-[color:var(--warning-text)]"
              >
                The phone would not keep the screen on. If battery saver is on, turn it off, then
                switch this on again.
              </output>
            )}
          </div>
        )}
        {drag && (
          <label className={ROW}>
            <span className="flex min-w-0 items-center gap-2">
              <GripVertical aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
              <span className="min-w-0">
                Move orders by dragging
                <span className={NOTE}>
                  {drag.on
                    ? "On: press an order's label on the chart, then slide it. It asks before it changes anything."
                    : 'Off'}
                </span>
              </span>
            </span>
            <Switch checked={drag.on} onCheckedChange={drag.onChange} />
          </label>
        )}
        {strip && (
          <label className={ROW}>
            <span className="min-w-0">
              Options under an index chart
              <span className={NOTE}>
                {strip.on ? 'On: the at-the-money call and put, nearest expiry' : 'Off'}
              </span>
            </span>
            <Switch checked={strip.on} onCheckedChange={strip.onChange} />
          </label>
        )}
        {flow && (
          <Link
            to={flow}
            className="flex min-h-12 items-center justify-between gap-3 text-sm font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Order flow
            <ChevronRight aria-hidden="true" className="size-4 shrink-0" />
          </Link>
        )}
        <Link
          to={terminal}
          className="flex min-h-12 items-center justify-between gap-3 text-sm font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Open in full terminal
          <ChevronRight aria-hidden="true" className="size-4 shrink-0" />
        </Link>
      </div>
    </BottomSheet>
  )
}
