/**
 * The fields of the three kinds set on a futures or option contract (M10.2 types 5 to 7): open
 * interest (a change in percent, or one of the four build-up states), an option's IV against a
 * level, and an option's delta against a level typed without its sign. Each control is 48 dp; a
 * typed level is read back as the alert service will store it (figures.ts, on the shared vectors).
 */
import { Info } from 'lucide-react'
import type { ReactNode } from 'react'
import type { PriceOp } from '@/api/marketAlerts'
import { Input } from '@/components/ui/input'
import type { Form } from './AlertForm'
import { BOX, Choices, Field, SELECT } from './fields'
import {
  BUILD_UP_MEANS,
  BUILD_UPS,
  checksFigure,
  deltaInRange,
  FIGURE_NOT_PLAIN,
  OI_BASE_WORDS,
  snap,
} from './figures'
import { OP_WORDS } from './words'

const OPS = Object.entries(OP_WORDS).map(([value, label]) => ({ value: value as PriceOp, label }))

export function OptionKinds({
  form,
  set,
  refuse,
  errorOf,
  invalid,
  inputId,
}: {
  form: Form
  set: (patch: Partial<Form>, field?: string) => void
  /** The form's own refusal of typed text, under its field. */
  refuse: (field: string, text: string) => void
  errorOf: (field: string) => ReactNode
  invalid: (field: string) => Record<string, unknown>
  inputId: (field: string) => string
}) {
  const check = (
    <Field id={inputId('op')} label="Check" after={errorOf('op')}>
      <select
        id={inputId('op')}
        value={form.op}
        onChange={(event) => set({ op: event.target.value as PriceOp }, 'op')}
        className={SELECT}
        {...invalid('op')}
      >
        {OPS.map((op) => (
          <option key={op.value} value={op.value}>
            {op.label}
          </option>
        ))}
      </select>
    </Field>
  )
  if (form.kind === 'oi') {
    return (
      <>
        <Choices
          legend="Watch"
          value={form.oiWhat}
          options={BUILD_UPS}
          onPick={(oiWhat) => set({ oiWhat }, 'what')}
          error={errorOf('what')}
        />
        {form.oiWhat === 'change' ? (
          <Choices
            legend="Way"
            value={form.oiWay}
            options={[
              { value: 'up' as const, label: 'Up' },
              { value: 'down' as const, label: 'Down' },
              { value: 'either' as const, label: 'Either way' },
            ]}
            onPick={(oiWay) => set({ oiWay }, 'direction')}
            error={errorOf('direction')}
          />
        ) : (
          <p className="-mb-2 text-sm font-medium text-[color:var(--text-secondary)]">
            {BUILD_UP_MEANS[form.oiWhat]}
          </p>
        )}
        <Field
          id={inputId('percent')}
          label="Open interest change, in %"
          after={errorOf('percent')}
        >
          <Input
            id={inputId('percent')}
            inputMode="decimal"
            autoComplete="off"
            value={form.oiPercent}
            onChange={(event) => {
              const text = event.target.value
              set({ oiPercent: text }, 'percent')
              if (text.trim() !== '' && snap('percent', text) === null)
                refuse('percent', FIGURE_NOT_PLAIN.oi_percent)
            }}
            className={BOX}
            {...invalid('percent')}
          />
        </Field>
        <p className="flex items-start gap-1.5 text-xs font-medium text-muted-foreground">
          <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
          {OI_BASE_WORDS}
        </p>
      </>
    )
  }
  const iv = form.kind === 'iv'
  const text = iv ? form.ivLevel : form.deltaLevel
  const reads = checksFigure(iv ? 'iv' : 'delta', text)
  return (
    <>
      {check}
      <Field
        id={inputId('level')}
        label={iv ? 'IV level, in %' : 'Delta level, without its sign'}
        after={
          <>
            {reads && (
              <span className="text-sm font-medium text-[color:var(--text-secondary)]">
                {reads}
              </span>
            )}
            {errorOf('level')}
          </>
        }
      >
        <Input
          id={inputId('level')}
          inputMode="decimal"
          autoComplete="off"
          value={text}
          onChange={(event) => {
            const typed = event.target.value
            set(iv ? { ivLevel: typed } : { deltaLevel: typed }, 'level')
            if (typed.trim() === '') return
            if (iv ? snap('iv', typed) === null : !deltaInRange(typed))
              refuse('level', iv ? FIGURE_NOT_PLAIN.iv_level : FIGURE_NOT_PLAIN.delta_level)
          }}
          className={BOX}
          {...invalid('level')}
        />
      </Field>
      <p className="flex items-start gap-1.5 text-xs font-medium text-muted-foreground">
        <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
        {iv
          ? 'IV is Upstox’s own figure for this option, in percent.'
          : 'From 0.05 to 0.95. A put’s -0.30 is typed 0.30.'}
      </p>
    </>
  )
}
