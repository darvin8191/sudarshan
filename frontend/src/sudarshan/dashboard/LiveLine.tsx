import { Clock, Moon, RefreshCw, WifiOff } from 'lucide-react'
import { cn } from '@/lib/utils'
import { istTime } from '@/sudarshan/books/time'
import { ago, type FeedLine, istDay } from './live'

const TEXT = 'inline-flex items-center gap-1.5 text-xs font-semibold whitespace-nowrap'

const IST_MINUTE = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

const IST_WEEKDAY = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'short' })

/** N16.1: what a screen says once its first connect to prices has not come in 10 s. */
export const NOT_CONNECTED = 'Not connected to prices'

/** "figures read 10:30:05": when the figures of a screen not connected to prices were read. */
export function readAtWords(at: number): string {
  return `figures read ${istTime(at)}`
}

/** "Stopped trading at 15:30": a contract that stopped on its expiry day (review M3). */
export function stoppedWords(stoppedAt: number): string {
  return `Stopped trading at ${IST_MINUTE.format(stoppedAt)}`
}

/** "15:44", or "Mon 15:44" on a later day: when the last figure of a closed market came. */
export function lastWords(at: number, now: number): string {
  const time = IST_MINUTE.format(at)
  return istDay(at) === istDay(now) ? time : `${IST_WEEKDAY.format(at)} ${time}`
}

/**
 * "Closing value · 15:44": an index's value sent after the cash close, and when (v0.25.0); on a
 * later day, before the next session, with its day: "Closing value · Mon 15:44" (v0.26.0).
 */
export function closingWords(closingAt: number, now: number): string {
  return `Closing value · ${lastWords(closingAt, now)}`
}

/** "Closing value", or "Closing value · Mon" on a later day: its own time is not known (v0.29.3). */
export function closingOfWords(closeAt: number, now: number): string {
  const day = istDay(closeAt) === istDay(now) ? '' : ` · ${IST_WEEKDAY.format(closeAt)}`
  return `Closing value${day}`
}

/** "Pre-open · opens 09:15": the cash market's pre-open, as the market chip says it (v0.25.0). */
export function preOpenWords(opensAt: number): string {
  return `Pre-open · opens ${IST_MINUTE.format(opensAt)}`
}

/**
 * The words for a line that is not real-time, with the age of the figures
 * where it has one. Shared with the chart's own marker, which draws them
 * beside its own glyph.
 */
export function feedWords(
  line: Exclude<FeedLine, { kind: 'live' } | { kind: 'idle' }>,
  now: number
): string {
  switch (line.kind) {
    case 'closed':
      if (line.stoppedAt !== undefined) return stoppedWords(line.stoppedAt)
      if (line.closingAt !== undefined) return closingWords(line.closingAt, now)
      if (line.closingOf !== undefined) return closingOfWords(line.closingOf, now)
      return line.preOpenUntil === undefined ? 'Market closed' : preOpenWords(line.preOpenUntil)
    case 'waiting':
      return 'Waiting for prices'
    case 'delayed':
      return `${line.stale ? 'Stale · updated' : 'Updated'} ${ago(now - line.at)}`
    case 'polling':
      return `${line.stale ? 'Stale' : 'Delayed'} · updated ${ago(now - line.at)}`
    case 'connecting':
      if (line.unreached)
        return line.at === null ? NOT_CONNECTED : `${NOT_CONNECTED} · ${readAtWords(line.at)}`
      if (!line.again) return 'Connecting'
      return line.at === null ? 'Reconnecting' : `Reconnecting · updated ${ago(now - line.at)}`
  }
}

/**
 * Where a set of figures stands: "Real-time" while their ticks are arriving (not
 * "Live", which the app bar already uses for the live trading mode), and
 * otherwise what is happening instead: (re)connecting, how old the figures are
 * ("Stale" when ticks are due and have stopped), that no connection to prices
 * came in the first ten seconds (with the time the figures were read, in two
 * parts a narrow phone may put on two lines, the mark staying with the first),
 * or that the market is closed.
 * Always a word, with a mark beside it, never a coloured dot alone. Not a live
 * region: the age changes every second, and announcing that would drown
 * everything else. Nothing at all where nothing is held (`idle`): no price is
 * coming there, so there is nothing to wait for.
 */
export function LiveLine({
  line,
  now,
  className,
}: {
  line: FeedLine
  now: number
  className?: string
}) {
  if (line.kind === 'idle') return null
  if (line.kind === 'connecting' && line.unreached) {
    return (
      <span
        data-feed="not-connected"
        className={cn(
          'inline-flex flex-wrap items-center gap-x-1.5 text-xs font-semibold text-[color:var(--warning-text)]',
          className
        )}
      >
        <span className="inline-flex items-center gap-x-1.5 whitespace-nowrap">
          <WifiOff aria-hidden="true" className="size-3.5 shrink-0" />
          {NOT_CONNECTED}
          {line.at !== null && ' ·'}
        </span>
        {line.at !== null && (
          <>
            {' '}
            <span className="whitespace-nowrap">{readAtWords(line.at)}</span>
          </>
        )}
      </span>
    )
  }
  if (line.kind === 'live') {
    return (
      <span data-feed="live" className={cn(TEXT, 'text-[color:var(--live-ink)]', className)}>
        <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-current" />
        Real-time
      </span>
    )
  }

  const stale =
    (line.kind === 'delayed' || line.kind === 'polling' || line.kind === 'connecting') && line.stale
  // The pre-open's clock, as the market chip draws it; a shut market's moon.
  const Icon =
    line.kind === 'closed' && line.preOpenUntil === undefined
      ? Moon
      : line.kind === 'connecting'
        ? RefreshCw
        : Clock

  return (
    <span
      data-feed={
        (line.kind === 'delayed' || line.kind === 'polling') && stale
          ? 'stale'
          : line.kind === 'closed' && line.stoppedAt !== undefined
            ? 'stopped'
            : line.kind === 'closed' && (line.closingAt ?? line.closingOf) !== undefined
              ? 'closing'
              : line.kind === 'closed' && line.preOpenUntil !== undefined
                ? 'pre-open'
                : line.kind
      }
      className={cn(
        TEXT,
        stale ? 'text-[color:var(--warning-text)]' : 'text-muted-foreground',
        className
      )}
    >
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      {feedWords(line, now)}
    </span>
  )
}
