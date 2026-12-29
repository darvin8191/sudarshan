/**
 * SUDARSHAN E35 (v0.29.2): the chart's quantity box can be emptied, to type another number. Empty it
 * is no size: a click on Buy or Sell, or in the right-click menu, says so and sends nothing, with
 * One-Click on or off. It stood for one lot.
 */
import { describe, expect, it, vi } from 'vitest'
import { TradingTerminal } from './terminal'

const CALL = {
  symbol: 'NIFTY05JAN2725300CE',
  exchange: 'NFO',
  lots: true,
  lotsize: 65,
  freezeQty: 1800,
}

/** The order path of a pane with this quantity typed; no chart is built. */
function pane(quantity: number, armed: boolean) {
  const place = vi.fn(async (_order: { qty: number }) => ({ orderId: '1' }))
  const ticket = vi.fn()
  const toast = vi.fn()
  const chip = vi.fn()
  const terminal = Object.assign(Object.create(TradingTerminal.prototype), {
    sym: CALL,
    trade: { place },
    cb: { onOrderTicket: ticket },
    tradeBtns: { setQty: chip },
    armed,
    product: 'MIS',
    lastLtp: 100,
    lastFireAt: 0,
    toast,
    refuseWhileReplaying: () => false,
    tradeMode: () => 'analyzer',
    pollBook: () => {},
  }) as TradingTerminal
  terminal.setQty(quantity)
  const press = () =>
    (
      terminal as unknown as Record<'placeFromMenu', (side: string, type: string) => Promise<void>>
    ).placeFromMenu('BUY', 'MARKET')
  return { place, ticket, toast, chip, press }
}

describe('the chart with an empty quantity box', () => {
  it.each([
    [0, true],
    [0, false],
    [Number.NaN, true],
  ])('sends nothing and says why (%d, One-Click %s)', async (quantity, armed) => {
    const { place, ticket, toast, chip, press } = pane(quantity, armed)
    expect(chip).toHaveBeenCalledWith('0L')
    await press()
    expect(place).not.toHaveBeenCalled()
    expect(ticket).not.toHaveBeenCalled()
    expect(toast).toHaveBeenCalledWith(
      'Nothing was sent: the quantity box is empty. Type a quantity.',
      'err'
    )
  })

  it('sends the number typed next', async () => {
    const { place, chip, press } = pane(2, true)
    expect(chip).toHaveBeenCalledWith('2L')
    await press()
    expect(place).toHaveBeenCalledTimes(1)
    expect(place.mock.calls[0][0]).toMatchObject({ qty: 130 })
  })
})
