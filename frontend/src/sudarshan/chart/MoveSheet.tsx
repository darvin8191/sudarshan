/**
 * The question a slid order line asks (M4.7, N7): "Move BUY 65 LIMIT from
 * ₹102.50 to ₹104.05?", with **Modify order** and **Put back**.
 *
 * Nothing has been sent when this opens. Modify order sends the Orders page's
 * own modify, once however it is tapped; in Analyze mode it says the order is
 * the sandbox's. Like every sheet it takes no tap for its first half second
 * (`openGuard.ts`), so the finger that let the line go presses nothing here.
 * A refusal stays in its toast and leaves the question up, as the modify form
 * does.
 */
import { cn } from '@/lib/utils'
import { describe } from '@/sudarshan/books/cards/format'
import {
  ACTION,
  ActionWords,
  OUTLINED,
  SANDBOX_SENTENCE,
  WarningLine,
} from '@/sudarshan/books/cards/parts'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import type { MoveAsk } from './useLineDrag'

export function MoveSheet({
  asking,
  open,
  busy,
  sandbox,
  onConfirm,
  onPutBack,
}: {
  asking: MoveAsk | null
  open: boolean
  busy: boolean
  sandbox: boolean
  onConfirm: () => void
  onPutBack: () => void
}) {
  const named = asking ? describe(asking.order.symbol, asking.order.exchange) : null
  return (
    <BottomSheet
      open={open && asking !== null}
      onOpenChange={(next) => {
        if (!next) onPutBack()
      }}
      title={named?.title ?? ''}
      description="Move this order"
    >
      {asking && (
        <div className="flex flex-col gap-3" data-testid="move-sheet">
          <p className="text-base leading-snug font-semibold text-[color:var(--text-primary)]">
            {asking.move.question}
          </p>
          {asking.move.warnings.map((text) => (
            <WarningLine key={text} text={text} />
          ))}
          <p className="text-sm font-medium text-[color:var(--text-secondary)]">
            {sandbox
              ? `Quantity, type and product stay as they are. ${SANDBOX_SENTENCE}`
              : 'Quantity, type and product stay as they are. Nothing is sent until you tap Modify order.'}
          </p>
          <div className="grid grid-cols-2 gap-2">
            <button type="button" onClick={onPutBack} className={OUTLINED}>
              Put back
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={onConfirm}
              className={cn(ACTION, 'bg-primary text-primary-foreground hover:bg-primary/90')}
            >
              {busy ? 'Modifying' : <ActionWords sandbox={sandbox}>Modify order</ActionWords>}
            </button>
          </div>
        </div>
      )}
    </BottomSheet>
  )
}
