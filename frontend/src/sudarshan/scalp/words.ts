/**
 * What the quick-order screen says (D22), free of React: the cause, then what to do next, in a
 * trader's words. No code, no order number, no status word of the server's.
 */

import { units } from '@/sudarshan/books/cards/format'
import { contractOf } from '@/sudarshan/books/sandboxToast'
import { istTime } from '@/sudarshan/books/time'
import { formatAmount, formatPrice } from '@/sudarshan/dashboard/format'
import { strikeWords } from '@/sudarshan/options/words'
import { type Buy, type BuyOrder, heldUntil } from './buys'
import type { AskWhy, OrderKind, PriceState, Side } from './rules'

export const SIDE_WORD: Record<Side, 'CE' | 'PE'> = { ce: 'CE', pe: 'PE' }

// -- why an order was not sent -----------------------------------------------------------------

export const OFFLINE =
  'This phone is offline, so nothing was sent. Press again once it is connected.'
export const MODE_UNREAD =
  'The app did not answer, so nothing was sent. Check the connection, then press again.'
export const TOO_LATE =
  'This phone went to sleep after the press, so nothing was sent. Check the price, then press again.'
export const NAMED_NO_ORDER = 'The app took this buy, but could not say which order it became.'
export const HAS_CHANGED =
  'This position has changed, so nothing was sent. Look at it again, then press.'
export const BUY_MAY_FILL =
  'A buy of this contract may still be placed or filled. This exit closes only what is held now.'
/** An order in the book that fits a buy with no answer: it may be that buy, or one from elsewhere. */
export const ORDER_LIKE_IT = 'An order like it is in Orders'
export const WAITS_FOR_YOU =
  'Nothing has gone out yet: this buy waits for your approval in the Action Center.'

/** A half exit the app queued (Semi-Auto was switched on as it went): nothing is at Upstox. */
export const EXIT_WAITS_FOR_YOU =
  'Semi-Auto is on: this exit waits for your approval in the Action Center, and nothing has gone out. Approved, it closes no more than you still hold then. To be out now, reject it there and use Exit.'

/** The mode was switched on another device, or in another tab. */
export function modeChanged(toAnalyze: boolean): string {
  return toAnalyze
    ? 'The app has been switched to Analyze mode, so nothing was sent. This screen shows the sandbox now: check it, then press again.'
    : 'The app has been switched to Live, so nothing was sent. This screen shows your Upstox account now: check it, then press again.'
}

/** The same switch in the moment between that look and the send: the buy is in the other book. */
export function wentElsewhere(toSandbox: boolean): string {
  return toSandbox
    ? 'The app was switched to Analyze mode as this buy went: it is in the sandbox, not at Upstox.'
    : 'The app was switched to Live as this buy went: it is a real order at Upstox. Look at it in Orders.'
}

// -- figures -----------------------------------------------------------------------------------

export const rupees = (value: number): string => `₹${formatPrice(value, 2)}`
/** A cost or a sum: whole rupees from a thousand up, where the paise say nothing. */
export const roundRupees = (value: number): string =>
  `₹${formatAmount(value, Math.abs(value) >= 1_000 ? 0 : 2)}`

export const lotsWords = (lots: number): string =>
  `${formatAmount(lots, 0)} lot${lots === 1 ? '' : 's'}`

/** "limit 102.35", "at market". */
export function priceWords(kind: OrderKind, price: number | null): string {
  return kind === 'LIMIT' && price !== null ? `limit ${formatPrice(price, 2)}` : 'at market'
}

/** "Ask + 0.50" or "Market order": the kind of order Buy sends; its button names the limit. */
export function kindWords(kind: OrderKind, step: number): string {
  if (kind === 'MARKET') return 'Market order'
  return step === 0 ? 'At the ask' : `Ask + ${formatPrice(step, 2)}`
}

/** What a limit can cost over the ask, for the quantity on the screen: "up to ₹32.50 more". */
export function slippageWords(slippage: number | null): string {
  if (slippage === null) return 'no ask now'
  return slippage === 0 ? 'nothing more' : `up to ${roundRupees(slippage)} more`
}

/** "65 NIFTY 25,900 CE · 17 Nov": what an order is for. */
export function orderWords(order: Pick<BuyOrder, 'symbol' | 'exchange' | 'quantity'>): string {
  return `${units(order.quantity)} ${contractOf(order)}`
}

/** "1 min 20 s", "40 s". */
export function waitWords(ms: number): string {
  const seconds = Math.max(1, Math.ceil(ms / 1_000))
  const minutes = Math.floor(seconds / 60)
  if (minutes === 0) return `${seconds} s`
  return seconds % 60 === 0 ? `${minutes} min` : `${minutes} min ${seconds % 60} s`
}

// -- the last buy ------------------------------------------------------------------------------

export const NOT_SURE = 'Not sure if it was placed'

export interface BuyNews {
  /** `wait`: on its way or working; `warn`: not sure; `bad`: it did not go, or ended unfilled. */
  tone: 'wait' | 'good' | 'warn' | 'bad'
  title: string
  detail: string
  /** How long it can take still: it changes every second, so it is not read out as news. */
  wait?: string
  /** The order book has something to say, or to change: a link to Orders goes with it. */
  orders: boolean
  /** It can be put away. */
  done: boolean
}

/** What became of the last buy, as far as an answer and the order book say. */
export function buyNews(buy: Buy, now: number): BuyNews {
  const what = orderWords(buy.order)
  const at = priceWords(buy.order.kind, buy.order.price)
  const where = buy.sandbox ? 'the sandbox' : 'Upstox'
  if (buy.phase === 'sending')
    return {
      tone: 'wait',
      title: 'Sending the buy',
      detail: `${what}, ${at}`,
      orders: false,
      done: false,
    }
  if (buy.phase === 'queued')
    return {
      tone: 'wait',
      title: 'Waiting for your approval',
      detail: buy.said ?? WAITS_FOR_YOU,
      orders: false,
      done: true,
    }
  if (buy.phase === 'refused')
    return {
      tone: 'bad',
      title: 'Not placed',
      detail: buy.said ?? `${what} was not sent.`,
      orders: false,
      done: true,
    }
  if (buy.phase === 'unsure') {
    const left = heldUntil(buy) - now
    if (left <= 0)
      return {
        tone: 'warn',
        title: NOT_SURE,
        detail: `The buy of ${what}, sent at ${istTime(buy.pressedAt)}, was never confirmed. Look in Orders before you buy again.`,
        orders: true,
        done: true,
      }
    const looked = buy.missingAt === null ? '' : `Not in Orders at ${istTime(buy.missingAt)}. `
    return {
      tone: 'warn',
      title: NOT_SURE,
      detail: `No word yet from ${where} on ${what}, sent at ${istTime(buy.pressedAt)}.`,
      wait: `${looked}Buy waits until it is known, ${waitWords(left)} at most.`,
      orders: true,
      done: false,
    }
  }
  return placedNews(buy, what, at)
}

/**
 * An order told by its likeness, with no answer to this buy: what the book says of it, and that
 * the app cannot say it is this buy. Never "Bought" on a guess.
 */
function alikeNews(buy: Buy, what: string): BuyNews {
  const status = buy.seen?.status
  const became =
    status === 'complete'
      ? 'It is filled'
      : status === 'rejected'
        ? 'It was rejected'
        : status === 'cancelled'
          ? 'It was cancelled'
          : 'It is waiting to be filled'
  return {
    tone: 'warn',
    title: ORDER_LIKE_IT,
    detail: `${what}, sent at ${istTime(buy.pressedAt)}, got no answer. ${became}. It may be this buy or one from another screen: look at it in Orders and at what is held before you buy again.`,
    orders: true,
    done: true,
  }
}

function placedNews(buy: Buy, what: string, at: string): BuyNews {
  const { seen } = buy
  if (buy.alike) return alikeNews(buy, what)
  const bought = seen?.average ? ` at ${formatPrice(seen.average, 2)}` : ''
  switch (seen?.status) {
    case 'complete':
      return { tone: 'good', title: `Bought${bought}`, detail: what, orders: false, done: true }
    case 'rejected':
      return {
        tone: 'bad',
        title: `Rejected by ${buy.sandbox ? 'the sandbox' : 'Upstox'}`,
        detail: seen.reason ? `${what}. ${seen.reason}` : `${what}. Orders has the reason.`,
        orders: true,
        done: true,
      }
    case 'cancelled': {
      // Nothing bought is said only when the book says so. The Live order book states no filled
      // quantity, and an order cancelled after part of it filled leaves that part held.
      const { filled } = seen
      const part = filled !== null && filled > 0 && filled < buy.order.quantity
      if (filled === 0 || part)
        return {
          tone: part ? 'good' : 'bad',
          title: part
            ? `Bought ${units(filled)}, the rest was cancelled`
            : 'Cancelled, nothing bought',
          detail: what,
          orders: true,
          done: true,
        }
      return {
        tone: 'warn',
        title: 'Cancelled. Check what is held.',
        detail: `${what}. Part of it may have been bought before it was cancelled: the list above and Orders show it.`,
        orders: true,
        done: true,
      }
    }
    case undefined:
      return { tone: 'wait', title: 'Buy sent', detail: `${what}, ${at}`, orders: true, done: true }
    default: {
      const some = seen?.filled ?? null
      const part = some !== null && some > 0 && some < buy.order.quantity
      return {
        tone: 'wait',
        title: part
          ? `Bought ${units(some)} of ${units(buy.order.quantity)} so far`
          : 'Waiting to be filled',
        detail: `${what}, ${at}. Change or cancel it in Orders.`,
        orders: true,
        done: true,
      }
    }
  }
}

// -- before a buy ------------------------------------------------------------------------------

/** What a state of the ask says on the screen, or null while it is current. */
export function priceWarning(state: PriceState): string | null {
  switch (state.kind) {
    case 'old':
      return state.at === null
        ? 'These prices are not current. A buy asks first.'
        : `These prices are from ${istTime(state.at)}, not now. A buy asks first.`
    case 'hours':
      return 'The market’s hours could not be read. A buy asks first.'
    default:
      return null
  }
}

/** The confirmation's warnings, the most telling first. The switch being on is no warning. */
export function askWarnings(
  why: readonly AskWhy[],
  { earlier, price, contract }: { earlier: Buy | null; price: PriceState; contract: string }
): string[] {
  const said: string[] = []
  for (const each of why) {
    if (each === 'earlier' && earlier)
      said.push(
        `The buy of ${orderWords(earlier.order)} at ${istTime(earlier.pressedAt)} was never confirmed. If Orders shows it, this buys a second time.`
      )
    if (each === 'closed')
      said.push('The market is closed: this exit may be refused until it opens.')
    if (each === 'old')
      said.push(
        price.kind === 'old' && price.at !== null
          ? `This price is from ${istTime(price.at)}, not now.`
          : 'This price is not current.'
      )
    if (each === 'hours') said.push('The market’s hours could not be read: it may be shut.')
    if (each === 'moved')
      said.push(`The screen changed just before your press: this is ${contract}.`)
  }
  return said
}

/** What an exit leaves in the order book: the buys that still wait, on what it closes. */
export function waitingWords(buys: number): string | null {
  if (buys === 0) return null
  return buys === 1
    ? 'A buy on it is still waiting to be filled, and stays. Cancel it in Orders.'
    : `${buys} buys are still waiting to be filled, and stay. Cancel them in Orders.`
}

/** "25,900 CE" */
export const strikeName = (strike: number, side: Side): string =>
  `${strikeWords(strike)} ${SIDE_WORD[side]}`
