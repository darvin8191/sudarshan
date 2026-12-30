import { ChevronDown } from 'lucide-react'
import { type RefObject, useEffect, useState } from 'react'

/**
 * E47: a box of the order that stands below the part of the ticket that shows. The owner placed a
 * target at the price the ticket opened with, because his phone's browser, with its bars, showed
 * the ticket down to the price type and nothing said that a price box followed. The first such
 * box is now named at the foot of what shows, and a tap brings it up. Said while its middle is
 * out of sight, so a box that is merely cut by the edge speaks for itself.
 */
export interface TicketBox {
  /** The id of its input. */
  id: string
  name: string
}

export function MoreBelow({
  body,
  boxes,
}: {
  /** The part of the ticket that scrolls. */
  body: RefObject<HTMLElement | null>
  boxes: readonly TicketBox[]
}) {
  const [hidden, setHidden] = useState<TicketBox | null>(null)
  const key = boxes.map((box) => box.id).join(' ')
  // biome-ignore lint/correctness/useExhaustiveDependencies: `key` stands for the boxes shown
  useEffect(() => {
    const root = body.current
    if (!root || typeof IntersectionObserver === 'undefined') return
    const below = new Set<string>()
    const watch = new IntersectionObserver(
      (entries) => {
        for (const { target, boundingClientRect: box, rootBounds } of entries) {
          if (rootBounds && (box.top + box.bottom) / 2 > rootBounds.bottom) below.add(target.id)
          else below.delete(target.id)
        }
        setHidden(boxes.find((box) => below.has(box.id)) ?? null)
      },
      { root, threshold: [0, 0.5, 1] }
    )
    for (const { id } of boxes) {
      const input = document.getElementById(id)
      if (input) watch.observe(input)
    }
    return () => {
      watch.disconnect()
      setHidden(null)
    }
  }, [body, key])

  if (!hidden) return null
  return (
    <div className="pointer-events-none sticky bottom-0 z-10 flex justify-center">
      <button
        type="button"
        data-testid="ticket-more-below"
        onClick={() => document.getElementById(hidden.id)?.scrollIntoView({ block: 'center' })}
        className="pointer-events-auto flex min-h-12 items-end pb-1 outline-none focus-visible:[&>span]:ring-2 focus-visible:[&>span]:ring-ring"
      >
        <span className="flex h-9 items-center gap-1.5 rounded-full border border-[color:var(--brand)] bg-[color:var(--surface-1)] px-3 text-sm font-semibold text-[color:var(--brand-hover)] shadow-md">
          {hidden.name} is below
          <ChevronDown aria-hidden="true" className="size-4" />
        </span>
      </button>
    </div>
  )
}
