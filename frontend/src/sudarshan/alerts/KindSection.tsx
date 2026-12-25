/**
 * The parts one symbol's form and a list's share (M10.3, M8.14): the fields of each kind that is
 * set on both, and how often it fires with its candle and its wait. Price and Time are one
 * symbol's only, and stay in AlertForm.tsx.
 */
import { Info } from 'lucide-react'
import type { ReactNode } from 'react'
import { Input } from '@/components/ui/input'
import { BOX, CANDLES, Choices, Field, FREQUENCIES, SELECT, WAITS, waitWords } from './fields'
import { FIGURE_KINDS, FIGURE_NOT_FOR } from './figures'
import { type Form, hasCandle, onceADay, TIME_FREQUENCIES } from './form'
import { KIND_FIELDS } from './KindFields'
import { isOwnKind, partOf } from './kinds'
import { OptionKinds } from './OptionKinds'
import { VolumeKind } from './VolumeKind'
import { NOT_FOR, NOT_PLAIN, plainNumber } from './words'

export interface FormParts {
  form: Form
  /** Change the form; a refusal of `field` clears with it. */
  set: (patch: Partial<Form>, field?: string) => void
  /** Change the current kind's own fields (kinds.ts). */
  setOwn: (patch: object, field?: string) => void
  /** The form's own refusal of typed text, under its field. */
  refuse: (field: string, text: string) => void
  errorOf: (field: string) => ReactNode
  invalid: (field: string) => Record<string, unknown>
  inputId: (field: string) => string
  /** For a kind that picks its instrument itself: how, and whether the alert is set already. */
  pickInstrument?: (symbol: string, exchange: string) => void
  /** The instrument's last price; a list's form has none. */
  price?: number | null
  editing?: boolean
}

export function KindSection({
  form,
  set,
  setOwn,
  refuse,
  errorOf,
  invalid,
  inputId,
  pickInstrument,
  price,
  editing,
}: FormParts) {
  const part = partOf(form.kind)
  const OwnKindFields = isOwnKind(form.kind) ? KIND_FIELDS[form.kind] : null
  return (
    <>
      {form.kind === 'move' && (
        <>
          <Choices
            legend="Way"
            value={form.move}
            options={[
              { value: 'up' as const, label: 'Up' },
              { value: 'down' as const, label: 'Down' },
              { value: 'either' as const, label: 'Either way' },
            ]}
            onPick={(move) => set({ move }, 'direction')}
            error={errorOf('direction')}
          />
          <Field id={inputId('percent')} label="Move, in %" after={errorOf('percent')}>
            <Input
              id={inputId('percent')}
              inputMode="decimal"
              autoComplete="off"
              value={form.percent}
              onChange={(event) => {
                set({ percent: event.target.value }, 'percent')
                if (!plainNumber(event.target.value)) refuse('percent', NOT_PLAIN.percent)
              }}
              className={BOX}
              {...invalid('percent')}
            />
          </Field>
          <Choices
            legend="From"
            value={form.base}
            options={[
              { value: 'close' as const, label: 'Previous close' },
              { value: 'open' as const, label: 'Today’s open' },
            ]}
            onPick={(base) => set({ base }, 'base')}
            error={errorOf('base')}
          />
        </>
      )}

      {form.kind === 'day_break' && (
        <>
          <Choices
            legend="Breaks"
            value={form.side}
            options={[
              { value: 'high' as const, label: 'Day high' },
              { value: 'low' as const, label: 'Day low' },
            ]}
            onPick={(side) => set({ side }, 'side')}
            error={errorOf('side')}
          />
          <Field id={inputId('after')} label="From" after={errorOf('after')}>
            <Input
              id={inputId('after')}
              type="time"
              value={form.after}
              onChange={(event) => set({ after: event.target.value }, 'after')}
              className={BOX}
              {...invalid('after')}
            />
          </Field>
        </>
      )}

      {FIGURE_KINDS.has(form.kind) && (
        <OptionKinds
          form={form}
          set={set}
          refuse={refuse}
          errorOf={errorOf}
          invalid={invalid}
          inputId={inputId}
        />
      )}

      {form.kind === 'volume' && (
        <VolumeKind
          form={form}
          set={set}
          refuse={refuse}
          errorOf={errorOf}
          invalid={invalid}
          inputId={inputId}
        />
      )}

      {form.kind === 'vwap' && (
        <Choices
          legend="Crosses VWAP"
          value={form.vwap}
          options={[
            { value: 'above' as const, label: 'Above' },
            { value: 'below' as const, label: 'Below' },
            { value: 'either' as const, label: 'Either way' },
          ]}
          onPick={(vwap) => set({ vwap }, 'direction')}
          error={errorOf('direction')}
        />
      )}

      {part && OwnKindFields && (
        <OwnKindFields
          key={form.kind}
          own={form.own[form.kind]}
          set={setOwn}
          errorOf={errorOf}
          invalid={invalid}
          inputId={inputId}
          instrument={form.instrument}
          pickInstrument={pickInstrument}
          price={price}
          editing={editing}
        />
      )}
      {part?.candles && (
        <Choices
          legend="Candle"
          value={form.candle}
          options={part.candles}
          onPick={(candle) => set({ candle }, 'candle')}
          error={errorOf('candle')}
        />
      )}
      {part?.note && (
        <p className="-mt-1 flex items-start gap-1.5 text-xs font-medium text-muted-foreground">
          <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
          {part.note(form.own[form.kind], form.candle)}
        </p>
      )}
    </>
  )
}

/** Why 'At candle close' is off for the kind, in the service's words. */
function noClose(form: Form): string | undefined {
  const part = partOf(form.kind)
  if (part) return part.noClose
  if (form.kind === 'day_break') return NOT_FOR.breakAtClose
  if (FIGURE_KINDS.has(form.kind) || form.kind === 'volume') return FIGURE_NOT_FOR.close
  return form.kind === 'price' && form.source !== 'ltp' ? NOT_FOR.quoteAtClose : undefined
}

export function HowOften({
  form,
  set,
  errorOf,
  invalid,
  inputId,
}: Omit<FormParts, 'setOwn' | 'refuse'>) {
  const part = partOf(form.kind)
  const waits = WAITS.includes(form.cooldown)
    ? WAITS
    : [...WAITS, form.cooldown].sort((a, b) => a - b)
  return (
    <>
      <Choices
        legend="How often"
        value={form.frequency}
        options={
          onceADay(form)
            ? TIME_FREQUENCIES
            : (part?.frequencies ?? FREQUENCIES).map((each) => ({
                ...each,
                off: each.value === 'at_close' ? noClose(form) : undefined,
              }))
        }
        onPick={(frequency) => set({ frequency }, 'frequency')}
        error={errorOf('frequency')}
      />
      {!onceADay(form) && !part?.candles && hasCandle(form) && (
        <Choices
          legend="Candle"
          value={form.candle}
          options={CANDLES}
          onPick={(candle) => set({ candle }, 'candle')}
          error={errorOf('candle')}
        />
      )}

      {!onceADay(form) && (
        <Field id={inputId('cooldown_s')} label="Wait between alerts" after={errorOf('cooldown_s')}>
          <select
            id={inputId('cooldown_s')}
            value={form.cooldown}
            onChange={(event) => set({ cooldown: Number(event.target.value) }, 'cooldown_s')}
            className={SELECT}
            {...invalid('cooldown_s')}
          >
            {waits.map((seconds) => (
              <option key={seconds} value={seconds}>
                {waitWords(seconds)}
              </option>
            ))}
          </select>
        </Field>
      )}
    </>
  )
}
