/**
 * What FIIs and DIIs did in shares (D24): the last published session's answer on top of the page,
 * and below, the sessions and months behind it. Crore of rupees; every figure with its day.
 */
import { cn } from '@/lib/utils'
import { directionOf, formatPoints } from '@/sudarshan/dashboard/format'
import { dayWords } from '@/sudarshan/dashboard/marketPhase'
import { TREND_TEXT } from '@/sudarshan/dashboard/Trend'
import type { CashDay, CashFigures, FlowAnswer, MonthFigures } from './api'
import { CARD, META, NOTE, Signed, SignedBar, StateNote, TITLE } from './parts'
import { amount, awaitedWords, crore, lacking, monthWords, netWords, sessionsWords } from './words'

function Net({ who, figure, withDay }: { who: string; figure: CashDay | null; withDay: boolean }) {
  return (
    <div className="@container flex min-w-0 flex-col" data-who={who}>
      <h3 className="text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]">
        {who}
        {figure && <span className="font-medium"> · {netWords(figure.net)}</span>}
      </h3>
      {figure === null ? (
        <p className={cn(NOTE, 'py-1')}>Not known yet</p>
      ) : (
        <>
          {/* The words above and the sign say the direction; the figure takes the width it needs,
              five digits of crore on a 320 px phone too. */}
          <p
            className={cn(
              'sd-display text-[min(1.625rem,calc(100cqw/6.2))] leading-snug font-semibold whitespace-nowrap',
              TREND_TEXT[directionOf(figure.net, 0)]
            )}
          >
            {crore(figure.net)}
          </p>
          <p className="text-xs leading-[1.125rem] font-medium text-[color:var(--text-secondary)]">
            Bought {amount(figure.bought)}
            <br />
            Sold {amount(figure.sold)}
          </p>
          {withDay && <p className={cn(META, 'text-xs')}>{dayWords(figure.day)}</p>}
        </>
      )}
    </div>
  )
}

export interface CashProps {
  answer: FlowAnswer<'cash'> | undefined
  now: number
  busy: boolean
  onRetry: () => void
}

/** The answer an evening visit is for: what each side did in the last published session. */
export function CashCard({ answer, now, busy, onRetry }: CashProps) {
  const figures = answer?.figures ?? null
  const days = [figures?.fii?.day, figures?.dii?.day].filter((day) => day !== undefined)
  const one = new Set(days).size === 1 ? days[0] : null
  return (
    <section aria-labelledby="sd-market-cash" className={CARD}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <h2 id="sd-market-cash" className={TITLE}>
          FII and DII, cash
        </h2>
        {one && <p className={cn(META, 'font-semibold')}>{dayWords(one)}</p>}
      </div>
      {figures ? (
        <div className="grid grid-cols-2 gap-x-3">
          <Net who="FII" figure={figures.fii} withDay={one === null} />
          <Net who="DII" figure={figures.dii} withDay={one === null} />
        </div>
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
              lacking(answer.awaited, [
                { name: 'FII', day: figures?.fii?.day ?? null },
                { name: 'DII', day: figures?.dii?.day ?? null },
              ])
            )}
          </p>
        )
      )}
    </section>
  )
}

interface NetRow {
  key: string
  label: string
  note?: string
  fii: number | null
  dii: number | null
}

/** Rows of the two nets, each figure over its bar; one scale for both sides, so they compare. */
function NetTable({ caption, head, rows }: { caption: string; head: string; rows: NetRow[] }) {
  const most = Math.max(
    ...rows.flatMap((row) => [Math.abs(row.fii ?? 0), Math.abs(row.dii ?? 0)]),
    0
  )
  return (
    <table className="w-full table-fixed border-collapse text-[0.8125rem]">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr className="text-left text-xs text-[color:var(--text-secondary)]">
          <th scope="col" className="w-[34%] pb-1 font-semibold">
            {head}
          </th>
          <th scope="col" className="pb-1 text-center font-semibold">
            FII
          </th>
          <th scope="col" className="pb-1 text-center font-semibold">
            DII
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key} className="border-t border-[color:var(--divider)] align-top">
            <th scope="row" className="py-1.5 pr-1 text-left leading-tight font-semibold">
              {row.label}
              {row.note && (
                <span className="block text-xs font-medium text-[color:var(--text-tertiary)]">
                  {row.note}
                </span>
              )}
            </th>
            {(['fii', 'dii'] as const).map((side) => {
              const value = row[side]
              return (
                <td key={side} className="px-1.5 py-1.5 text-center leading-tight">
                  {value === null ? (
                    <span className="text-[color:var(--text-tertiary)]">not known</span>
                  ) : (
                    <>
                      <Signed value={value}>{formatPoints(value, 0)}</Signed>
                      <SignedBar value={value} most={most} />
                    </>
                  )}
                </td>
              )
            })}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** The sessions and the months behind the answer. */
export function CashHistory({
  cash,
  months,
  monthsNote,
  busy,
  onRetry,
}: {
  cash: CashFigures
  months: MonthFigures[] | null
  /** Why the months before could not be read. */
  monthsNote: string | null
  busy: boolean
  onRetry: (() => void) | null
}) {
  const { days, month } = cash
  const monthRows: NetRow[] = [
    ...(month
      ? [
          {
            key: month.month,
            label: monthWords(month.month),
            note: sessionsWords(month.fii_sessions, month.dii_sessions),
            fii: month.fii,
            dii: month.dii,
          },
        ]
      : []),
    ...(months ?? [])
      .filter((each) => each.month !== month?.month)
      .map((each) => ({
        key: each.month,
        label: monthWords(each.month),
        fii: each.fii,
        dii: each.dii,
      })),
  ]
  return (
    <section aria-labelledby="sd-market-sessions" className={CARD}>
      <div>
        <h2 id="sd-market-sessions" className={TITLE}>
          {days.length === 1 ? 'Last session, cash' : `Last ${days.length} sessions, cash`}
        </h2>
        <p className={NOTE}>Bought less sold, in crore of rupees</p>
      </div>
      <NetTable
        caption="FII and DII net by session"
        head="Session"
        rows={days.map((each) => ({
          key: each.day,
          label: dayWords(each.day),
          fii: each.fii,
          dii: each.dii,
        }))}
      />
      {monthRows.length > 0 && (
        <>
          <h3 className={cn(TITLE, 'pt-2')}>By month, cash</h3>
          <NetTable caption="FII and DII net by month" head="Month" rows={monthRows} />
        </>
      )}
      {monthsNote && <StateNote words={monthsNote} busy={busy} onRetry={onRetry} />}
    </section>
  )
}
