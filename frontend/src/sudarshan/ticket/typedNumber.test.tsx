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
import { atLeastOne, TypedNumberInput, useTypedNumber, wholeSize } from './typedNumber'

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

  it('goes no lower than one tick by its minus, and never from there to the last price', async () => {
    render(<PlaceOrderDialog {...call} price={0.1} />)
    const minus = screen.getByRole('button', { name: 'Lower the price by one tick' })
    for (const _tap of [1, 2, 3]) await userEvent.click(minus)
    expect(box('Price')).toHaveValue(0.05)
    expect(line()).toHaveTextContent('LIMIT 0.05')
  })

  it('says 0 for a price under half a tick, and a step goes on from there', async () => {
    render(<PlaceOrderDialog {...call} />)
    await erase(box('Price'))
    await userEvent.keyboard('0.02')
    await userEvent.tab()
    expect(box('Price')).toHaveValue(0)
    expect(line()).toHaveTextContent('LIMIT 0.00')
    expect(placeButton()).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Raise the price by one tick' }))
    expect(box('Price')).toHaveValue(0.05)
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

  it('shows no text of the ticket before it, which stood for another number', async () => {
    const view = render(<PlaceOrderDialog {...call} />)
    await userEvent.click(screen.getByRole('button', { name: 'Shares' }))
    await erase(box('Quantity'))
    await userEvent.keyboard('10')
    expect(line()).toHaveTextContent('BUY 65 (1 lot)')
    // Closed with the box still in use (Esc, or the phone's back key), then opened for another one.
    view.rerender(<PlaceOrderDialog {...call} open={false} />)
    view.rerender(<PlaceOrderDialog {...call} symbol="NIFTY05JAN2725400CE" />)
    await userEvent.click(screen.getByRole('button', { name: 'Shares' }))
    expect(box('Quantity')).toHaveValue(65)
    expect(line()).toHaveTextContent('BUY 65 (1 lot)')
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
  function Count({
    take,
    zero,
  }: {
    take: (put: (n: number) => void) => (text: string) => number
    zero?: boolean
  }) {
    const [count, setCount] = useState(5)
    return (
      <>
        <TypedNumberInput aria-label="Count" value={count} zero={zero} take={take(setCount)} />
        <output>{count}</output>
      </>
    )
  }
  const size = (put: (n: number) => void) => (text: string) => {
    const next = wholeSize(text)
    put(next)
    return next
  }

  it('an emptied size box is no size, and stays empty once it is left', async () => {
    render(<Count take={size} />)
    await erase(box('Count'))
    await userEvent.tab()
    expect(box('Count').value).toBe('')
    expect(screen.getByRole('status')).toHaveTextContent('0')
    await userEvent.click(box('Count'))
    await userEvent.keyboard('0')
    await userEvent.tab()
    expect(box('Count')).toHaveValue(0)
  })

  it('shows the 0 it holds where 0 is a size too', async () => {
    render(<Count take={size} zero />)
    await erase(box('Count'))
    expect(box('Count').value).toBe('')
    await userEvent.tab()
    expect(box('Count')).toHaveValue(0)
  })

  it('a count that is never 0 holds its own number while its box is empty, and shows it then', async () => {
    render(<Count take={(put) => atLeastOne(put, 30)} />)
    await erase(box('Count'))
    expect(box('Count').value).toBe('')
    expect(screen.getByRole('status')).toHaveTextContent('30')
    await userEvent.tab()
    expect(box('Count')).toHaveValue(30)
    await erase(box('Count'))
    await userEvent.keyboard('5')
    expect(screen.getByRole('status')).toHaveTextContent('5')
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

  it('reads a size as a whole number, never below nothing', () => {
    expect(['', '0', '-3', '1.9', '25', 'x'].map(wholeSize)).toEqual([0, 0, 0, 1, 25, 0])
  })
})
