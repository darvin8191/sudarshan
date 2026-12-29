import { type ChangeEvent, type ComponentProps, useState } from 'react'
import { Input } from '@/components/ui/input'

/**
 * M5.11 E35 (v0.29.2): a number box that keeps the text typed into it.
 *
 * An order's boxes hold numbers, and drew each number back at every key, so a text that is not a
 * number yet was replaced before the next one. The ticket's price box, erased with backspace, held
 * the last price again: 5 typed after it read 189.055 and stood for an order at 189.05. A quantity
 * box put its 1 back, so 25 became 125; and in Shares on a contract, 130 became 6,500.
 *
 * The box shows the text while the form still holds the number that text came to. Once the box is
 * left, or anything else changes the number (a step, a size filled in, another symbol), it shows
 * the number. An emptied box whose form holds 0 stays empty: only the trader fills it.
 */
export function useTypedNumber(
  /** The number the form holds. */
  value: number,
  /** Takes the text and answers with the number the form holds for it from now. */
  take: (text: string) => number,
  /** What the form does when the box is left (a price goes onto its tick). */
  leave?: () => unknown
): Pick<ComponentProps<'input'>, 'value' | 'onChange' | 'onBlur'> {
  const [typed, setTyped] = useState<{ text: string; value: number } | null>(null)
  return {
    value: typed !== null && Object.is(typed.value, value) ? typed.text : value,
    onChange: (event: ChangeEvent<HTMLInputElement>) => {
      const text = event.target.value
      setTyped({ text, value: take(text) })
    },
    onBlur: () => {
      setTyped((now) => (now?.value === 0 ? { text: '', value: 0 } : null))
      leave?.()
    },
  }
}

/** The whole number a size box holds for a text, never below one: an emptied box holds one. */
export function atLeastOne(text: string): number {
  return Math.max(1, Math.floor(Number(text) || 1))
}

/** The app's own number box with `useTypedNumber` in it, for a box in a list or under a condition. */
export function TypedNumberInput({
  value,
  take,
  ...box
}: Omit<ComponentProps<typeof Input>, 'value' | 'onChange' | 'onBlur' | 'type'> & {
  value: number
  take: (text: string) => number
}) {
  const typed = useTypedNumber(value, take)
  return <Input {...box} type="number" {...typed} />
}
