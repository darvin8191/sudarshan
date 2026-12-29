/**
 * What FIIs hold in futures and options at a day's end (D24): the open contracts they are long and
 * short, index futures first, and how the long share moved from the session before. It says what is
 * held; it is no forecast, and the card says so.
 */
import { cn } from '@/lib/utils'
import { directionOf, formatPoints } from '@/sudarshan/dashboard/format'
import { dayWords } from '@/sudarshan/dashboard/marketPhase'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import type { FlowAnswer, FoFigures, Sides } from './api'
import { CARD, META, NOTE, StateNote, TITLE } from './parts'
import { awaitedWords, contracts, KIND_WORDS, lacking, share, shareMoved } from './words'

/** How the long share moved from the session before: "up 1.1 points from 13.1% on Wed 23 Dec". */
function Moved({ now, before }: { now: Sides; before: { day: string; side: Sides } | null }) {
  if (now.share === null || before === null || before.side.share === null) return null
  const moved = shareMoved(now.share, before.side.share)
  const direction = directionOf(moved, 1)
  return (
    <p className="flex flex-wrap items-center gap-x-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
      {direction === 'flat' ? (
        <span>The same as on {dayWords(before.day)}</span>
      ) : (
        <>
          <span className={cn('inline-flex items-center gap-1 font-bold', TREND_TEXT[direction])}>
            <TrendArrow direction={direction} className="size-2" />
            {formatPoints(moved, 1)}
          </span>
          <span>
            from {share(before.side.share)} on {dayWords(before.day)}
          </span>
        </>
      )}
    </p>
  )
}

/** Long against short on one bar, each named and counted under it. */
function LongShort({ side }: { side: Sides }) {
  const all = side.long + side.short
  return (
    <div className="flex flex-col gap-1">
      {all > 0 && (
        <div aria-hidden="true" className="flex h-2 gap-0.5 overflow-hidden rounded-full">
          <span
            className="bg-[color:var(--buy-solid)]"
            style={{ flexGrow: side.long, flexBasis: 0 }}
          />
          <span
            className="bg-[color:var(--sell-solid)]"
            style={{ flexGrow: side.short, flexBasis: 0 }}
          />
        </div>
      )}
      <p className="flex flex-wrap justify-between gap-x-3 text-[0.8125rem] font-semibold">
        <span>Long {contracts(side.long)}</span>
        <span>Short {contracts(side.short)}</span>
      </p>
    </div>
  )
}

/** `withDay`: the kinds are of different sessions, so each says its own. */
function Kind({
  figures,
  first,
  withDay,
}: {
  figures: FoFigures
  first: boolean
  withDay: boolean
}) {
  const { kind, day, now, before } = figures
  return (
    <li className="flex flex-col gap-3 border-t border-[color:var(--divider)] pt-2.5 first:border-t-0 first:pt-0">
      {now.map((side) => {
        const was = before?.sides.find((each) => each.name === side.name)
        return (
          <div key={side.name} data-fo={`${kind}:${side.name}`} className="flex flex-col gap-1">
            <div className="flex flex-wrap items-baseline justify-between gap-x-2">
              <h3 className="text-sm font-bold">
                {KIND_WORDS[kind]}
                {side.name !== 'all' && `, ${side.name}`}
                {withDay && <span className="font-medium">{` · ${dayWords(day)}`}</span>}
              </h3>
              <p
                className={cn(
                  'font-bold',
                  first ? 'sd-display text-[1.375rem] leading-tight font-semibold' : 'text-sm'
                )}
              >
                {side.share === null ? 'None open' : `${share(side.share)} long`}
              </p>
            </div>
            <LongShort side={side} />
            <Moved now={side} before={before && was ? { day: before.day, side: was } : null} />
          </div>
        )
      })}
    </li>
  )
}

export function FoCard({
  answer,
  now,
  busy,
  onRetry,
}: {
  answer: FlowAnswer<'fo'> | undefined
  now: number
  busy: boolean
  onRetry: () => void
}) {
  const kinds = answer?.figures ?? null
  const days = new Set(kinds?.map((each) => each.day) ?? [])
  const one = days.size === 1 ? [...days][0] : null
  return (
    <section aria-labelledby="sd-market-fo" className={CARD}>
      <div>
        <div className="flex flex-wrap items-baseline justify-between gap-x-2">
          <h2 id="sd-market-fo" className={TITLE}>
            FII in futures and options
          </h2>
          {one && <p className={cn(META, 'font-semibold')}>{dayWords(one)}</p>}
        </div>
        <p className={NOTE}>
          Open contracts at the day's end. They say what FIIs hold, not where the market goes next.
        </p>
      </div>
      {kinds ? (
        <ul className="flex flex-col gap-2.5">
          {kinds.map((figures, at) => (
            <Kind key={figures.kind} figures={figures} first={at === 0} withDay={one === null} />
          ))}
        </ul>
      ) : (
        !answer && <p className={NOTE}>Reading the figures</p>
      )}
      {answer?.words ? (
        <StateNote
          words={answer.words}
          busy={busy}
          onRetry={answer.state === 'signin' ? null : onRetry}
        />
      ) : (
        answer?.awaited && (
          <p className={NOTE}>
            {awaitedWords(
              answer.awaited,
              now,
              lacking(
                answer.awaited,
                (kinds ?? []).map((each) => ({
                  name: KIND_WORDS[each.kind].toLowerCase(),
                  day: each.day,
                }))
              ),
              'These usually come an hour or two after the cash figures.'
            )}
          </p>
        )
      )}
    </section>
  )
}
