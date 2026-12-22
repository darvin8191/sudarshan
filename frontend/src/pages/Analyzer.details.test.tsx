/**
 * The analyzer's request log on /analyzer (v0.26.0): a cancel's row read "OrderID: 26122100000042",
 * a code word and a number, beside rows that name their contract.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))

import { render, screen } from '@/test/test-utils'
import Analyzer from './Analyzer'

const CALL = 'NIFTY29DEC2625900CE'
const ID = '26122100000042'
const analysis = { issues: false, error: '', error_type: '', warnings: [] }
const PLACED = {
  timestamp: '2026-12-21 11:40:02',
  api_type: 'placeorder',
  source: 'Watchlist',
  symbol: CALL,
  quantity: 65,
  exchange: 'NFO',
  action: 'BUY',
  request_data: {},
  response_data: { status: 'success', orderid: ID, mode: 'analyze' },
  analysis,
}
const cancelOf = (orderid: string) => ({
  timestamp: '2026-12-21 11:41:10',
  api_type: 'cancelorder',
  source: 'Order Book',
  orderid,
  request_data: { orderid },
  response_data: { status: 'success', orderid, mode: 'analyze' },
  analysis,
})

function logged(requests: unknown[]) {
  const stats = { total_requests: requests.length, issues: { total: 0 }, symbols: [], sources: [] }
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () => new Response(JSON.stringify({ status: 'success', data: { requests, stats } }))
    )
  )
}

beforeEach(() => {
  logged([])
})
afterEach(() => {
  vi.unstubAllGlobals()
})

describe('a cancel in the analyzer log', () => {
  it('says which order it cancelled, as the order’s own row does', async () => {
    logged([cancelOf(ID), PLACED])
    render(<Analyzer />)
    const row = (await screen.findByText('cancelorder')).closest('tr') as HTMLElement
    expect(row).toHaveTextContent(`${CALL} (65)`)
    expect(document.body).not.toHaveTextContent('OrderID')
  })

  it('keeps the number of an order the log no longer has, in plain words', async () => {
    logged([cancelOf('26121800000007')])
    render(<Analyzer />)
    const row = (await screen.findByText('cancelorder')).closest('tr') as HTMLElement
    expect(row).toHaveTextContent('Order 26121800000007')
    expect(document.body).not.toHaveTextContent('OrderID')
  })
})
