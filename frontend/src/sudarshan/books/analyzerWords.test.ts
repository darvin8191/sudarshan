import { describe, expect, it } from 'vitest'
import { cancelledOrder } from './analyzerWords'

const PLACED = {
  symbol: 'NIFTY29DEC2625900CE',
  quantity: 65,
  response_data: { status: 'success', orderid: '26122100000042' },
}
const CANCEL = { orderid: '26122100000042', response_data: { orderid: '26122100000042' } }

describe('what a cancel in the analyzer log was for', () => {
  it('is the order it cancelled, as the order’s own row says it', () => {
    expect(cancelledOrder(CANCEL, [CANCEL, PLACED])).toBe('NIFTY29DEC2625900CE (65)')
    expect(cancelledOrder(CANCEL, [{ ...PLACED, quantity: undefined }])).toBe('NIFTY29DEC2625900CE')
  })

  it('is its number alone when the log no longer has the order, never "OrderID:"', () => {
    expect(cancelledOrder(CANCEL, [CANCEL])).toBe('Order 26122100000042')
    expect(cancelledOrder({ orderid: 'Unknown' }, [PLACED])).toBe('One order')
    expect(cancelledOrder({}, [PLACED])).toBe('One order')
  })
})
