/**
 * The fields of a volume spike alert (M10.2 type 4): the last minutes against the session's usual
 * (a window, how many times, and an optional least volume), or the day's volume against its
 * 20-day average (how many times). Each control is 48 dp; a typed multiple goes to the alert
 * service as it will store it (volume.ts, on the shared vectors).
 */
import { Info } from 'lucide-react'
import type { ReactNode } from 'react'
import { Input } from '@/components/ui/input'
import type { Form } from './AlertForm'
import { BOX, Choices, Field, FieldError } from './fields'
import {
  DAY_WORDS,
  floorOf,
  timesInRange,
  VOLUME_NOT_PLAIN,
  VOLUME_WAYS,
  VOLUME_WINDOWS,
  WAY_DEFAULTS,
  warmUpWords,
} from './volume'

export function VolumeKind({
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
  const day = form.volWay === 'day'
  const times = day ? form.volDayTimes : form.volTimes
  // The form holds one refusal at a time; each of these two fields is also marked by what it
  // holds, so a second bad field is not left unmarked until Save (v0.22.0 phone review L2).
  const bad: Record<string, string | null> = {
    times: times.trim() !== '' && !timesInRange(times) ? VOLUME_NOT_PLAIN.times : null,
    floor: !day && floorOf(form.volFloor) === null ? VOLUME_NOT_PLAIN.floor : null,
  }
  const own = (field: string) => `${inputId(field)}-own`
  const errorAt = (field: string) =>
    errorOf(field) ?? (bad[field] ? <FieldError id={own(field)} text={bad[field]} /> : null)
  const markAt = (field: string) => ({
    ...(bad[field] ? { 'aria-invalid': true, 'aria-describedby': own(field) } : {}),
    ...invalid(field),
  })
  return (
    <>
      <Choices
        legend="Compare"
        value={form.volWay}
        options={VOLUME_WAYS}
        onPick={(volWay) => {
          // each way brings how often it fires: every time with a wait, or once a day
          if (volWay !== form.volWay) set({ volWay, candle: 'day', ...WAY_DEFAULTS[volWay] }, 'way')
        }}
        error={errorOf('way')}
      />
      {!day && (
        <Choices
          legend="Window"
          value={form.volWindow}
          options={VOLUME_WINDOWS}
          onPick={(volWindow) => set({ volWindow }, 'window')}
          error={errorOf('window')}
        />
      )}
      <Field
        id={inputId('times')}
        label={day ? 'Times the 20-day average' : 'Times the usual volume'}
        after={errorAt('times')}
      >
        <Input
          id={inputId('times')}
          inputMode="decimal"
          autoComplete="off"
          value={times}
          onChange={(event) => {
            const text = event.target.value
            set(day ? { volDayTimes: text } : { volTimes: text }, 'times')
            if (text.trim() !== '' && !timesInRange(text)) refuse('times', VOLUME_NOT_PLAIN.times)
          }}
          className={BOX}
          {...markAt('times')}
        />
      </Field>
      {!day && (
        <Field
          id={inputId('floor')}
          label="At least this volume (optional)"
          after={errorAt('floor')}
        >
          <Input
            id={inputId('floor')}
            inputMode="numeric"
            autoComplete="off"
            placeholder="No least volume"
            value={form.volFloor}
            onChange={(event) => {
              const text = event.target.value
              set({ volFloor: text }, 'floor')
              if (floorOf(text) === null) refuse('floor', VOLUME_NOT_PLAIN.floor)
            }}
            className={BOX}
            {...markAt('floor')}
          />
        </Field>
      )}
      <p className="flex items-start gap-1.5 text-xs font-medium text-muted-foreground">
        <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
        {day ? DAY_WORDS : warmUpWords(form.volWindow)}
      </p>
    </>
  )
}
