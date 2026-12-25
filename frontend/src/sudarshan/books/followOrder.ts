import { useEffect, useRef } from 'react'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { units } from './cards/format'
import { type OrderFigures, orderFigures } from './sent'

/**
 * v0.26.0 (F4 of the v0.25.0 review): a Modify form left open while its order changes: in another
 * tab, on another device, or by an earlier change of its own landing late. The form kept the figures
 * it opened with, so once the order could be changed again, sending an edit of one box put the old
 * figures of the others back. A box not typed in now takes the book's new figure, one typed in keeps
 * what was typed, and the form says what the order is now.
 *
 * The wide Orders dialog and the /trading dock's use this hook. The phone's sheet (`cards/ModifySheet.tsx`)
 * keeps its boxes as text and follows by the same rule, with the same words.
 */

/** An order as every form here holds it: its three figures and its type. */
export interface FormOrder {
  quantity: unknown
  price: unknown
  trigger_price: unknown
  pricetype?: unknown
}

const FIGURES = ['quantity', 'price', 'trigger_price'] as const

export function figuresMoved(was: OrderFigures, now: OrderFigures): boolean {
  return FIGURES.some((key) => was[key] !== now[key])
}

/** "This order changed while this was open. It is now 65 at 89.00, trigger 90.00. ..." */
export function movedWords(now: FormOrder, decimals: number): string {
  const { quantity, price, trigger_price } = orderFigures(now)
  const type = String(now.pricetype ?? '').toUpperCase()
  const at = type === 'LIMIT' || type === 'SL' ? ` at ${formatPrice(price, decimals)}` : ''
  const trigger =
    type === 'SL' || type === 'SL-M' ? `, trigger ${formatPrice(trigger_price, decimals)}` : ''
  return `This order changed while this was open. It is now ${units(quantity)}${at}${trigger}. Check the boxes before you send.`
}

/**
 * Keep a form of numbers on the order it is about. `opened` is the order as the form took it (the
 * same object while it is open), `now` the same order as the book has it. True once the two differ.
 */
export function useFollowOrder<Form extends OrderFigures>(
  opened: FormOrder | null,
  now: FormOrder | null | undefined,
  setForm: (update: (form: Form) => Form) => void
): boolean {
  /** The figures the boxes not typed in hold, and the opening they belong to. */
  const filled = useRef<{ of: FormOrder; figures: OrderFigures } | null>(null)
  useEffect(() => {
    if (!opened) {
      filled.current = null
      return
    }
    if (filled.current?.of !== opened) {
      filled.current = { of: opened, figures: orderFigures(opened) }
    }
    if (!now) return
    const was = filled.current.figures
    const next = orderFigures(now)
    if (!figuresMoved(was, next)) return
    filled.current = { of: opened, figures: next }
    setForm((form) => {
      const followed: Partial<OrderFigures> = {}
      for (const key of FIGURES) if (form[key] === was[key]) followed[key] = next[key]
      return { ...form, ...followed }
    })
  }, [opened, now, setForm])
  return opened !== null && !!now && figuresMoved(orderFigures(opened), orderFigures(now))
}
