/** The small pieces Market today's cards share (D24). */
import { Clock, RefreshCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { directionOf } from '@/sudarshan/dashboard/format'
import { TREND_TEXT } from '@/sudarshan/dashboard/Trend'

export const CARD =
  'flex min-w-0 flex-col gap-2 rounded-[1.125rem] border bg-card px-4 pt-3 pb-3.5 shadow-[var(--shadow-card)]'
export const TITLE = 'text-[0.9375rem] leading-snug font-bold'
export const META = 'text-[0.8125rem] font-medium text-[color:var(--text-secondary)]'
export const NOTE = 'text-[0.8125rem] leading-snug font-medium text-[color:var(--text-tertiary)]'

/** A figure in its direction's colour, whose own sign says the direction too. */
export function Signed({
  value,
  decimals = 0,
  children,
  className,
}: {
  value: number
  decimals?: number
  children: ReactNode
  className?: string
}) {
  return (
    <span className={cn('font-bold', TREND_TEXT[directionOf(value, decimals)], className)}>
      {children}
    </span>
  )
}

/** Why a card is not up to date; `onRetry` is null where asking again cannot help (no login). */
export function StateNote({
  words,
  busy,
  onRetry,
}: {
  words: string
  busy: boolean
  onRetry: (() => void) | null
}) {
  return (
    <div data-market-note="true" className="flex flex-col items-start">
      <p className="flex items-start gap-1.5 text-[0.8125rem] leading-snug font-semibold text-[color:var(--warning-text)]">
        <Clock aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
        {words}
      </p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          disabled={busy}
          className="-mb-1.5 inline-flex min-h-12 items-center gap-1.5 rounded-sm text-sm font-semibold text-[color:var(--brand)] outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:text-[color:var(--text-tertiary)]"
        >
          <RefreshCw aria-hidden="true" className="size-4" />
          {busy ? 'Reading' : 'Try again'}
        </button>
      )}
    </div>
  )
}

/**
 * A signed bar from a zero line in the middle: right of it above zero, left below. The figure
 * beside it carries the sign, so the bar is decoration to a screen reader.
 */
export function SignedBar({ value, most }: { value: number; most: number }) {
  const size = most > 0 ? Math.min(Math.abs(value) / most, 1) * 50 : 0
  return (
    <span aria-hidden="true" className="relative block h-1.5 w-full">
      <span className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-[color:var(--border-strong)]" />
      {size > 0 && (
        <span
          className={cn(
            'absolute inset-y-0',
            value > 0
              ? 'left-1/2 rounded-r-[3px] bg-[color:var(--up)]'
              : 'right-1/2 rounded-l-[3px] bg-[color:var(--down)]'
          )}
          style={{ width: `max(2px, ${size}%)` }}
        />
      )}
    </span>
  )
}
