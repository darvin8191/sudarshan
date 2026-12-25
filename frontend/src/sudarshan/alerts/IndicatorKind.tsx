/**
 * The fields of an indicator alert (M10.2 type 3): the price against an EMA, two EMAs, or the RSI
 * against a level; the way it crosses; and the typed lengths and level. A typed figure is refused
 * under its own field in the service's words (indicator.ts), but not while the owner is still on
 * the way to it. Each control is 48 dp. The candle is the form's own row, under these.
 */
import { useState } from 'react'
import { Input } from '@/components/ui/input'
import { BOX, Choices, Field, type KindFieldsProps, marksOf } from './fields'
import { type IndicatorField, type IndicatorForm, indicatorProblems, TYPED } from './indicator'

const WATCH = [
  { value: 'price_ema' as const, label: 'Price and EMA' },
  { value: 'ema_ema' as const, label: 'Two EMAs' },
  { value: 'rsi' as const, label: 'RSI' },
]
const CROSSES = {
  price_ema: 'Price crosses the EMA',
  ema_ema: 'First EMA crosses the second',
  rsi: 'RSI crosses the level',
} as const
const LABELS: Record<IndicatorForm['what'], Partial<Record<IndicatorField, string>>> = {
  price_ema: { length: 'EMA length' },
  ema_ema: { length: 'First EMA (shorter)', slow: 'Second EMA (longer)' },
  rsi: { length: 'RSI length', level: 'RSI level' },
}

export function IndicatorKind({
  own,
  set,
  errorOf,
  invalid,
  inputId,
}: KindFieldsProps<IndicatorForm>) {
  const [typing, setTyping] = useState<IndicatorField | null>(null)
  const { errorAt, markAt } = marksOf(indicatorProblems(own, typing), errorOf, invalid, inputId)
  const typed = Object.entries(TYPED[own.what]) as Array<[IndicatorField, keyof IndicatorForm]>
  return (
    <>
      <Choices
        legend="Watch"
        value={own.what}
        options={WATCH}
        onPick={(what) => set({ what }, 'what')}
        error={errorOf('what')}
      />
      <Choices
        legend={CROSSES[own.what]}
        value={own.direction}
        options={[
          { value: 'above' as const, label: 'Above' },
          { value: 'below' as const, label: 'Below' },
          { value: 'either' as const, label: 'Either way' },
        ]}
        onPick={(direction) => set({ direction }, 'direction')}
        error={errorOf('direction')}
      />
      <div className="grid grid-cols-2 gap-3 @max-[20rem]:grid-cols-1">
        {typed.map(([field, text]) => (
          <Field
            key={field}
            id={inputId(field)}
            label={LABELS[own.what][field] ?? ''}
            after={errorAt(field)}
          >
            <Input
              id={inputId(field)}
              inputMode={field === 'level' ? 'decimal' : 'numeric'}
              autoComplete="off"
              value={own[text]}
              onFocus={() => setTyping(field)}
              onBlur={() => setTyping(null)}
              onChange={(event) => set({ [text]: event.target.value }, field)}
              className={BOX}
              {...markAt(field)}
            />
          </Field>
        ))}
      </div>
    </>
  )
}
