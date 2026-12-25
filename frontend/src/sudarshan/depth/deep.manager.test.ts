/**
 * 30 levels on the tab's one price connection (M8.2): asked for beside the readers that are there,
 * and everything put back when the sheet closes, the shared cache line included.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MarketDataManager, type SymbolData } from '@/lib/MarketDataManager'

const side = (count: number) =>
  Array.from({ length: count }, (_, i) => ({ price: 100 + i, quantity: 10 + i, orders: 0 }))
const book = (count: number) => ({ buy: side(count), sell: side(count) })

interface Inside {
  socket: unknown
  connectionState: string
  handleMessage(event: MessageEvent): void
}

let manager: MarketDataManager
let sent: Array<Record<string, unknown>>

const inside = () => manager as unknown as Inside
const receive = (message: object) =>
  inside().handleMessage(new MessageEvent('message', { data: JSON.stringify(message) }))
const tick = (data: object) =>
  receive({ type: 'market_data', symbol: 'SBIN', exchange: 'NSE', mode: 3, data })
const held = () => manager.getCachedData('SBIN', 'NSE')?.data
/** A reader of 30 levels: what it is told goes into `told`. */
const heard =
  (told: number[] = []) =>
  (levels: number) =>
    void told.push(levels)
/** The proxy's answer to a subscribe of this share's book. */
const answer = (depth: number, symbol = 'SBIN') =>
  receive({
    type: 'subscribe',
    status: 'success',
    subscriptions: [{ symbol, exchange: 'NSE', status: 'success', mode: 'Depth', depth }],
  })

const ask = (extra: object = {}) => ({
  action: 'subscribe',
  symbols: [{ symbol: 'SBIN', exchange: 'NSE' }],
  mode: 'Depth',
  ...extra,
})

beforeEach(() => {
  MarketDataManager.resetInstance()
  manager = MarketDataManager.getInstance()
  sent = []
  inside().socket = {
    readyState: WebSocket.OPEN,
    send: (text: string) => sent.push(JSON.parse(text)),
    close: () => {},
  }
  inside().connectionState = 'authenticated'
})
afterEach(() => MarketDataManager.resetInstance())

describe('30 levels beside the readers that are there', () => {
  it('moves the subscription up for the first who asks and back to five with the last', () => {
    const sheet = manager.subscribe('SBIN', 'NSE', 'Depth', () => {})
    const first = manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard())
    const second = manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard())
    expect(sent).toEqual([ask(), ask({ depth: 30 })])
    first()
    expect(sent).toHaveLength(2)
    second()
    expect(sent.slice(2)).toEqual([ask({ depth: 5 })])
    sheet()
    expect(sent.slice(3)).toEqual([ask({ action: 'unsubscribe' })])
  })

  it('lets go whole when it was the only reader of the book', () => {
    manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard())()
    expect(sent).toEqual([ask({ depth: 30 }), ask({ action: 'unsubscribe' })])
  })

  it('leaves the shared line at five levels, a frame already on its way included', () => {
    const row = vi.fn<(line: SymbolData) => void>()
    manager.subscribe('SBIN', 'NSE', 'LTP', row)
    const sheet = manager.subscribe('SBIN', 'NSE', 'Depth', () => {})
    const deep = manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard())
    tick({ ltp: 812.5, prev_close: 800, depth: book(30) })
    expect(held()?.depth?.buy).toHaveLength(30)

    deep()
    expect(held()).toMatchObject({ ltp: 812.5, prev_close: 800 }) // only the book is cut
    expect(held()?.depth).toEqual(book(5))
    tick({ ltp: 812.55, depth: book(30) })
    expect(row.mock.lastCall?.[0].data).toMatchObject({ ltp: 812.55, depth: book(5) })
    sheet()
    expect(held()?.depth).toEqual(book(5))
  })

  it('tells who asked for 30 levels what the server granted, and nobody else', () => {
    const told: number[] = []
    const later: number[] = []
    manager.subscribe('SBIN', 'NSE', 'Depth', () => {})
    answer(5) // to the ordinary book
    const first = manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard(told))
    answer(5, 'TCS')
    expect(told).toEqual([])
    answer(5) // the 51st symbol, or an account Upstox gives no more
    expect(told).toEqual([5])
    const second = manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard(later))
    expect(later).toEqual([5]) // asked already: the answer stands
    answer(30)
    expect([told, later]).toEqual([
      [5, 30],
      [5, 30],
    ])
    first()
    second()
    const next: number[] = []
    manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard(next))
    expect(next).toEqual([]) // an answer to an earlier sheet is not one to this
  })

  it('asks for them again after a reconnect while the sheet is open, and not once it closed', () => {
    manager.subscribe('SBIN', 'NSE', 'Depth', () => {})
    const deep = manager.subscribe('SBIN', 'NSE', 'Depth', () => {}, heard())
    sent.length = 0
    receive({ type: 'auth', status: 'success' })
    expect(sent).toEqual([ask(), ask({ depth: 30 })])
    deep()
    sent.length = 0
    receive({ type: 'auth', status: 'success' })
    expect(sent).toEqual([ask()])
  })
})
