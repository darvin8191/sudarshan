/**
 * The owner's GTTs that wait beside a watched position (M5.20, v0.28.0). A GTT is in no order book
 * until its price comes, so the sheet did not name it, and the server's exit left it behind to
 * open a new position later. The server now cancels it before its own exit, as it does his resting
 * stop (`sudarshan/bracket/own_gtts.py`, which decides; this only names what is there).
 */
import { useQuery } from '@tanstack/react-query'
import { tradingApi } from '@/api/trading'
import { units } from '@/sudarshan/books/cards/format'
import { price } from '@/sudarshan/books/cards/parts'
import type { GttOrder, Position } from '@/types/trading'

export interface WaitingGtt {
  id: string
  side: 'BUY' | 'SELL'
  quantity: number
  /** The prices it waits for, lowest first: two for a stop with a target. */
  triggers: number[]
}

type Held = Pick<Position, 'exchange' | 'symbol' | 'product' | 'quantity'>

const word = (value: unknown): string => String(value ?? '').toUpperCase()

/** One for delivery can be the Protect of shares in Holdings: the server never touches it. */
const forDelivery = (position: Held): boolean => word(position.product) === 'CNC'

/** Of the GTT book, those whose order would close the position: its contract, product and side. */
export function closingGtts(book: readonly GttOrder[], position: Held): WaitingGtt[] {
  if (forDelivery(position)) return []
  const side = Number(position.quantity) < 0 ? 'BUY' : 'SELL'
  return book.flatMap((gtt) => {
    const same =
      word(gtt.status) === 'ACTIVE' &&
      word(gtt.symbol) === word(position.symbol) &&
      word(gtt.exchange) === word(position.exchange)
    const legs = same
      ? gtt.legs.filter(
          (leg) => word(leg.action) === side && word(leg.product) === word(position.product)
        )
      : []
    if (legs.length === 0) return []
    return [
      {
        id: String(gtt.trigger_id),
        side,
        quantity: Math.max(...legs.map((leg) => Number(leg.quantity) || 0)),
        triggers: gtt.trigger_prices
          .map(Number)
          .filter((at) => at > 0)
          .sort((a, b) => a - b),
      } satisfies WaitingGtt,
    ]
  })
}

/** "Your GTT to sell 65 at ₹88.00" */
export function gttName({ side, quantity, triggers }: WaitingGtt, exchange: string): string {
  const at = triggers.map((each) => `₹${price(each, exchange)}`).join(' or ')
  return `Your GTT to ${side === 'SELL' ? 'sell' : 'buy'} ${units(quantity)}${at && ` at ${at}`}`
}

/** Read as the panel opens and when it comes back; Upstox pushes nothing for this book. */
export function useClosingGtts(
  position: Held,
  apiKey: string | null,
  sandbox: boolean
): { gtts: WaitingGtt[]; failed: boolean } {
  const { data, isError } = useQuery({
    queryKey: ['sudarshan-watch-gtts', sandbox],
    queryFn: async () => {
      const answer = await tradingApi.getGttOrderbook(apiKey ?? '', 'active')
      if (answer.status !== 'success') throw new Error('the GTT book did not answer')
      return answer.data ?? []
    },
    enabled: apiKey !== null && !forDelivery(position),
    staleTime: 15_000,
    retry: false,
  })
  return { gtts: closingGtts(data ?? [], position), failed: isError }
}
