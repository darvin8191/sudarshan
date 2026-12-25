import { act, renderHook } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { type FormOrder, movedWords, useFollowOrder } from './followOrder'

const STOP = { orderid: 'S1', quantity: 65, price: 87.1, trigger_price: 88, pricetype: 'SL' }
const CHANGED = { ...STOP, price: 89, trigger_price: 90 }
const blank = { quantity: 0, price: 0, trigger_price: 0 }

/** A form as the two wide ones keep it: filled from the order when it opens. */
function open(opened: FormOrder | null, inBook: FormOrder | null) {
  return renderHook(
    (props: { opened: FormOrder | null; inBook: FormOrder | null }) => {
      const [form, setForm] = useState(
        opened ? { quantity: 65, price: 87.1, trigger_price: 88 } : blank
      )
      const moved = useFollowOrder(props.opened, props.inBook, setForm)
      return { form, setForm, moved }
    },
    { initialProps: { opened, inBook } }
  )
}

describe('a Modify form whose order changes while it is open', () => {
  it('takes the new figures in the boxes not typed in, keeps the typed one, and knows it moved', () => {
    const { result, rerender } = open(STOP, STOP)
    expect(result.current.moved).toBe(false)
    act(() => result.current.setForm((form) => ({ ...form, trigger_price: 88.5 })))
    rerender({ opened: STOP, inBook: CHANGED })
    expect(result.current.form).toEqual({ quantity: 65, price: 89, trigger_price: 88.5 })
    expect(result.current.moved).toBe(true)
    // Changed once more: the box followed before follows again, the typed one still does not.
    rerender({ opened: STOP, inBook: { ...CHANGED, price: 91, quantity: 130 } })
    expect(result.current.form).toEqual({ quantity: 130, price: 91, trigger_price: 88.5 })
  })

  it('changes nothing for the same figures in another object, or an order gone from the book', () => {
    const { result, rerender } = open(STOP, STOP)
    const before = result.current.form
    rerender({ opened: STOP, inBook: { ...STOP, quantity: '65' } })
    rerender({ opened: STOP, inBook: null })
    expect(result.current.form).toBe(before)
    expect(result.current.moved).toBe(false)
  })

  it('starts again with the next order it opens on', () => {
    const { result, rerender } = open(STOP, CHANGED)
    const other = { ...STOP, orderid: 'S2', quantity: 130 }
    rerender({ opened: null, inBook: null })
    act(() => result.current.setForm(() => ({ quantity: 130, price: 87.1, trigger_price: 88 })))
    rerender({ opened: other, inBook: other })
    expect(result.current.form).toEqual({ quantity: 130, price: 87.1, trigger_price: 88 })
    expect(result.current.moved).toBe(false)
  })
})

describe('what the form says', () => {
  it('names only the figures the order has', () => {
    const lead = 'This order changed while this was open. It is now '
    const last = '. Check the boxes before you send.'
    expect(movedWords(CHANGED, 2)).toBe(`${lead}65 at 89.00, trigger 90.00${last}`)
    expect(movedWords({ ...CHANGED, pricetype: 'LIMIT' }, 2)).toBe(`${lead}65 at 89.00${last}`)
    expect(movedWords({ ...CHANGED, pricetype: 'SL-M', quantity: 1950 }, 2)).toBe(
      `${lead}1,950, trigger 90.00${last}`
    )
  })
})
