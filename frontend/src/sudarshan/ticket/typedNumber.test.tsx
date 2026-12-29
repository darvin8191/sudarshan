/**
 * M5.11 E35 (v0.29.2): an order's number boxes can be emptied, and hold what was typed.
 *
 * Found by the owner on his phone, 29 Dec 2026: the ticket's price, erased with backspace, held the
 * last price again as its last digit went, and 5 typed next stood for an order at 189.05. The same
 * boxes made 125 of 25 shares and 6,500 of 130 units. Typed here key by key, as on the phone.
 */
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { render, screen, userEvent, waitFor } from '@/test/test-utils'
import { atLeastOne, TypedNumberInput, useTypedNumber } from './typedNumber'

const quote = { ltp: 189.05 }
vi.mock('@/stores/authStore', () => ({ useAuthStore: () => ({ apiKey: 'test-api-key' }) }))
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    data: { ltp: quote.ltp, close: 199, change: 1, changePercent: 1 },
    isLive: true,
    isConnected: true,
    isLoading: false,
  }),
}))

const place = vi.fn(async (_order: { price?: number; quantity: number }) => ({ orderId: '1' }))
const call = {
  open: true,
  onOpenChange: () => {},
  symbol: 'NIFTY05JAN2725300CE',
  exchange: 'NFO',
  action: 'BUY' as const,
  quantity: 65,
  lotSize: 65,
  tickSize: 0.05,
  product: 'NRML' as const,
  priceType: 'LIMIT' as const,
  place,
}
const share = { ...call, symbol: 'NIFTYBEES', exchange: 'NSE', lotSize: 1, quantity: 1 }

const box = (label: string) => screen.getByLabelText<HTMLInputElement>(label)
const line = () => screen.getByTestId('ticket-summary')
const placeButton = () => screen.getByRole('button', { name: 'Place BUY Order' })
async function erase(input: HTMLInputElement) {
  await userEvent.click(input)
  for (let left = input.value.length; left > 0; left--) await userEvent.keyboard('{Backspace}')
}

beforeEach(() => {
  quote.ltp = 189.05
  place.mockClear()
})

describe('the ticket’s price box', () => {
  it('stays empty once it is erased, through a tick, and sends the price typed after', async () => {
    const view = render(<PlaceOrderDialog {...call} />)
    expect(box('Price')).toHaveValue(189.05)
    await erase(box('Price'))
    expect(box('Price').value).toBe('')
    expect(placeButton()).toBeDisabled()

    quote.ltp = 191.4
    view.rerender(<PlaceOrderDialog {...call} />)
    expect(box('Price').value).toBe('')

    await userEvent.keyboard('5')
    expect(box('Price').value).toBe('5')
    expect(line()).toHaveTextContent('LIMIT 5.00')
    await userEvent.click(placeButton())
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1))
    expect(place.mock.calls[0][0]).toMatchObject({ price: 5, quantity: 65 })
  })

  it('takes a price under a rupee, typed from an empty box', async () => {
    render(<PlaceOrderDialog {...call} />)
    await erase(box('Price'))
    await userEvent.keyboard('0')
    expect(box('Price').value).toBe('0')
    expect(placeButton()).toBeDisabled()
    await userEvent.keyboard('.55')
    expect(box('Price').value).toBe('0.55')
    expect(line()).toHaveTextContent('LIMIT 0.55')
  })

  it('stays empty when it is left, and a step starts from the last price', async () => {
    render(<PlaceOrderDialog {...call} />)
    await erase(box('Price'))
    await userEvent.tab()
    expect(box('Price').value).toBe('')
    expect(placeButton()).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Raise the price by one tick' }))
    expect(box('Price')).toHaveValue(189.1)
    expect(line()).toHaveTextContent('LIMIT 189.10')
  })

  it('is not filled again by a step or a tick that brings it to nothing', async () => {
    render(<PlaceOrderDialog {...call} price={0.05} />)
    await userEvent.click(screen.getByRole('button', { name: 'Lower the price by one tick' }))
    expect(line()).toHaveTextContent('LIMIT 0.00')
    expect(placeButton()).toBeDisabled()
    await erase(box('Price'))
    await userEvent.keyboard('0.02')
    await userEvent.tab()
    expect(line()).toHaveTextContent('LIMIT 0.00')
    expect(placeButton()).toBeDisabled()
  })

  it('takes the last price again for another price type, and when the ticket opens anew', async () => {
    const view = render(<PlaceOrderDialog {...call} />)
    const pick = async (name: string) => {
      await userEvent.click(screen.getByRole('combobox', { name: 'Price Type' }))
      await userEvent.click(await screen.findByRole('option', { name }))
    }
    await erase(box('Price'))
    await pick('Market')
    await pick('Limit')
    expect(box('Price')).toHaveValue(189.05)

    await erase(box('Price'))
    view.rerender(<PlaceOrderDialog {...call} open={false} />)
    view.rerender(<PlaceOrderDialog {...call} />)
    expect(box('Price')).toHaveValue(189.05)
  })

  it('goes onto its tick when it is left, as before', async () => {
    render(<PlaceOrderDialog {...call} />)
    await erase(box('Price'))
    await userEvent.keyboard('187.33')
    expect(box('Price').value).toBe('187.33')
    await userEvent.tab()
    expect(box('Price')).toHaveValue(187.35)
  })
})

describe('the ticket’s quantity and trigger boxes', () => {
  it('buys 25 shares when 1 is erased and 25 typed, not 125', async () => {
    render(<PlaceOrderDialog {...share} product="CNC" />)
    await erase(box('Quantity'))
    expect(box('Quantity').value).toBe('')
    expect(placeButton()).toBeDisabled()
    await userEvent.keyboard('25')
    expect(line()).toHaveTextContent('BUY 25 NIFTYBEES')
    await userEvent.click(placeButton())
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1))
    expect(place.mock.calls[0][0]).toMatchObject({ quantity: 25 })
  })

  it('buys 130 units of a contract typed in Shares, not 6,500', async () => {
    render(<PlaceOrderDialog {...call} />)
    await userEvent.click(screen.getByRole('button', { name: 'Shares' }))
    await userEvent.tripleClick(box('Quantity'))
    await userEvent.keyboard('130')
    expect(box('Quantity').value).toBe('130')
    expect(line()).toHaveTextContent('BUY 130 (2 lots)')
    await userEvent.click(placeButton())
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1))
    expect(place.mock.calls[0][0]).toMatchObject({ quantity: 130 })
  })

  it('shows the whole lots a number typed in Shares comes to, once the box is left', async () => {
    render(<PlaceOrderDialog {...call} />)
    await userEvent.click(screen.getByRole('button', { name: 'Shares' }))
    await erase(box('Quantity'))
    expect(placeButton()).toBeDisabled()
    await userEvent.keyboard('70')
    expect(box('Quantity').value).toBe('70')
    expect(line()).toHaveTextContent('BUY 65 (1 lot)')
    await userEvent.tab()
    expect(box('Quantity')).toHaveValue(65)
  })

  it('can empty Lots and type another number, and a step shows in the box at once', async () => {
    render(<PlaceOrderDialog {...call} />)
    await erase(box('Quantity'))
    expect(box('Quantity').value).toBe('')
    expect(placeButton()).toBeDisabled()
    await userEvent.keyboard('12')
    expect(line()).toHaveTextContent('BUY 780 (12 lots)')
    await userEvent.click(screen.getByRole('button', { name: 'Raise the quantity by one lot' }))
    expect(box('Quantity')).toHaveValue(13)
  })

  it('can empty the trigger and type another', async () => {
    render(<PlaceOrderDialog {...call} priceType="SL" price={12} triggerPrice={9} />)
    await erase(box('Trigger Price'))
    expect(box('Trigger Price').value).toBe('')
    expect(placeButton()).toBeDisabled()
    await userEvent.keyboard('7.5')
    expect(line()).toHaveTextContent('trigger 7.50')
  })
})

describe('useTypedNumber', () => {
  it('holds a size of one while a list’s box is empty, and shows it once the box is left', async () => {
    const held: number[] = []
    function Row() {
      const [lots, setLots] = useState(1)
      return (
        <TypedNumberInput
          aria-label="Lots"
          value={lots}
          take={(text) => {
            const next = atLeastOne(text)
            held.push(next)
            setLots(next)
            return next
          }}
        />
      )
    }
    render(<Row />)
    await erase(box('Lots'))
    expect(box('Lots').value).toBe('')
    expect(held).toEqual([1])
    await userEvent.tab()
    expect(box('Lots')).toHaveValue(1)
    await erase(box('Lots'))
    await userEvent.keyboard('25')
    expect(held.at(-1)).toBe(25)
    expect(box('Lots').value).toBe('25')
  })

  it('shows a number changed by anything else, whatever was typed', async () => {
    function Form() {
      const [value, setValue] = useState(1)
      const typed = useTypedNumber(value, (text) => {
        setValue(Number(text))
        return Number(text)
      })
      return (
        <>
          <input aria-label="Size" type="number" {...typed} />
          <button type="button" onClick={() => setValue(40)}>
            Fill
          </button>
        </>
      )
    }
    render(<Form />)
    await erase(box('Size'))
    await userEvent.keyboard('7')
    await userEvent.click(screen.getByRole('button', { name: 'Fill' }))
    expect(box('Size')).toHaveValue(40)
  })

  it('reads a size as a whole number, never below one', () => {
    expect(['', '0', '-3', '1.9', '25', 'x'].map(atLeastOne)).toEqual([1, 1, 1, 1, 25, 1])
  })
})
