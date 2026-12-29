/**
 * What the quick-order screen sends (D22): one buy, one exit, half an exit, and an exit for each
 * option it lists. No new way to the broker: a buy is the order ticket's own call
 * (`/api/v1/placeorder`), Exit is the Positions page's (`closePositionSend`: the server sizes it),
 * and a half is the scalping terminal's reducing close (`/scalping/api/close_leg`: in Live never
 * more than is held; the sandbox sends what it is asked, so there the position is read first).
 * In Semi-Auto the server refuses a Live half in words (an exit that waits for a tap is no exit);
 * one it queued all the same is said as waiting, never as sent, and holds nothing.
 * Every one goes through the server's own checks (the risk guard, one exit at a time).
 *
 * Before each one, two questions, because this screen can send on a single press:
 *
 * - Is the server in the mode on the screen? Live and Analyze can be switched from another device
 *   while this one sleeps. When it is not, nothing is sent and the screen takes the server's mode.
 *   When it does not say, nothing goes but an exit in Live: that one cannot wait, it only ever
 *   closes, and a server gone over to Analyze refuses it (below). An exit in the sandbox waits.
 * - Is it still the moment it was pressed? A phone locked between the press and the send would
 *   send it when it wakes. After `SEND_BY_MS` nothing goes.
 *
 * The first question is asked a moment before the order, and the app can be switched in that
 * moment. So every buy and every exit from here also names the mode it was decided in
 * (`expected_mode`), and the server refuses it, in a sentence, when it is in the other one as the
 * order takes its way (`sudarshan/books/expected_mode.py`). The screen then takes the server's mode.
 *
 * Nothing is ever sent twice from here: a buy is claimed before it comes here (`buys.ts`), an exit
 * is held from the press (`books/sent.ts`), and an answer that does not come ends in "Not sure if
 * it was placed", never in another send.
 */
import { scalpingApi } from '@/api/scalping'
import { SEND_TIMEOUT_MS, tradingApi } from '@/api/trading'
import { halfQuantity } from '@/components/trading/dock/chartOrderRows'
import type { AppMode } from '@/stores/themeStore'
import { WAITS, waitKindOf } from '@/sudarshan/books/approvalWords'
import { positionId } from '@/sudarshan/books/cards/PositionCards'
import { exitSentWords, orderToastId } from '@/sudarshan/books/liveToast'
import { turnScreen } from '@/sudarshan/books/namedMode'
import { closePositionSend } from '@/sudarshan/books/orderSends'
import {
  answerBody,
  answeredHeld,
  heldText,
  sentOrderIds,
  thrownOutcome,
} from '@/sudarshan/books/sendOutcome'
import {
  exitMark,
  isHeld,
  type SendOutcome,
  type SentAnswer,
  sendHeld,
  sentMarksNow,
} from '@/sudarshan/books/sent'
import {
  sayTicketFailure,
  ticketFailure,
  ticketRefusalReason,
} from '@/sudarshan/ticket/ticketFailure'
import type { Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import { ANSWER_MS, type Buy, moveBuy, settleBuy } from './buys'
import { forgetHalf, noteHalf } from './halves'
import {
  EXIT_WAITS_FOR_YOU,
  HAS_CHANGED,
  MODE_UNREAD,
  modeChanged,
  NAMED_NO_ORDER,
  OFFLINE,
  TOO_LATE,
  WAITS_FOR_YOU,
  wentElsewhere,
} from './words'

/** The strategy this screen's orders carry, as the ticket's carry the page they came from. */
export const STRATEGY = 'Quick order'
/** How long the server has to say its mode before an order is given up. */
export const MODE_MS = 3_000
/** The same for an exit in Live, which goes anyway after it. */
export const LIVE_EXIT_MODE_MS = 1_500
/** An order not sent this long after its press is not sent at all. */
export const SEND_BY_MS = 6_000

const text = (value: unknown): string => String(value ?? '').trim()

/** Live or Analyze, as the server has it now; null when it did not say in time. */
export async function serverMode(withinMs: number): Promise<AppMode | null> {
  const stop = new AbortController()
  const timer = setTimeout(() => stop.abort(), withinMs)
  try {
    const response = await fetch('/auth/analyzer-mode', {
      credentials: 'include',
      cache: 'no-store',
      headers: { Accept: 'application/json' },
      signal: stop.signal,
    })
    if (!response.ok) return null
    const body = (await response.json()) as { status?: unknown; data?: { analyze_mode?: unknown } }
    const analyze = body?.status === 'success' ? body.data?.analyze_mode : undefined
    if (analyze === true || analyze === 1) return 'analyzer'
    return analyze === false || analyze === 0 ? 'live' : null
  } catch {
    return null
  } finally {
    clearTimeout(timer)
  }
}

/** Why an order pressed at `pressedAt` on a screen in this book may not go, or null when it may. */
async function whyNotNow(
  sandbox: boolean,
  pressedAt: number,
  liveExit = false
): Promise<string | null> {
  if (navigator.onLine === false) return OFFLINE
  const mode = await serverMode(liveExit ? LIVE_EXIT_MODE_MS : MODE_MS)
  if (Date.now() - pressedAt > SEND_BY_MS) return TOO_LATE
  if (mode === null) return liveExit ? null : MODE_UNREAD
  if ((mode === 'analyzer') === sandbox) return null
  // The page follows the server at once: its banner, its accent, and the other book's positions.
  return follow(mode, expected(sandbox))
}

/** Turn the page to the server's mode, and rest every order button for a moment (`turnScreen`). */
function follow(mode: AppMode, pressedIn?: 'analyze' | 'live'): string {
  const said = modeChanged(mode === 'analyzer')
  turnScreen(mode === 'analyzer' ? 'analyze' : 'live', said, pressedIn)
  return said
}

/** The mode an order from a screen in this book names to the server. */
const expected = (sandbox: boolean): 'analyze' | 'live' => (sandbox ? 'analyze' : 'live')

/**
 * After a refusal: the server may have refused because it was switched. Its mode is asked for, and
 * the screen takes it when it is the other one, so the next press is made on the right book.
 */
function followServer(sandbox: boolean): void {
  void serverMode(MODE_MS).then((mode) => {
    if (mode !== null && (mode === 'analyzer') !== sandbox) follow(mode)
  })
}

/** How long the word that a buy is in the other book stays. */
const ELSEWHERE_MS = 20_000

/** The app was switched after it was asked, and before the buy: said over whatever is on the screen. */
function sayElsewhere(id: string, inSandbox: boolean): void {
  // Filed where it is, so the screen, which now shows that book, does not lose it.
  moveBuy(id, inSandbox)
  follow(inSandbox ? 'analyzer' : 'live')
  showToast.warning(wentElsewhere(inSandbox), 'orders', { duration: ELSEWHERE_MS })
}

/**
 * Send one claimed buy and settle it. It is settled whatever happens, so its claim is never left
 * behind: with no answer in `ANSWER_MS` it is "not sure", and the answer still settles it when it
 * comes. Resolves with whether anything may have reached the broker, for the books' read.
 */
export async function sendBuy(buy: Buy, apiKey: string): Promise<boolean> {
  const { sandbox } = buy
  let late: ReturnType<typeof setTimeout> | null = null
  try {
    const why = await whyNotNow(sandbox, buy.pressedAt)
    if (why !== null) {
      settleBuy(buy.id, { phase: 'refused', said: why })
      return false
    }
    const { symbol, exchange, quantity, product, kind, price } = buy.order
    const order = {
      exchange,
      symbol,
      action: 'BUY' as const,
      quantity,
      pricetype: kind,
      product,
      ...(kind === 'LIMIT' && price !== null ? { price } : {}),
    }
    late = setTimeout(
      () => settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }),
      ANSWER_MS
    )
    try {
      const response = await tradingApi.placeOrder({
        apikey: apiKey,
        strategy: STRATEGY,
        ...order,
        expected_mode: expected(sandbox),
      })
      const answer = response as unknown as Record<string, unknown>
      const orderid = text(answer?.orderid)
      if (answer?.status === 'success') {
        if (orderid) {
          settleBuy(buy.id, { phase: 'sent', orderid })
          // Only the sandbox's answer names its mode.
          const inSandbox = answer.mode === 'analyze'
          if (inSandbox !== sandbox) sayElsewhere(buy.id, inSandbox)
        } else if (answer.mode === 'semi_auto') {
          const waits = waitKindOf(answer, kind)
          settleBuy(buy.id, {
            phase: 'queued',
            said: waits === 'order' ? WAITS_FOR_YOU : WAITS[waits],
          })
        }
        // Taken, and no order named: it may be at the broker. Never called placed, never sent again.
        else settleBuy(buy.id, { phase: 'unsure', noAnswer: false, said: NAMED_NO_ORDER })
        return true
      }
      const held = answeredHeld(response)
      const said = sayTicketFailure(order, held ?? 'refused', answer?.message, sandbox)
      if (held) settleBuy(buy.id, { phase: 'unsure', noAnswer: held === 'unanswered', said })
      else {
        settleBuy(buy.id, { phase: 'refused', said })
        followServer(sandbox)
      }
      return held !== null
    } catch (error) {
      const outcome = ticketFailure(error)
      const said = sayTicketFailure(order, outcome, ticketRefusalReason(error), sandbox)
      if (outcome === 'refused') {
        settleBuy(buy.id, { phase: 'refused', said })
        followServer(sandbox)
      } else settleBuy(buy.id, { phase: 'unsure', noAnswer: outcome === 'unanswered', said })
      return outcome !== 'refused'
    }
  } catch {
    // This screen's own fault, and whether the order went is not known: held, never sent again.
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null })
    return true
  } finally {
    if (late !== null) clearTimeout(late)
  }
}

const targetOf = (position: Position) => ({
  id: positionId(position),
  was: Number(position.quantity) || 0,
  exchange: position.exchange,
  symbol: position.symbol,
  product: position.product,
})

/** Whether an exit of this position is already on its way, or not yet seen done. */
export function exitHeld(position: Position, sandbox: boolean): boolean {
  return isHeld(exitMark(sentMarksNow(), sandbox, positionId(position)))
}

type Go = Promise<string | null>
const exitMayGo = (sandbox: boolean): Go => whyNotNow(sandbox, Date.now(), !sandbox)

/** One exit, held from now. Nothing when one is held for it already. */
async function sendExit(
  position: Position,
  sandbox: boolean,
  go: Go,
  send: () => Promise<SendOutcome | SentAnswer>
): Promise<SendOutcome> {
  if (exitHeld(position, sandbox)) return 'refused'
  return sendHeld('exit', sandbox, [targetOf(position)], async () => {
    const why = await go
    if (why === null) {
      const outcome = await send()
      if (outcome === 'refused') followServer(sandbox)
      return outcome
    }
    // One sentence for an Exit all's rows: they share its toast.
    showToast.error(why, 'positions', { id: 'sudarshan-quick-exit' })
    return 'refused'
  })
}

/** Exit one position at market: the app's own Exit, sized by the server. */
export function exitPosition(
  position: Position,
  sandbox: boolean,
  refresh: () => void
): Promise<SendOutcome> {
  return exitPositions([position], sandbox, refresh).then(([outcome]) => outcome ?? 'refused')
}

/** Exit each of these positions, each held and answered on its own; one already on its way is left. */
export function exitPositions(
  positions: readonly Position[],
  sandbox: boolean,
  refresh: () => void
): Promise<SendOutcome[]> {
  const free = positions.filter((position) => !exitHeld(position, sandbox))
  if (free.length === 0) return Promise.resolve([])
  const go = exitMayGo(sandbox)
  return Promise.all(
    free.map((position) => {
      forgetHalf(sandbox, positionId(position))
      return sendExit(position, sandbox, go, () =>
        closePositionSend(position, refresh, expected(sandbox))
      )
    })
  )
}

/** Half of what is held, in whole lots; 0 when one lot is all there is. */
export function halfOf(position: Pick<Position, 'quantity'>, lot: number | null): number {
  return lot === null ? 0 : halfQuantity(Number(position.quantity) || 0, lot)
}

/** How long the read of what is held may take before a half goes without it. */
export const HELD_READ_MS = 3_000

/**
 * Whether the book still holds what the button named, on the same side. The half on the button is
 * half of that: when part of the position was closed from another tab, or by a stop, since the
 * row was drawn, the same figure is more than half of what is left, and can be all of it. In the
 * sandbox it could even open a position the other way. More held than the button named (a buy
 * filled under the finger) leaves the figure on the button less than half, and it goes. A read
 * that fails, or takes too long, does not stop an exit: in Live the server never closes more than
 * is held.
 */
async function stillThere(position: Position, apiKey: string): Promise<boolean> {
  try {
    const answer = await within(tradingApi.getPositions(apiKey), HELD_READ_MS)
    if (answer === 'no answer' || answer.status !== 'success' || !Array.isArray(answer.data))
      return true
    const now = answer.data.find((each) => positionId(each) === positionId(position))
    const held = Number(now?.quantity) || 0
    const named = Number(position.quantity)
    return Math.sign(held) === Math.sign(named) && Math.abs(held) >= Math.abs(named)
  } catch {
    return true
  }
}

/** Exit half of one position at market, in whole lots. */
export function exitHalf(
  position: Position,
  lot: number | null,
  sandbox: boolean,
  refresh: () => void,
  apiKey: string
): Promise<SendOutcome> {
  const quantity = halfOf(position, lot)
  if (quantity <= 0 || exitHeld(position, sandbox)) return Promise.resolve('refused')
  const id = positionId(position)
  noteHalf(sandbox, id, { was: Number(position.quantity), quantity })
  return sendExit(position, sandbox, exitMayGo(sandbox), async () => {
    if (!(await stillThere(position, apiKey))) {
      showToast.error(HAS_CHANGED, 'positions')
      refresh()
      return 'refused'
    }
    return closeHalf(position, quantity, sandbox, refresh)
  }).then((outcome) => {
    if (outcome === 'refused' || outcome === 'placing') forgetHalf(sandbox, id)
    return outcome
  })
}

/** Resolves with `work`, or rejects as a request with no answer does once `ms` have gone. */
function within<T>(work: Promise<T>, ms: number): Promise<T | 'no answer'> {
  let timer: ReturnType<typeof setTimeout>
  const out = new Promise<'no answer'>((resolve) => {
    timer = setTimeout(() => resolve('no answer'), ms)
  })
  return Promise.race([work, out]).finally(() => clearTimeout(timer))
}

/**
 * The scalping close's refusals that mean an earlier order for the position is still at work
 * (`sudarshan/books/surface_exits.py`, its `why`): that one holds the row.
 */
const EARLIER_AT_WORK = new Set(['busy', 'earlier', 'working'])
const earlierAtWork = (error: unknown): boolean =>
  EARLIER_AT_WORK.has(text((answerBody(error) as { why?: unknown } | null | undefined)?.why))

/** The orders an answer names: its own, or one for each part the server split it into. */
function placedOf(answer: unknown): { ids: string[]; refused: string | null } {
  const parts = (answer as { results?: unknown } | null)?.results
  if (!Array.isArray(parts) || parts.length === 0)
    return { ids: sentOrderIds(answer), refused: null }
  const placed = parts.filter((part) => (part as { status?: unknown })?.status === 'success')
  if (placed.length === 0)
    return { ids: [], refused: text((parts[0] as { message?: unknown })?.message) }
  return { ids: placed.flatMap((part) => sentOrderIds(part)), refused: null }
}

async function closeHalf(
  position: Position,
  quantity: number,
  sandbox: boolean,
  refresh: () => void
): Promise<SendOutcome | SentAnswer> {
  const action = Number(position.quantity) > 0 ? ('SELL' as const) : ('BUY' as const)
  const { symbol, exchange } = position
  const product = position.product as 'MIS' | 'NRML'
  const order = { symbol, exchange, action, quantity, product }
  // E31: named after this screen, as its buys are; the route is the scalping terminal's.
  const asked = { ...order, strategy: STRATEGY, expected_mode: expected(sandbox) }
  const refuse = (reason: unknown): SendOutcome => {
    sayTicketFailure({ ...order, pricetype: 'MARKET' }, 'refused', reason, sandbox)
    return 'refused'
  }
  try {
    const answer = await within(scalpingApi.closeLeg(asked), SEND_TIMEOUT_MS)
    if (answer !== 'no answer' && answer?.status === 'success') {
      const { ids, refused } = placedOf(answer)
      if (refused !== null) return refuse(refused)
      // Queued for approval, no order named: nothing is at the broker, so nothing is held for it.
      if (ids.length === 0 && (answer as { mode?: unknown }).mode === 'semi_auto') {
        showToast.warning(EXIT_WAITS_FOR_YOU, 'positions')
        return 'refused'
      }
      // In Analyze mode the sandbox says it itself (hooks/useSocket.ts); in Live this is one toast
      // with the server's own word on the order.
      if (!sandbox) {
        const id = orderToastId(ids[0])
        const words = exitSentWords({ symbol, exchange, sent: { action, quantity } })
        showToast.success(words, 'positions', id ? { id } : undefined)
      }
      refresh()
      return { outcome: 'sent', orderids: ids }
    }
    const held = answer === 'no answer' ? 'unanswered' : answeredHeld(answer)
    if (held === null) return refuse((answer as { message?: unknown }).message)
    showToast.warning(heldText('exit', held, answer), 'positions')
    refresh()
    return held
  } catch (error) {
    const outcome = thrownOutcome(error)
    if (outcome === 'refused') {
      const said = refuse(ticketRefusalReason(error))
      return earlierAtWork(error) ? 'placing' : said
    }
    showToast.warning(heldText('exit', outcome, answerBody(error)), 'positions')
    refresh()
    return outcome
  }
}
