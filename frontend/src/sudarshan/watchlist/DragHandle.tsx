import { GripVertical } from 'lucide-react'
import type { HandleProps } from './useDragArrange'

/** A lifted row (`data-lifted="true"`): drawn over the rows it passes, on its card's white. */
export const LIFTED =
  'data-[lifted=true]:relative data-[lifted=true]:z-10 data-[lifted=true]:bg-card data-[lifted=true]:shadow-[0_6px_16px_rgba(16,24,40,0.18)]'

/**
 * M8.3 N4.2: a row's drag handle in edit mode, 48 dp. It alone takes the finger (`touch-none`),
 * so the rest of the row still scrolls the list; held for a quarter of a second it lifts the row.
 * It is not a Tab stop: the keyboard and a screen reader's swipes have Move up and Move down,
 * which stay beside it. A screen reader still finds it by its name ("Drag RELIANCE").
 */
export function DragHandle({ label, ...handlers }: HandleProps & { label: string }) {
  return (
    <button
      type="button"
      tabIndex={-1}
      aria-label={label}
      data-drag-handle="true"
      className="flex size-12 shrink-0 cursor-grab touch-none items-center justify-center rounded-xl text-[color:var(--text-tertiary)] outline-none select-none [-webkit-touch-callout:none] active:cursor-grabbing"
      {...handlers}
    >
      <GripVertical aria-hidden="true" className="size-5" />
    </button>
  )
}
