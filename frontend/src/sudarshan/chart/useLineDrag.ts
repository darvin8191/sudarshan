/**
 * Moving a working order by sliding its label on the phone chart (M4.7, N7).
 *
 * It is an entry point to the Orders page's own modify, not an order path:
 * the one thing sent from here is `modifyOrderSend` (`books/orderSends.ts`),
 * with the form `lineDrag.target` worked out, after the question is answered.
 *
 * - Off until "Move orders by dragging" is turned on, on this phone.
 * - A press of 250 ms on a movable label starts the slide; a shorter tap is the
 *   label's own (it opens the line's sheet). The line follows the finger as a
 *   preview (`PhoneChart.previewLine`); nothing is sent while it moves.
 * - Lifting the finger asks first. A second finger, Escape or a cancelled
 *   touch puts the line back and asks nothing.
 * - Modify sends once however it is tapped. Before it sends, the order is
 *   looked up again in the book: one that has filled, is no longer open, has a
 *   cancel on its way or has changed since the slide is refused with a sentence.
 * - After the modify is accepted the line stays at the new price, marked as
 *   sent, until the order book shows it (`lineDrag.settle`). A modify whose
 *   answer was lost or could not be confirmed is held the same way, marked
 *   "not confirmed", and the book is read again. Nothing is sent again by itself.
 */
import {
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { modifyHeldNow, modifyHeldWords, sendModifyHeld } from '@/sudarshan/books/modifyHold'
import { modifyOrderSend } from '@/sudarshan/books/orderSends'
import {
  cancelMark,
  isHeld,
  modifyMark,
  noteModifyBook,
  sentMarksNow,
  useSentMarks,
} from '@/sudarshan/books/sent'
import type { Order } from '@/types/trading'
import { showToast } from '@/utils/toast'
import {
  backWords,
  type LinePart,
  type MoveTarget,
  movingWords,
  type SentMove,
  settle,
  target,
  unmovable,
  waitOf,
} from './lineDrag'
import type { ChartLine } from './overlays'
import type { PhoneChart } from './phoneChart'
import type { PriceStore } from './prices'
import type { ChartBooks } from './useChartLines'

/** How long a label is pressed before it slides (owner decision D1). */
export const PRESS_MS = 250
/** How far a finger may drift during the press and still be pressing. */
const SLOP_PX = 10
/** How long after a slide ends the tap it would otherwise make is ignored. */
const CLICK_MS = 350

const GONE = 'This order is no longer open, so it cannot be moved.'
const CHANGED =
  'This order changed while you were moving it, so nothing was sent. Slide it again from where it is now.'

/** The question a finished slide asks. */
export interface MoveAsk {
  /** The order as it was when the finger lifted. */
  order: Order
  part: LinePart
  move: MoveTarget
}

export interface LineDrag {
  /** The chart's lines, with the movable ones marked and a sent move's words. */
  lines: ChartLine[]
  /** The line a press on a label standing for `ids` slides; null when none. */
  targetOf: (ids: readonly string[]) => string | null
  /** A label's `onPointerDown`. */
  press: (id: string, event: ReactPointerEvent) => void
  /** The line under the finger now. */
  dragging: string | null
  asking: MoveAsk | null
  /** The modify is on its way. */
  busy: boolean
  confirm: () => void
  putBack: () => void
  /** The book kept the old price: what to say, until dismissed. */
  notice: string | null
  dismiss: () => void
}

const idOf = (order: Order, part: LinePart) => `order:${order.orderid}:${part}`
const same = (a: Order, b: Order) =>
  Number(a.price) === Number(b.price) &&
  Number(a.trigger_price) === Number(b.trigger_price) &&
  Number(a.quantity) === Number(b.quantity) &&
  a.pricetype === b.pricetype

interface Gesture {
  id: string
  order: Order
  part: LinePart
  pointerId: number
  x: number
  y: number
  timer: ReturnType<typeof setTimeout> | null
  active: boolean
  price: number | null
  off: () => void
}

export function useLineDrag({
  owner,
  surface,
  lines,
  books,
  enabled,
  tick,
  decimals,
  prices,
  sandbox,
}: {
  owner: PhoneChart | null
  /** The element the chart is drawn in: a finger's height is read against it. */
  surface: { current: HTMLElement | null }
  lines: readonly ChartLine[]
  books: ChartBooks
  /** The phone's own setting, "Move orders by dragging". */
  enabled: boolean
  tick: number | null
  decimals: number
  prices: PriceStore
  sandbox: boolean
}): LineDrag {
  const marks = useSentMarks()
  const [dragging, setDragging] = useState<string | null>(null)
  const [asking, setAsking] = useState<MoveAsk | null>(null)
  const [busy, setBusy] = useState(false)
  const [sent, setSent] = useState<SentMove | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [, recheck] = useState(0)
  const once = useRef(false)
  const gesture = useRef<Gesture | null>(null)
  const counted = useRef<number | null>(null)
  const waiting = busy || sent !== null

  const shown = useMemo(
    () =>
      lines.map((line): ChartLine => {
        if (line.ref.kind !== 'order') return line
        const { order, part } = line.ref
        if (sent && sent.orderid === order.orderid && sent.part === part)
          return { ...line, note: movingWords(sent, decimals) }
        const movable =
          enabled &&
          !line.stale &&
          books.sandbox === sandbox &&
          unmovable(order, {
            cancelSent: isHeld(cancelMark(marks, sandbox, order.orderid)),
            moving: waiting,
          }) === null &&
          // v0.25.0: nor while a change of it is held, whoever sent it.
          modifyHeldWords(modifyMark(marks, sandbox, order.orderid)) === null
        return movable ? { ...line, movable } : line
      }),
    [lines, sent, decimals, enabled, books.sandbox, sandbox, marks, waiting]
  )

  const now = useRef({ owner, surface, shown, books, tick, prices, sandbox, asking })
  now.current = { owner, surface, shown, books, tick, prices, sandbox, asking }

  /** Show an order's lines where a move would put them; null puts them back. */
  const preview = useCallback((order: Order, move: MoveTarget | null) => {
    const chart = now.current.owner
    if (!chart) return
    const at = (part: LinePart, next: number, own: number) =>
      chart.previewLine(idOf(order, part), move && next !== own ? next : null)
    at('price', move?.form.price ?? 0, Number(order.price) || 0)
    at('trigger', move?.form.trigger_price ?? 0, Number(order.trigger_price) || 0)
  }, [])

  const targetOf = useCallback((ids: readonly string[]): string | null => {
    const here = now.current.shown.filter((line) => ids.includes(line.id))
    if (here.length !== ids.length || !here.every((line) => line.movable)) return null
    if (here.length === 1) return here[0].id
    // A stop-limit's two lines under one finger slide as its trigger: the limit follows.
    const orders = new Set(
      here.map((line) => (line.ref.kind === 'order' ? line.ref.order.orderid : ''))
    )
    if (orders.size !== 1) return null
    return here.find((line) => line.ref.kind === 'order' && line.ref.part === 'trigger')?.id ?? null
  }, [])

  const end = useCallback(() => {
    const held = gesture.current
    if (!held) return
    gesture.current = null
    if (held.timer !== null) clearTimeout(held.timer)
    held.off()
    try {
      now.current.surface.current?.releasePointerCapture?.(held.pointerId)
    } catch {
      /* it was never held */
    }
    setDragging(null)
  }, [])

  const press = useCallback(
    (id: string, event: ReactPointerEvent) => {
      if (gesture.current || now.current.asking) return
      if (event.pointerType === 'mouse' && event.button !== 0) return
      const line = now.current.shown.find((one) => one.id === id)
      if (!line?.movable || line.ref.kind !== 'order') return
      const { order, part } = line.ref
      const pointerId = event.pointerId

      const cancel = () => {
        const held = gesture.current
        if (held?.active) preview(held.order, null)
        end()
      }
      const onMove = (moved: PointerEvent) => {
        const held = gesture.current
        if (!held || moved.pointerId !== held.pointerId) return
        if (!held.active) {
          // It moved before the press was long enough: not a slide.
          if (Math.hypot(moved.clientX - held.x, moved.clientY - held.y) > SLOP_PX) end()
          return
        }
        moved.preventDefault()
        const { owner: chart, surface: el, tick: step } = now.current
        const top = el.current?.getBoundingClientRect().top ?? 0
        const price = chart?.priceAt(moved.clientY - top) ?? null
        if (price === null || !chart) return
        held.price = price
        const move = target(held.order, held.part, price, step, null)
        if (move && 'form' in move) preview(held.order, move)
        else if (move) chart.previewLine(held.id, price)
        else preview(held.order, null)
      }
      const onUp = (lifted: PointerEvent) => {
        const held = gesture.current
        if (!held || lifted.pointerId !== held.pointerId) return
        if (!held.active) return end() // a tap: the label's own
        // The tap this lift would make is not one.
        const swallow = (click: Event) => {
          click.preventDefault()
          click.stopPropagation()
          window.removeEventListener('click', swallow, true)
        }
        window.addEventListener('click', swallow, true)
        setTimeout(() => window.removeEventListener('click', swallow, true), CLICK_MS)
        const price = held.price
        end()
        const { books: book, tick: step, prices: store, sandbox: mode } = now.current
        const order = book.orders.find((one) => one.orderid === held.order.orderid)
        const why = !order
          ? GONE
          : (unmovable(order, {
              cancelSent: isHeld(cancelMark(sentMarksNow(), mode, order.orderid)),
            }) ?? modifyHeldNow(mode, order.orderid))
        const move =
          order && !why && price !== null
            ? target(order, held.part, price, step, store.get().tick?.ltp ?? null)
            : null
        if (!order || why || !move || !('form' in move)) {
          preview(held.order, null)
          const say = why ?? (move && 'problem' in move ? move.problem : null)
          if (say) showToast.warning(say, 'orders')
          return
        }
        preview(order, move)
        setNotice(null)
        setAsking({ order, part: held.part, move })
      }
      const onDown = (other: PointerEvent) => {
        if (other.pointerId !== pointerId) cancel() // a second finger
      }
      const onKey = (key: KeyboardEvent) => {
        if (key.key === 'Escape') cancel()
      }
      const onCancel = (lost: PointerEvent) => {
        if (lost.pointerId === pointerId) cancel()
      }
      window.addEventListener('pointermove', onMove, true)
      window.addEventListener('pointerup', onUp, true)
      window.addEventListener('pointercancel', onCancel, true)
      window.addEventListener('pointerdown', onDown, true)
      window.addEventListener('keydown', onKey, true)
      gesture.current = {
        id,
        order,
        part,
        pointerId,
        x: event.clientX,
        y: event.clientY,
        active: false,
        price: null,
        off: () => {
          window.removeEventListener('pointermove', onMove, true)
          window.removeEventListener('pointerup', onUp, true)
          window.removeEventListener('pointercancel', onCancel, true)
          window.removeEventListener('pointerdown', onDown, true)
          window.removeEventListener('keydown', onKey, true)
        },
        timer: setTimeout(() => {
          const held = gesture.current
          if (!held || held.pointerId !== pointerId) return
          held.timer = null
          held.active = true
          setDragging(id)
          try {
            // The moves stay this gesture's whatever the label under the finger becomes.
            now.current.surface.current?.setPointerCapture?.(pointerId)
            navigator.vibrate?.(10)
          } catch {
            /* neither is needed for the slide */
          }
        }, PRESS_MS),
      }
    },
    [end, preview]
  )

  const putBack = useCallback(() => {
    const ask = now.current.asking
    if (!ask) return
    // A modify already on its way is not undone by closing the question.
    if (!once.current) preview(ask.order, null)
    setAsking(null)
  }, [preview])

  const confirm = useCallback(() => {
    const ask = now.current.asking
    if (!ask || once.current) return
    const { books: book, sandbox: mode } = now.current
    const order = book.orders.find((one) => one.orderid === ask.order.orderid)
    const why = !order
      ? GONE
      : (unmovable(order, {
          cancelSent: isHeld(cancelMark(sentMarksNow(), mode, order.orderid)),
        }) ??
        // v0.25.0: a change of the order held, sent from anywhere (`books/modifyHold.ts`).
        modifyHeldNow(mode, order.orderid) ??
        (same(order, ask.order) && book.sandbox === mode ? null : CHANGED))
    if (!order || why) {
      showToast.warning(why ?? GONE, 'orders')
      preview(ask.order, null)
      setAsking(null)
      return
    }
    // Noted in the books' store before anything is awaited, as the Modify sheets note theirs:
    // no sheet sends a second change while this one has no answer. The call is unchanged.
    const going = sendModifyHeld(mode, order, () =>
      modifyOrderSend(order, ask.move.form, () => void book.refresh(), book.readSignal?.())
    )
    if (!going) return
    once.current = true
    setBusy(true)
    void going
      .then((outcome) => {
        if (outcome === 'refused') {
          // The question was closed while the modify was on its way (Put back, or the
          // phone's Back): nothing holds the preview any more, so the line goes back.
          if (!now.current.asking) preview(ask.order, null)
          return
        }
        // Accepted, or not confirmed (it may have gone): the line is held as sent either way
        // until the book settles it, and nothing is sent again by itself (review M1).
        preview(order, ask.move)
        counted.current = null
        setSent({
          orderid: order.orderid,
          part: ask.part,
          from: ask.move.from,
          to: ask.move.to,
          sentAt: Date.now(),
          reads: 0,
          ...(outcome === 'sent' ? {} : { held: outcome }),
        })
        setAsking(null)
      })
      .finally(() => {
        once.current = false
        setBusy(false)
      })
  }, [preview])

  // A sent move waits for the order book: each read asked after it is counted, an order
  // event that shows the new price settles it at once, and one timer ends the wait.
  const { orders, bookAt } = books
  // v0.25.0: each order book shown tells the store's own note of a change sent, as the line
  // sheet and the Orders page do: one the book shows landed, ended or gone lets go.
  useEffect(() => {
    if (bookAt !== null) noteModifyBook(books.sandbox, orders)
  }, [orders, bookAt, books.sandbox])
  useEffect(() => {
    if (!sent) return
    const order = orders.find((one) => one.orderid === sent.orderid) ?? null
    let move = sent
    if (bookAt !== null && bookAt > sent.sentAt && bookAt !== counted.current) {
      counted.current = bookAt
      move = { ...sent, reads: sent.reads + 1 }
    }
    const state = settle(move, order, Date.now())
    if (state === 'moving') {
      if (move !== sent) setSent(move)
      const timer = setTimeout(
        () => recheck((n) => n + 1),
        Math.max(0, sent.sentAt + waitOf(sent) - Date.now())
      )
      return () => clearTimeout(timer)
    }
    const chart = now.current.owner
    chart?.previewLine(`order:${sent.orderid}:price`, null)
    chart?.previewLine(`order:${sent.orderid}:trigger`, null)
    if (state === 'back') setNotice(backWords(sent, decimals, now.current.sandbox))
    setSent(null)
  })

  // Switched off, or the page going: a slide under way is put back.
  useEffect(() => {
    if (!enabled) {
      const held = gesture.current
      if (held?.active) preview(held.order, null)
      end()
    }
    return undefined
  }, [enabled, end, preview])
  useEffect(() => end, [end])

  return {
    lines: shown,
    targetOf,
    press,
    dragging,
    asking,
    busy,
    confirm,
    putBack,
    notice,
    dismiss: useCallback(() => setNotice(null), []),
  }
}
