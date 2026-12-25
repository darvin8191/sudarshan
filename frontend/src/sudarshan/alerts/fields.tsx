/**
 * What the alert forms are built from (M10.3): a row of choices, a field with its label and its
 * refusal, and the choices every kind shares (how often, candles, waits). Each control is 48 dp.
 * The two forms (AlertForm.tsx, ListAlertForm.tsx) and every kind's own fields take them from here.
 */
import { AlertTriangle, Info } from 'lucide-react'
import { type ReactNode, useEffect, useRef } from 'react'
import type { Candle, Frequency } from '@/api/marketAlerts'
import { cn } from '@/lib/utils'

export const FREQUENCIES: Array<{ value: Frequency; label: string }> = [
  { value: 'once', label: 'Once' },
  { value: 'per_candle', label: 'Once per candle' },
  { value: 'at_close', label: 'At candle close' },
  { value: 'every_time', label: 'Every time' },
]
export const CANDLES: Array<{ value: Candle; label: string }> = [
  { value: 1, label: '1 min' },
  { value: 5, label: '5 min' },
  { value: 15, label: '15 min' },
  { value: 30, label: '30 min' },
  { value: 60, label: '60 min' },
  { value: 'day', label: 'Day' },
]
export const WAITS = [0, 60, 300, 900, 1800, 3600]

export function waitWords(seconds: number): string {
  if (seconds === 0) return 'No wait'
  if (seconds % 3600 === 0) return seconds === 3600 ? '1 hour' : `${seconds / 3600} hours`
  if (seconds % 60 === 0) return `${seconds / 60} min`
  return `${seconds} s`
}

export const FIELD = 'flex flex-col gap-1.5'
export const LEGEND = 'pb-1 text-xs font-semibold text-[color:var(--text-secondary)]'
export const BOX = 'h-12 text-base'
export const SELECT =
  'h-12 w-full rounded-md border border-input bg-card px-3 text-base outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50'

/**
 * A phone's form (under 26rem, upright at any text size) puts a long set of choices in one row that
 * scrolls sideways, as a broker app's chips do, so the fields under it are on the screen as the
 * form opens (v0.24.0 phone review L4: the nine kinds took three or four rows at 320 px; the
 * fifteen of v0.28.0 would take five at 360).
 */
const ONE_ROW = cn(
  '@max-[26rem]:flex-nowrap @max-[26rem]:overflow-x-auto',
  // Room after the last one, so it can stand clear of that fade.
  '@max-[26rem]:pr-7',
  // Its right edge fades, so the choices past it read as there to scroll to.
  '@max-[26rem]:[mask-image:linear-gradient(to_left,transparent,black_1.5rem)]'
)
const ONE_ROW_CHOICE = '@max-[26rem]:shrink-0 @max-[26rem]:grow-0'
/** The width of that fade, in px: a choice under it does not count as in sight. */
const FADE = 24
/** More reasons than this take half a small screen (an index has four). */
const FEW_REASONS = 2

/** Why these choices are off, each reason once. */
function whyOff(options: Array<{ off?: string }>): string[] {
  return [...new Set(options.flatMap(({ off }) => off ?? []))]
}

/** A row of choices: one pressed; one that cannot be had is off, and says why under the row. */
export function Choices<T extends string | number>({
  legend,
  value,
  options,
  onPick,
  error,
  oneRow = false,
  picked = false,
}: {
  legend: string
  value: T
  options: Array<{ value: T; label: string; off?: string }>
  onPick: (value: T) => void
  error?: ReactNode
  /** In one row that scrolls sideways on a narrow form (`ONE_ROW`). */
  oneRow?: boolean
  /** The choice is made: more than a few reasons give its fields their room, but its own stays. */
  picked?: boolean
}) {
  const all = whyOff(options)
  const reasons =
    picked && all.length > FEW_REASONS
      ? whyOff(options.filter((each) => each.value === value))
      : all
  // In one row, the pressed choice is brought into sight: an edit of a kind far along the row
  // opened with nothing pressed on the screen.
  const row = useRef<HTMLDivElement>(null)
  // biome-ignore lint/correctness/useExhaustiveDependencies: each new choice is the trigger
  useEffect(() => {
    const box = row.current
    const on = box?.querySelector('[aria-pressed="true"]')
    if (!oneRow || !box || !on || box.scrollWidth <= box.clientWidth) return
    const [inside, chip] = [box.getBoundingClientRect(), on.getBoundingClientRect()]
    if (chip.left < inside.left) box.scrollLeft -= inside.left - chip.left
    else if (chip.right > inside.right - FADE) box.scrollLeft += chip.right - inside.right + FADE
  }, [oneRow, value])
  return (
    // A fieldset is as wide as its content unless told otherwise: one row would widen the form.
    <fieldset className={cn(FIELD, oneRow && 'min-w-0')}>
      <legend className={LEGEND}>{legend}</legend>
      <div
        ref={row}
        className={cn(
          'flex flex-wrap gap-1 rounded-[0.875rem] bg-[color:var(--surface-2)] p-1',
          oneRow && ONE_ROW
        )}
      >
        {options.map((option) => {
          const on = option.value === value
          return (
            <button
              key={String(option.value)}
              type="button"
              aria-pressed={on}
              disabled={option.off !== undefined}
              onClick={() => onPick(option.value)}
              className={cn(
                // At least 48 dp wide too: "IV" alone was 38 px at 320 (v0.22.0 phone review M3).
                'flex min-h-12 min-w-12 grow items-center justify-center rounded-[0.6875rem] px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50',
                oneRow && cn(ONE_ROW_CHOICE, 'whitespace-nowrap'),
                on
                  ? 'border border-primary bg-card font-bold text-primary shadow-[var(--shadow-card)]'
                  : 'font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {option.label}
            </button>
          )
        })}
      </div>
      {reasons.map((reason) => (
        <p
          key={reason}
          className="flex items-start gap-1.5 text-xs font-medium text-muted-foreground"
        >
          <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
          {reason}
        </p>
      ))}
      {error}
    </fieldset>
  )
}

/** A field: its label, for its control alone, then what is said under it. */
export function Field({
  id,
  label,
  children,
  after,
  beside = false,
}: {
  id: string
  label: string
  children: ReactNode
  after?: ReactNode
  /**
   * On a narrow form (under 20rem) the label stands beside its control, not above it, so the
   * price alert's fields are all on the screen as the form opens (v0.24.0 phone review L4).
   */
  beside?: boolean
}) {
  if (!beside) {
    return (
      <div className={FIELD}>
        <label htmlFor={id} className={LEGEND}>
          {label}
        </label>
        {children}
        {after}
      </div>
    )
  }
  return (
    <div className={FIELD}>
      <div className="flex flex-col gap-1.5 @max-[20rem]:flex-row @max-[20rem]:items-center @max-[20rem]:gap-3">
        <label
          htmlFor={id}
          className={cn(LEGEND, '@max-[20rem]:w-20 @max-[20rem]:shrink-0 @max-[20rem]:pb-0')}
        >
          {label}
        </label>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
      {after}
    </div>
  )
}

/** A field's own error from the answer: the server's sentence, with a mark beside it. */
export function FieldError({ id, text }: { id: string; text: string | null }) {
  if (!text) return null
  return (
    <p
      id={id}
      role="alert"
      className="flex items-start gap-1.5 text-sm font-semibold text-[color:var(--down)]"
    >
      <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      {text}
    </p>
  )
}

/** What a kind's own fields are given by the form that draws them (KindFields.tsx). */
export interface KindFieldsProps<F> {
  own: F
  set: (patch: Partial<F>, field?: string) => void
  errorOf: (field: string) => ReactNode
  invalid: (field: string) => Record<string, unknown>
  inputId: (field: string) => string
  /** The form's instrument, for a kind that picks it itself (a position); a list's form has none. */
  instrument?: { symbol: string; exchange: string } | null
  pickInstrument?: (symbol: string, exchange: string) => void
  /** The instrument's last price, as the form shows it. */
  price?: number | null
  /** An alert already set: what it is on stays. */
  editing?: boolean
}

/**
 * The refusals of a kind's typed fields: the form's own one (`errorOf`, `invalid`), and beside it
 * each field marked by what it holds (`bad`), since the form keeps one refusal at a time and a
 * second bad field would be left unmarked until Save (v0.22.0 phone review L2).
 */
export function marksOf(
  bad: Readonly<Record<string, string | null | undefined>>,
  errorOf: KindFieldsProps<unknown>['errorOf'],
  invalid: KindFieldsProps<unknown>['invalid'],
  inputId: KindFieldsProps<unknown>['inputId']
) {
  const own = (field: string) => `${inputId(field)}-own`
  return {
    errorAt: (field: string): ReactNode =>
      errorOf(field) ?? (bad[field] ? <FieldError id={own(field)} text={bad[field]} /> : null),
    markAt: (field: string): Record<string, unknown> => ({
      ...(bad[field] ? { 'aria-invalid': true, 'aria-describedby': own(field) } : {}),
      ...invalid(field),
    }),
  }
}
