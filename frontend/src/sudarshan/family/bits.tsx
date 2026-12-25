// SUDARSHAN v0.27.0: small pieces the family's newer screens share: a row of chips to choose one of,
// a line that says what a screen does not show and why, and the times and days as India writes them.
import { Info } from 'lucide-react'
import { cn } from '@/lib/utils'

const IST = { timeZone: 'Asia/Kolkata' } as const
const CLOCK = new Intl.DateTimeFormat('en-IN', {
  ...IST,
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
const DAY_KEY = new Intl.DateTimeFormat('en-CA', IST)
const SHORT_DAY = new Intl.DateTimeFormat('en-IN', { ...IST, day: 'numeric', month: 'numeric' })

/** "10:42"; with `day`, "16/12 10:42" for a moment of another day. */
export function clockOf(at: number, day = false): string {
  const other = day && DAY_KEY.format(at) !== DAY_KEY.format(Date.now())
  return other ? `${SHORT_DAY.format(at)} ${CLOCK.format(at)}` : CLOCK.format(at)
}

/** Today in India as the service writes a day: 20261216. */
export const todayKey = (): number => Number(DAY_KEY.format(Date.now()).replaceAll('-', ''))

/** A day the service named (20261216) as a moment, at midday UTC so that no clock moves its date:
 *  format it with `timeZone: 'UTC'`. */
export const dateOf = (day: number): number =>
  Date.UTC(Math.floor(day / 10_000), (Math.floor(day / 100) % 100) - 1, day % 100, 12)

/** One of several, in a row that scrolls sideways by itself. Each chip is a 48 dp target. */
export function Chips<T extends string>({
  legend,
  options,
  value,
  onChange,
}: {
  legend: string
  options: ReadonlyArray<{ value: T; label: string }>
  value: T | null
  onChange: (next: T) => void
}) {
  return (
    <fieldset className="-mx-4 min-w-0">
      <legend className="sr-only">{legend}</legend>
      <div data-scrolls="" className="flex gap-1.5 overflow-x-auto px-4 [scrollbar-width:none]">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={option.value === value}
            onClick={() => onChange(option.value)}
            className="group flex min-h-12 shrink-0 items-center outline-none"
          >
            <span
              className={cn(
                'flex h-9 items-center rounded-full border px-3.5 text-sm whitespace-nowrap group-focus-visible:ring-2 group-focus-visible:ring-ring',
                option.value === value
                  ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary'
                  : 'border-input bg-card font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {option.label}
            </span>
          </button>
        ))}
      </div>
    </fieldset>
  )
}

/** Something the screen does not have, in words: an icon and the sentence. */
export function NoteLine({ text, testId }: { text: string; testId?: string }) {
  return (
    <output
      data-testid={testId}
      className="flex items-start gap-2 rounded-xl bg-[color:var(--gold-tint)] px-3 py-2.5 text-[0.8125rem] leading-snug font-semibold text-[color:var(--warning-text)]"
    >
      <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <span>{text}</span>
    </output>
  )
}
