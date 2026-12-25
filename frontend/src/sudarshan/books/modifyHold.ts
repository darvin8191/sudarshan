/**
 * The hold on a second change of a working order (v0.24.0 phone review M1, L2; v0.25.0 on
 * every place an order can be changed): the Modify sheets, the chart line sheet's form, a line
 * slid on the chart, the wide Orders dialog and the terminal dock's Modify all send a change
 * through `sendModifyHeld`.
 *
 * A change sent is held app-wide in the books' own store (`books/sent.ts`, kind `modify`), kept
 * across a reload as cancels are, from the tap. While it has no answer every other change of the
 * order sends nothing and says why. A refusal lets go at once. After an answer it holds until
 * the book shows the order changed, ended or gone (`noteModifyBook`), a pushed final status ends
 * it, or the hold's time is up: 15 s after the answer, 150 s from the tap when no answer came at
 * all (one Upstox call can take 120 s). Nothing is sent again by itself, and what is sent is the
 * caller's own call, unchanged.
 *
 * v0.26.0 (F4): a change made in another tab or on another device holds the order here as well,
 * from the server's push that it went (`noteModifyPushed`, called by hooks/useSocket.ts).
 */
import type { Order } from '@/types/trading'
import {
  beginSends,
  isHeld,
  modifyMark,
  type OrderFigures,
  type SendOutcome,
  type SentMark,
  sentMarksNow,
  settleSends,
} from './sent'

/** An order's three figures as it stands: what an edit is told from. */
export function figuresOf(
  order: Pick<Order, 'quantity' | 'price' | 'trigger_price'>
): OrderFigures {
  return {
    quantity: Number(order.quantity) || 0,
    price: Number(order.price) || 0,
    trigger_price: Number(order.trigger_price) || 0,
  }
}

/** What an order's card, its sheets and a refused second change say while a change holds it. */
export function modifyHeldWords(mark: SentMark | undefined): string | null {
  if (!isHeld(mark)) return null
  if (mark.state === 'sending')
    return 'A change for this order is on its way: no answer yet. Wait for it before changing the order again.'
  // F4 (v0.26.0): not sent from this screen, so it does not say "sent".
  if (mark.elsewhere)
    return 'Just changed from another tab, device or strategy: the new figures show here in a moment. Wait for them before changing it again.'
  if (mark.state === 'sent')
    return 'Change sent: the order shows it once the book is read again. Wait for that before changing it again.'
  return mark.noAnswer
    ? 'Change not confirmed: no answer came, and it may still be going through. Wait for the order to show it before changing it again.'
    : 'Change not confirmed: it may have gone through. Check the figures shown here before changing it again.'
}

/** The words while a change of this order is held, asked of the store as it stands now. */
export function modifyHeldNow(sandbox: boolean, orderid: string): string | null {
  return modifyHeldWords(modifyMark(sentMarksNow(), sandbox, orderid))
}

/** What a modify handler answered, as the store takes it: anything else sent nothing. */
function modifyOutcome(said: unknown): SendOutcome {
  return said === 'sent' || said === 'unconfirmed' || said === 'unanswered' ? said : 'refused'
}

/**
 * Send one change of a working order under the hold. Null, and nothing sent, while an earlier
 * change of the order is held (ask `modifyHeldNow` for the words). Otherwise the order is noted
 * before anything is awaited, `send` is called once, at once, and its outcome settles the note:
 * a second caller on the same order (a sheet closed and opened again, a drag on the chart while
 * a sheet's change has no answer) gets null.
 */
export function sendModifyHeld<T>(
  sandbox: boolean,
  /** The books' order, or the terminal dock's: what is read is the id and the three figures. */
  order: Pick<Order, 'orderid' | 'quantity' | 'price' | 'trigger_price'>,
  send: () => Promise<T> | T
): Promise<T> | null {
  if (isHeld(modifyMark(sentMarksNow(), sandbox, order.orderid))) return null
  const batch = beginSends('modify', sandbox, [{ id: order.orderid, figures: figuresOf(order) }])
  let going: Promise<T>
  try {
    going = Promise.resolve(send())
  } catch (error) {
    going = Promise.reject(error)
  }
  return going.then(
    (said) => {
      settleSends(batch, modifyOutcome(said))
      return said
    },
    (error) => {
      // The handler itself broke: whether the change went, or is still going, is not known.
      settleSends(batch, 'unanswered')
      throw error
    }
  )
}
