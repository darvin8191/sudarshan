// SUDARSHAN M4.19 (D17): the Order flow page's three sheets: the list of instruments, the day, and how
// the figures are counted (with the width of the rows, which belongs to reading them).
import { CircleAlert, Lock, Plus, Trash2 } from 'lucide-react'
import { useCallback, useState } from 'react'
import { SymbolSearchDialog } from '@/components/trading/SymbolSearchDialog'
import { cn } from '@/lib/utils'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { searchSymbols } from '@/sudarshan/chart/api'
import { formatNumber } from '@/sudarshan/dashboard/format'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { problemOf } from './api'
import { type DaySum, WIDTHS } from './bars'
import type { Day } from './day'
import { IMBALANCE_RATIO } from './room'
import type { FlowList, ListItem } from './types'
import { useSaveList } from './useFlow'
import { CHIP_STATE, dateWords, gapWords, nameOf, SOURCE_LINE, secondWords, units } from './words'

const RING = 'outline-none focus-visible:ring-2 focus-visible:ring-ring'
const BUTTON = cn(
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] border border-input bg-card px-4 text-[0.9375rem] font-semibold hover:bg-accent disabled:opacity-60',
  RING
)

/** The instruments that are counted: what is always there, what was added, and a search for more. */
export function ListSheet({
  open,
  onOpenChange,
  list,
  onAdded,
}: {
  open: boolean
  onOpenChange(open: boolean): void
  list: FlowList
  onAdded(item: ListItem): void
}) {
  const access = usePriceAccess()
  const save = useSaveList()
  const [searching, setSearching] = useState(false)
  const apiKey = access.apiKey
  const added = list.items.filter((item) => !item.fixed)
  const search = useCallback(
    (query: string, exchange?: string, limit?: number) =>
      apiKey ? searchSymbols(apiKey, query, exchange, limit) : Promise.resolve([]),
    [apiKey]
  )
  const put = (items: Array<{ symbol: string; exchange: string }>, chosen?: string) =>
    save.mutate(
      { version: list.version, items },
      {
        onSuccess: (next) => {
          const item = next.items.find((each) => each.id === chosen)
          if (item) onAdded(item)
        },
      }
    )
  const pairs = (items: readonly ListItem[]) =>
    items.flatMap(({ symbol, exchange }) => (symbol === null ? [] : [{ symbol, exchange }]))
  const problem = save.isError ? problemOf(save.error, 'write').message : null
  return (
    <>
      <BottomSheet
        open={open && !searching}
        onOpenChange={(next) => {
          if (!next) save.reset()
          onOpenChange(next)
        }}
        title="Instruments"
        description={`${added.length} of ${list.max} added`}
      >
        <ul className="flex flex-col divide-y divide-[color:var(--divider)]">
          {list.items.map((item) => {
            const name = nameOf(item)
            const mark = CHIP_STATE[item.state]
            return (
              <li key={item.id} className="flex min-h-12 items-center gap-2">
                <span className="flex min-w-0 flex-1 flex-col py-1">
                  <span className="text-[0.9375rem] font-semibold">{name.title}</span>
                  <span className="flex flex-wrap items-center gap-x-1.5 text-xs font-medium text-[color:var(--text-tertiary)]">
                    {name.detail}
                    {mark && (
                      <span className="flex items-center gap-1 text-[color:var(--warning-text)]">
                        <CircleAlert aria-hidden="true" className="size-3.5" />
                        {mark}
                      </span>
                    )}
                  </span>
                </span>
                {item.fixed ? (
                  <span className="flex items-center gap-1 pr-2 text-xs font-medium text-[color:var(--text-secondary)]">
                    <Lock aria-hidden="true" className="size-3.5" />
                    Always here
                  </span>
                ) : (
                  <button
                    type="button"
                    disabled={save.isPending}
                    onClick={() => put(pairs(added.filter((each) => each.id !== item.id)))}
                    className={cn(
                      'inline-flex min-h-12 items-center gap-1.5 rounded-[0.625rem] px-3 text-sm font-semibold hover:bg-accent disabled:opacity-60',
                      RING
                    )}
                  >
                    <Trash2 aria-hidden="true" className="size-4" />
                    Take out
                    <span className="sr-only"> {name.title}</span>
                  </button>
                )}
              </li>
            )
          })}
        </ul>
        {problem && (
          <p role="alert" className="flex items-start gap-1.5 pt-2 text-sm font-medium">
            <CircleAlert
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0 text-[color:var(--warning-text)]"
            />
            {problem}
          </p>
        )}
        <AccessNotice access={access} className="mt-3" />
        {added.length < list.max ? (
          <button
            type="button"
            disabled={!apiKey || save.isPending}
            onClick={() => setSearching(true)}
            className={cn(BUTTON, 'mt-3 w-full')}
          >
            <Plus aria-hidden="true" className="size-4" />
            Add an instrument
          </button>
        ) : (
          <p className="pt-3 text-sm font-medium text-[color:var(--text-secondary)]">
            The list is full. Take one out to add another.
          </p>
        )}
        <p className="pt-2 text-xs font-medium text-[color:var(--text-tertiary)]">
          Shares, futures and options of NSE and BSE. Counting begins when one is added; an
          instrument taken out keeps its days until they are too old.
        </p>
      </BottomSheet>
      <SymbolSearchDialog
        open={open && searching}
        onOpenChange={(next) => !next && setSearching(false)}
        search={search}
        onPick={(row) => {
          setSearching(false)
          const symbol = String(row.symbol)
          const exchange = String(row.exchange ?? '')
          put([...pairs(added), { symbol, exchange }], `${exchange}:${symbol}`)
        }}
      />
    </>
  )
}

/** The days that are kept, the newest first; today opens the day as it goes on. */
export function DaySheet({
  open,
  onOpenChange,
  day,
  asked,
  onPick,
}: {
  open: boolean
  onOpenChange(open: boolean): void
  day: Day
  asked: string | null
  onPick(day: string | null): void
}) {
  const days = day.days.filter((each) => each !== day.today)
  const row = (label: string, value: string | null) => (
    <li key={label}>
      <button
        type="button"
        aria-pressed={asked === value}
        onClick={() => onPick(value)}
        className={cn(
          'flex min-h-12 w-full items-center justify-between rounded-[0.625rem] px-2 text-left text-[0.9375rem] hover:bg-accent',
          RING,
          asked === value ? 'font-bold text-primary' : 'font-medium'
        )}
      >
        {label}
        {asked === value && <span className="text-xs font-semibold">Shown</span>}
      </button>
    </li>
  )
  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title="Day"
      description="Today and the 10 trading days before it"
    >
      <ul className="flex flex-col">
        {row(`Today, ${dateWords(day.today)}`, null)}
        {days.map((each) => row(dateWords(each), each))}
      </ul>
      {days.length === 0 && (
        <p className="px-2 pt-2 text-sm font-medium text-[color:var(--text-secondary)]">
          No earlier day is kept for this instrument yet.
        </p>
      )}
    </BottomSheet>
  )
}

const FACT = 'flex items-baseline justify-between gap-3 py-1.5 text-sm'
const share = (part: number, whole: number) => {
  const percent = whole > 0 ? (100 * part) / whole : 0
  return percent > 0 && percent < 0.1 ? 'under 0.1%' : `${percent.toFixed(1)}%`
}

/** What each part of the day's volume is, how to read the cells, and how wide the rows are drawn. */
export function AboutSheet({
  open,
  onOpenChange,
  day,
  sum,
  width,
  shown,
  onWidth,
}: {
  open: boolean
  onOpenChange(open: boolean): void
  day: Day
  sum: DaySum
  /** The rows' width as picked; null: as fits the screen. */
  width: number | null
  /** The width they are drawn at now. */
  shown: number
  onWidth(width: number | null): void
}) {
  const { row, instrument } = day
  const high = (by: number) => (row === null ? '' : formatNumber(row * by))
  const chip = (label: string, value: number | null) => (
    <button
      key={label}
      type="button"
      aria-pressed={width === value}
      onClick={() => onWidth(value)}
      className={cn(
        'min-h-12 min-w-12 rounded-[0.625rem] border px-3 text-sm',
        RING,
        width === value
          ? 'border-[color:var(--brand)] bg-[color:var(--primary-tint)] font-bold text-primary'
          : 'border-input font-semibold text-[color:var(--text-secondary)]'
      )}
    >
      {label}
    </button>
  )
  const seen = day.gaps.reduce((all, gap) => all + gap.volume, 0)
  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title="How it is counted"
      description={`${nameOf(instrument).title}, ${dateWords(day.day)}`}
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm font-medium">
          {SOURCE_LINE} What traded between two prices goes to the side that the first one's bid and
          ask tell: at the ask it was bought, at the bid it was sold.
        </p>
        <dl className="flex flex-col divide-y divide-[color:var(--divider)]">
          <div className={FACT}>
            <dt>Bought, and sold</dt>
            <dd className="text-right font-semibold">
              {units(sum.bought)} · {units(sum.sold)}
            </dd>
          </div>
          <div className={FACT}>
            <dt>Not judged: no way to tell the side</dt>
            <dd className="text-right font-semibold">
              {units(sum.unjudged)}
              {sum.unjudged > 0 &&
                ` (${share(sum.unjudged, sum.bought + sum.sold + sum.unjudged)})`}
            </dd>
          </div>
          <div className={FACT}>
            <dt>
              {day.since_ms === null
                ? 'Not counted yet'
                : `Traded before counting began at ${secondWords(day.since_ms)}`}
            </dt>
            <dd className="text-right font-semibold">
              {day.before === null ? '' : units(day.before)}
            </dd>
          </div>
          {seen > 0 && (
            <div className={FACT}>
              <dt>Not seen</dt>
              <dd className="text-right font-semibold">{units(seen)}</dd>
            </div>
          )}
          {(day.after ?? 0) > 0 && (
            <div className={FACT}>
              <dt>After the session</dt>
              <dd className="text-right font-semibold">{units(day.after ?? 0)}</dd>
            </div>
          )}
          {day.volume !== null && (
            <div className={FACT}>
              <dt>The day's volume, as the exchange counts it</dt>
              <dd className="text-right font-semibold">{units(day.volume)}</dd>
            </div>
          )}
        </dl>
        {day.gaps.length > 0 && (
          <ul className="flex flex-col gap-1 text-sm font-medium text-[color:var(--text-secondary)]">
            {day.gaps.map((gap) => (
              <li key={gap.from_ms}>{gapWords(gap)}</li>
            ))}
          </ul>
        )}
        <section className="flex flex-col gap-1.5">
          <h3 className="text-[0.9375rem] font-bold">Reading the footprint</h3>
          <p className="text-sm font-medium text-[color:var(--text-secondary)]">
            Each cell is sold x bought, in quantity: 1.2K is 1,200. The framed row had the most
            volume. A filled cell with a small triangle is an imbalance: one side at least{' '}
            {IMBALANCE_RATIO} times the other, one row apart, and no small volume.
          </p>
        </section>
        {row !== null && (
          <fieldset className="flex flex-col gap-1.5">
            <legend className="mb-1.5 text-[0.9375rem] font-bold">Rows, in rupees</legend>
            <div className="flex flex-wrap gap-1.5">
              {chip(`As fits (${high(shown)})`, null)}
              {WIDTHS.slice(0, 6).map((by) => chip(high(by), by))}
            </div>
          </fieldset>
        )}
      </div>
    </BottomSheet>
  )
}
