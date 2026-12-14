import { Minus, Plus } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'

/**
 * SUDARSHAN M5.11 N17.4 (design F11): the quantity a minus or a plus leaves. One lot a step on a
 * derivative (in Lots and in Shares alike: a contract trades in whole lots), one share in cash
 * (its lot is 1), never below one. A quantity off the lot (typed in Shares) steps from the
 * nearest whole lot. `quantity` and the answer's `quantity` are units, as the order carries them;
 * `lots` is what the Lots box shows.
 */
export function steppedQuantity(
  quantity: number,
  lotSize: number,
  step: 1 | -1
): { quantity: number; lots: number } {
  const size = lotSize > 0 ? lotSize : 1
  const lots = Math.max(1, Math.round((Number.isFinite(quantity) ? quantity : 0) / size) + step)
  return { quantity: lots * size, lots }
}

/** A thumb's target: 48 dp, as the price and trigger steps beside it. */
const STEP = 'size-12 shrink-0 px-0 text-lg'

/**
 * SUDARSHAN M5.11 N17.4: minus and plus either side of the quantity box. They change only what
 * the box holds, as typing does; nothing is sent from here. Drawn with the Minus and Plus glyphs
 * the Modify sheet's steps use (v0.24.0 phone review L7: the minus was a text hyphen).
 */
export function QuantitySteps({
  unit,
  onStep,
  children,
}: {
  /** What one step is, in words: "lot" on a derivative, "share" in cash. */
  unit: 'lot' | 'share' | 'unit'
  onStep: (step: 1 | -1) => void
  children: ReactNode
}) {
  return (
    <div className="flex min-w-[10.5rem] flex-1 gap-2">
      <Button
        type="button"
        variant="outline"
        className={STEP}
        aria-label={`Lower the quantity by one ${unit}`}
        onClick={() => onStep(-1)}
      >
        <Minus aria-hidden="true" className="size-5" />
      </Button>
      {children}
      <Button
        type="button"
        variant="outline"
        className={STEP}
        aria-label={`Raise the quantity by one ${unit}`}
        onClick={() => onStep(1)}
      >
        <Plus aria-hidden="true" className="size-5" />
      </Button>
    </div>
  )
}
