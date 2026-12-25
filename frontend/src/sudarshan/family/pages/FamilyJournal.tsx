// SUDARSHAN v0.27.0 (M14.9, M16.14): the journal as far as the account owner shares it with a
// member: how many trades were closed in a period, how many won and lost, and one day's report.
// Money (net, charges, each day's net) is here only where the owner switched it on for this member
// too; no symbol, price, quantity, note or strategy is in the answer at any time.
//
// What the member's own switches hide stays hidden and is said in words, never drawn as 0. The
// counts are read when the screen opens and once a minute while it is open: they change when a
// trade closes, and are no market data.
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useSearchParams } from 'react-router'
import { EmptyCard, LoadingCards, Money, ProblemCard } from '@/sudarshan/books/cards/parts'
import { formatNumber, formatRupees } from '@/sudarshan/dashboard/format'
import { familyApi } from '../api'
import { FamilyLink } from '../base'
import { Chips, clockOf, dateOf, NoteLine, todayKey } from '../bits'
import { type Say, useSay, type WordKey } from '../lang'
import { useFamilyMeOptional, useShows } from '../session'
import type {
  JournalDay,
  JournalMoney,
  JournalPeriod,
  JournalTotals,
  JournalView,
  Language,
} from '../types'
import { useFamilyScreen } from '../useBook'
import { wordsOf } from '../useSend'

export const JOURNAL_REREAD_MS = 60_000

const PERIODS: ReadonlyArray<{ value: JournalPeriod; word: WordKey }> = [
  { value: 'today', word: 'journalToday' },
  { value: 'week', word: 'journalWeek' },
  { value: 'month', word: 'journalMonth' },
  { value: 'fy', word: 'journalYear' },
]
const CARD = 'rounded-[1.125rem] border bg-card px-4 py-4 shadow-[var(--shadow-card)]'
const SMALL = 'text-[0.8125rem] font-medium text-[color:var(--text-secondary)]'

function dayWords(day: number, language: Language | undefined, long = false): string {
  const thisYear = Math.floor(todayKey() / 10_000)
  return new Intl.DateTimeFormat(`${language === 'gu' ? 'gu' : 'en'}-IN-u-nu-latn`, {
    timeZone: 'UTC',
    weekday: long ? 'long' : 'short',
    day: 'numeric',
    month: long ? 'long' : 'short',
    ...(long || Math.floor(day / 10_000) !== thisYear ? { year: 'numeric' } : {}),
  }).format(dateOf(day))
}

/** Won, lost and flat: a bar by share, and each with its word and count (never colour alone). */
function Results({ totals, say }: { totals: JournalTotals; say: Say }) {
  const parts = [
    { key: 'won', word: say('journalWon'), count: totals.won, colour: 'var(--up)' },
    { key: 'lost', word: say('journalLost'), count: totals.lost, colour: 'var(--down)' },
    { key: 'flat', word: say('journalFlat'), count: totals.flat, colour: 'var(--border-strong)' },
  ]
  if (parts.some((part) => part.count === null)) return null
  return (
    <>
      <div aria-hidden="true" className="flex h-2 gap-0.5">
        {parts.map(
          (part) =>
            (part.count ?? 0) > 0 && (
              <span
                key={part.key}
                className="h-full min-w-1 rounded-full"
                style={{ flexGrow: part.count ?? 0, flexBasis: 0, background: part.colour }}
              />
            )
        )}
      </div>
      <dl className="grid grid-cols-3 gap-2">
        {parts.map((part) => (
          <div key={part.key} data-result={part.key} className="flex min-w-0 flex-col gap-0.5">
            <dt className={`flex items-center gap-1.5 ${SMALL}`}>
              <span
                aria-hidden="true"
                className="size-2 shrink-0 rounded-full"
                style={{ background: part.colour }}
              />
              {part.word}
            </dt>
            <dd className="text-lg leading-tight font-bold tabular-nums">
              {formatNumber(part.count ?? 0)}
            </dd>
          </div>
        ))}
      </dl>
    </>
  )
}

function Totals({ totals, say }: { totals: JournalTotals; say: Say }) {
  const share =
    totals.won_percent === null
      ? null
      : `${formatNumber(totals.won_percent, { maximumFractionDigits: 1 })}%`
  return (
    <section aria-label={say('menuJournal')} className={`${CARD} flex flex-col gap-3`}>
      {(totals.trades !== null || share !== null) && (
        <div className="flex items-end justify-between gap-3">
          {totals.trades !== null && (
            <p className="flex flex-col">
              <span className={SMALL}>{say('journalTrades')}</span>
              <span
                data-testid="journal-trades"
                className="text-3xl leading-tight font-bold tabular-nums"
              >
                {formatNumber(totals.trades)}
              </span>
            </p>
          )}
          {share !== null && (
            <p className="text-lg leading-tight font-bold tabular-nums" data-testid="journal-share">
              {say('journalShare', { percent: share })}
            </p>
          )}
        </div>
      )}
      <Results totals={totals} say={say} />
    </section>
  )
}

/** The money of the same trades, where the owner switched it on. */
function MoneyCard({ money, say }: { money: JournalMoney; say: Say }) {
  const notes = [
    money.charges_estimated ? say('journalEstimated') : null,
    // null: some are missing, and how many is hidden with the member's orders
    money.charges_missing === null
      ? say('journalMissingSome')
      : money.charges_missing > 0
        ? say(money.charges_missing === 1 ? 'journalMissingOne' : 'journalMissing', {
            count: formatNumber(money.charges_missing),
          })
        : null,
  ].filter((note) => note !== null)
  return (
    <section aria-label={say('journalNet')} data-testid="journal-money" className={CARD}>
      <dl className="flex flex-col gap-2 tabular-nums">
        <div className="flex items-center justify-between gap-3">
          <dt className="text-[0.9375rem] font-bold">{say('journalNet')}</dt>
          <dd className="text-lg font-bold">
            <Money value={money.net_paise / 100} />
          </dd>
        </div>
        <div className={`flex items-center justify-between gap-3 ${SMALL}`}>
          <dt>{say('journalGross')}</dt>
          <dd className="font-semibold">
            {formatRupees(money.gross_paise / 100, { signed: true })}
          </dd>
        </div>
        <div className={`flex items-center justify-between gap-3 ${SMALL}`}>
          <dt>{say('journalCharges')}</dt>
          <dd className="font-semibold">{formatRupees(money.charges_paise / 100)}</dd>
        </div>
      </dl>
      {notes.length > 0 && (
        <p className="mt-2 text-xs font-medium text-[color:var(--text-tertiary)]">
          {notes.join(' ')}
        </p>
      )}
    </section>
  )
}

function DayRow({
  row,
  period,
  say,
  language,
}: {
  row: JournalDay
  period: JournalPeriod
  say: Say
  language: Language | undefined
}) {
  const facts = [
    row.trades === null
      ? null
      : say(row.trades === 1 ? 'journalOneTrade' : 'journalManyTrades', {
          count: formatNumber(row.trades),
        }),
    row.won === null ? null : say('journalDayWon', { count: formatNumber(row.won) }),
  ].filter(Boolean)
  return (
    <li>
      <FamilyLink
        to={`/family/journal?${new URLSearchParams({ period, day: String(row.day) })}`}
        data-day={row.day}
        className="flex min-h-14 w-full items-center gap-3 rounded-[1rem] border bg-card px-4 py-2.5 shadow-[var(--shadow-card)] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="text-[0.9375rem] leading-tight font-bold">
            {dayWords(row.day, language)}
          </span>
          <span className={SMALL}>{facts.join(' · ')}</span>
        </span>
        {row.net_paise !== null && (
          <Money value={row.net_paise / 100} className="shrink-0 text-[0.9375rem] font-bold" />
        )}
        <ChevronRight
          aria-hidden="true"
          className="size-5 shrink-0 text-[color:var(--text-tertiary)]"
        />
      </FamilyLink>
    </li>
  )
}

/** Whether a period had no closed trade: known only where some count of it is shown. */
function isEmpty({ trades, won, lost, flat }: JournalTotals): boolean {
  if (trades !== null) return trades === 0
  return won === 0 && lost === 0 && flat === 0
}

/** Whether any figure of the totals is shown: with orders hidden only the share that won may be. */
function hasFigure({ trades, won, won_percent }: JournalTotals): boolean {
  return trades !== null || won !== null || won_percent !== null
}

function Answer({
  view,
  period,
  say,
  language,
}: {
  view: JournalView
  period: JournalPeriod
  say: Say
  language: Language | undefined
}) {
  if (view.state !== 'ok' || view.totals === null) {
    const off = view.state === 'off'
    return <NoteLine testId="journal-note" text={say(off ? 'journalOff' : 'journalDown')} />
  }
  const hidden = [
    view.hidden.includes('pnl') ? say('journalNoPnl') : null,
    view.hidden.includes('orders') ? say('journalNoOrders') : null,
  ].filter((line) => line !== null)
  const known = view.hidden.length < 2
  const days = view.day === null ? [...view.days].reverse() : []
  return (
    <>
      {known && isEmpty(view.totals) && <EmptyCard title={say('journalNone')} />}
      {known && !isEmpty(view.totals) && hasFigure(view.totals) && (
        <Totals totals={view.totals} say={say} />
      )}
      {view.money && !isEmpty(view.totals) && <MoneyCard money={view.money} say={say} />}
      {hidden.length > 0 && <NoteLine testId="journal-hidden" text={hidden.join(' ')} />}
      {days.length > 0 && period !== 'today' && (
        <section aria-label={say('journalDays')} className="flex flex-col gap-2">
          <h2 className="px-1 text-sm font-bold">{say('journalDays')}</h2>
          <ul className="flex flex-col gap-2">
            {days.map((row) => (
              <DayRow key={row.day} row={row} period={period} say={say} language={language} />
            ))}
          </ul>
        </section>
      )}
      <p className="px-1 text-xs font-medium text-[color:var(--text-tertiary)]">
        {say('countedAt', { time: clockOf(view.at) })}
      </p>
    </>
  )
}

export default function FamilyJournal() {
  useFamilyScreen('journal')
  const say = useSay()
  const language = useFamilyMeOptional()?.member.language
  const shared = useShows().journal !== 'none'
  const [params, setParams] = useSearchParams()
  const period = PERIODS.find(({ value }) => value === params.get('period'))?.value ?? 'month'
  const asked = params.get('day') ?? ''
  const day = /^20\d{6}$/.test(asked) ? Number(asked) : null

  const query = useQuery({
    queryKey: ['family', 'journal', day ?? period],
    queryFn: ({ signal }) => familyApi.journal(day === null ? { period } : { day }, signal),
    enabled: shared,
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: JOURNAL_REREAD_MS,
  })
  if (!shared) return <EmptyCard title={say('notShared')} />

  let content = null
  if (query.isPending) content = <LoadingCards />
  else if (query.error && !query.data)
    content = (
      <ProblemCard message={wordsOf(query.error, say)} onRetry={() => void query.refetch()} />
    )
  else if (query.data)
    content = <Answer view={query.data} period={period} say={say} language={language} />

  return (
    <div className="flex flex-col gap-3">
      {day === null ? (
        <>
          <p className={`px-1 ${SMALL}`}>{say('journalLine')}</p>
          <Chips
            legend={say('journalPeriod')}
            options={PERIODS.map(({ value, word }) => ({ value, label: say(word) }))}
            value={period}
            onChange={(next) => setParams({ period: next }, { replace: true })}
          />
        </>
      ) : (
        <>
          <FamilyLink
            to={`/family/journal?period=${period}`}
            className="-ml-2 inline-flex min-h-12 items-center gap-1 self-start rounded-xl px-2 text-[0.9375rem] font-semibold text-primary outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ChevronLeft aria-hidden="true" className="size-5" />
            {say('journalBack')}
          </FamilyLink>
          <h2 className="px-1 text-base leading-tight font-bold">
            {say('journalReport', { day: dayWords(day, language, true) })}
          </h2>
        </>
      )}
      {content}
    </div>
  )
}
