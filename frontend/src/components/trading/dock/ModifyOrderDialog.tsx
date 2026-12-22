/**
 * A small modify ticket for a working order: quantity, and whichever of
 * price and trigger the order type carries. The rest of the order (symbol,
 * side, product, type) is shown and not editable, because the modify route
 * takes the whole order and those are the parts that make it the same one.
 */

import { useEffect, useRef, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useThemeStore } from '@/stores/themeStore'
import { movedWords, useFollowOrder } from '@/sudarshan/books/followOrder' // SUDARSHAN v0.26.0
// SUDARSHAN M6.9 (v0.25.0): the hold on a second change of an order, in the Modify sheet's words.
import { modifyHeldWords } from '@/sudarshan/books/modifyHold'
import { modifyMark, useSentMarks } from '@/sudarshan/books/sent'
import { priceDecimals } from '@/sudarshan/watchlist/rows'
import type { DockOrder } from './blotter'

export interface ModifyValues {
  quantity: number
  price: number
  trigger_price: number
}

interface Props {
  /** The order being modified; null closes the dialog. */
  order: DockOrder | null
  /** SUDARSHAN v0.26.0: that order as the book has it now, when it still lists it. */
  inBook?: DockOrder | null
  onOpenChange(open: boolean): void
  /** Resolves true once the modification was accepted, which closes the dialog. */
  onSubmit(order: DockOrder, values: ModifyValues): Promise<boolean>
}

export function sendsPrice(pricetype: string): boolean {
  return pricetype === 'LIMIT' || pricetype === 'SL'
}

export function sendsTrigger(pricetype: string): boolean {
  return pricetype === 'SL' || pricetype === 'SL-M'
}

export function ModifyOrderDialog({ order, inBook, onOpenChange, onSubmit }: Props) {
  const [values, setValues] = useState<ModifyValues>({ quantity: 0, price: 0, trigger_price: 0 })
  const [busy, setBusy] = useState(false)
  // SUDARSHAN v0.26.0: which opening of the form this is.
  const opening = useRef(0)

  // Prefilled from the row each time a different order is opened.
  useEffect(() => {
    opening.current += 1
    if (!order) return
    setValues({
      quantity: order.quantity,
      price: order.price,
      trigger_price: order.trigger_price,
    })
    setBusy(false)
  }, [order])

  // SUDARSHAN v0.26.0: a form left open while the order changes (a first change landing, a change
  // made on the phone) follows the book in every box not typed in, and says so below.
  const moved = useFollowOrder(order, inBook, setValues)

  // SUDARSHAN M6.9 (v0.25.0): a change of this order on its way, or sent and not yet shown by
  // the book, from this dialog or any other screen: said, and Modify stays off until it settles.
  const sandbox = useThemeStore((s) => s.appMode) === 'analyzer'
  const marks = useSentMarks()
  const held = order ? modifyHeldWords(modifyMark(marks, sandbox, order.orderid)) : null

  const withPrice = order ? sendsPrice(order.pricetype) : false
  const withTrigger = order ? sendsTrigger(order.pricetype) : false
  const valid =
    values.quantity > 0 &&
    (!withPrice || values.price > 0) &&
    (!withTrigger || values.trigger_price > 0)

  const submit = async () => {
    if (!order || !valid || busy) return
    setBusy(true)
    // SUDARSHAN v0.26.0: a late answer closes the form it was sent from, never one opened since.
    const sentFrom = opening.current
    const stillOpen = () => opening.current === sentFrom
    try {
      // SUDARSHAN v0.26.0: the order as the book has it now, which the hold on it is told from.
      const ok = await onSubmit(inBook ?? order, values)
      if (ok && stillOpen()) onOpenChange(false)
    } finally {
      if (stillOpen()) setBusy(false)
    }
  }

  return (
    <Dialog open={order !== null} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[380px]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            Modify order
            {order && (
              <Badge variant={order.action === 'BUY' ? 'default' : 'destructive'}>
                {order.action}
              </Badge>
            )}
          </DialogTitle>
          <DialogDescription>
            {order?.symbol} on {order?.exchange}, {order?.pricetype} {order?.product}, id{' '}
            <span className="font-mono">{order?.orderid}</span>
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            void submit()
          }}
        >
          <div className="grid grid-cols-[96px_1fr] items-center gap-2">
            <Label htmlFor="dock-modify-qty">Quantity</Label>
            <Input
              id="dock-modify-qty"
              type="number"
              min={1}
              step={1}
              value={values.quantity}
              onChange={(e) => setValues((v) => ({ ...v, quantity: Number(e.target.value) }))}
              className="h-8 text-right tabular-nums"
            />
          </div>
          {withPrice && (
            <div className="grid grid-cols-[96px_1fr] items-center gap-2">
              <Label htmlFor="dock-modify-price">Price</Label>
              <Input
                id="dock-modify-price"
                type="number"
                min={0}
                step="any"
                value={values.price}
                onChange={(e) => setValues((v) => ({ ...v, price: Number(e.target.value) }))}
                className="h-8 text-right tabular-nums"
              />
            </div>
          )}
          {withTrigger && (
            <div className="grid grid-cols-[96px_1fr] items-center gap-2">
              <Label htmlFor="dock-modify-trigger">Trigger</Label>
              <Input
                id="dock-modify-trigger"
                type="number"
                min={0}
                step="any"
                value={values.trigger_price}
                onChange={(e) =>
                  setValues((v) => ({ ...v, trigger_price: Number(e.target.value) }))
                }
                className="h-8 text-right tabular-nums"
              />
            </div>
          )}
          {/* SUDARSHAN v0.26.0: changed elsewhere while this was open: what it is now. */}
          {moved && inBook && !busy && (
            <output className="block text-[12px] text-[color:var(--warning-text)]">
              {movedWords(inBook, priceDecimals(inBook.exchange))}
            </output>
          )}
          {held && (
            <p data-testid="dock-modify-held" className="text-[12px] text-muted-foreground">
              {held}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Keep as is
            </Button>
            <Button type="submit" disabled={!valid || busy || held !== null}>
              {busy ? 'Modifying' : 'Modify'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
