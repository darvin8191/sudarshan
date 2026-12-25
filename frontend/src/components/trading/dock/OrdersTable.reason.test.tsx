/**
 * SUDARSHAN v0.26.0: the /trading dock's Orders list cut a refusal's reason at 220 px and kept the
 * rest under a hovering pointer. It is written whole, on lines of its own under the status.
 */
import { describe, expect, it } from 'vitest'
import { render, screen } from '@/test/test-utils'
import type { DockOrder } from './blotter'
import { OrdersTable } from './OrdersTable'

const REASON =
  'You have 10 shares of SBIN left to sell in Delivery (CNC), not 20, so nothing was sold. Sell 10 or fewer.'
const REFUSED = {
  orderid: 'R1',
  symbol: 'SBIN',
  exchange: 'NSE',
  action: 'SELL',
  quantity: 20,
  filled_quantity: 0,
  price: 0,
  trigger_price: 0,
  pricetype: 'MARKET',
  product: 'CNC',
  order_status: 'rejected',
  timestamp: '2026-12-21 11:40:02',
  rejection_reason: REASON,
} as unknown as DockOrder

describe('the dock’s Orders list', () => {
  it('writes a refusal’s reason whole and lets it wrap', () => {
    render(
      <OrdersTable
        orders={[REFUSED]}
        onPick={() => {}}
        onModify={() => {}}
        onCancel={() => {}}
        isLoading={false}
      />
    )
    const reason = screen.getByText(REASON)
    expect(reason).not.toHaveClass('truncate')
    expect(reason).toHaveClass('whitespace-normal')
    expect(reason.closest('td')).toHaveTextContent(/rejected/i)
  })
})
