import { type ChangeEvent, type ComponentProps, useState } from 'react'
import { Input } from '@/components/ui/input'

/** What a box does beside holding its number. */
interface Ways {
  /** What the form does when the box is left (a price goes onto its tick). */
  leave?: () => unknown
  /** Which filling-in of the form this is: a text typed into the last one is gone in the next. */
  form?: unknown
  /** 0 is a size like any other here (no position): an emptied box shows it once it is left. */
  zero?: boolean
}

/**
 * M5.11 E35 (v0.29.2): a number box that keeps the text typed into it.
 *
 * An order's boxes hold numbers, and drew each number back at every key, so a text that is not a
 * number yet was replaced before the next one. The ticket's price box, erased with backspace, held
 * the last price again: 5 typed after it read 189.055 and stood for an order at 189.05. A quantity
 * box put its 1 back, so 25 became 125; and in Shares on a contract, 130 became 6,500. A box that
 * takes a minus lost it: -65 became 65, the other side of the market.
 *
 * The box shows the text while the form still holds the number that text came to. Once the box is
 * left, or anything else changes the number (a step, a size filled in, another symbol), it shows
 * the number. An emptied box whose form holds 0 stays empty: only the trader fills it, and what
 * sends an order takes that 0 for no size and no price.
 */
export function useTypedNumber(
  /** The number the form holds. */
  value: number,
  /** Takes the text and answers with the number the form holds for it from now. */
  take: (text: string) => number,
  { leave, form, zero = false }: Ways = {}
): Pick<ComponentProps<'input'>, 'value' | 'onChange' | 'onBlur'> {
  const [typed, setTyped] = useState<{ text: string; value: number; form: unknown } | null>(null)
  const stands = typed !== null && Object.is(typed.value, value) && Object.is(typed.form, form)
  return {
    value: stands ? typed.text : value,
    onChange: (event: ChangeEvent<HTMLInputElement>) => {
      const text = event.target.value
      setTyped({ text, value: take(text), form })
    },
    onBlur: () => {
      setTyped((now) => (now?.text === '' && now.value === 0 && !zero ? now : null))
      leave?.()
    },
  }
}

/** The whole number a size box holds for a text: 0 for an emptied one, which sends nothing. */
export function wholeSize(text: string): number {
  return Math.max(0, Math.floor(Number(text) || 0))
}

/** `take` for a count that is never 0 (minutes, candles); an emptied box holds `empty`. */
export function atLeastOne(put: (count: number) => void, empty = 1): (text: string) => number {
  return (text) => {
    const count = wholeSize(text) || empty
    put(count)
    return count
  }
}

/** The app's own number box with `useTypedNumber` in it, for a box in a list or under a condition. */
export function TypedNumberInput({
  value,
  take,
  zero,
  ...box
}: Omit<ComponentProps<typeof Input>, 'value' | 'onChange' | 'onBlur' | 'type'> & {
  value: number
  take: (text: string) => number
  zero?: boolean
}) {
  const typed = useTypedNumber(value, take, { zero })
  return <Input {...box} type="number" {...typed} />
}
