// SUDARSHAN M7.41: the Net worth view, `/portfolio?view=networth`: what the household holds less what
// it owes, for the family, one member, or the owner alone. The service names the parts (the Upstox
// account and each member's part of every tab in use) and sees that no share or loan is in two of
// them (sudarshan/portfolio/networth.py); this view adds them up as ticks arrive (networth.ts, held
// to the service by shared vectors), so each part is the figure of its own page. A part that could
// not be read is named over the figure and left out of it. Owner's page only.
import { useQuery } from '@tanstack/react-query'
import { ChevronRight, FlaskConical, RefreshCw, TriangleAlert } from 'lucide-react'
import { useCallback, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { useThemeStore } from '@/stores/themeStore'
import { holdingsMayChange, useBookSync } from '@/sudarshan/books/useBookSync'
import { formatAmount } from '@/sudarshan/dashboard/format'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { PortfolioError, portfolioCall, problemOf } from '../api'
import { clockOfInstant } from '../days'
import { SameShares } from '../risk/RiskView'
import { Signed } from '../Signed'
import { Segments } from '../StubViews'
import { NAV_PENDING_NOTE, TODAY_WORDS } from '../statusWords'
import { PORTFOLIO_KEY } from '../tab/ActivityTab'
import { rupeesText } from '../tab/format'
import { Loans, UnpricedNote } from '../tab/SummaryTiles'
import {
  ASSET_CLASS_LABELS,
  type NetWorthFigures,
  type NetWorthPart,
  type NetWorthReport,
} from '../types'
import { ANALYZE_WORDS } from '../upstox/UpstoxTab'
import { EVENT_MAX_AGE_S, HOLDINGS_RESYNC_MS } from '../upstox/useUpstoxBook'
import { useTabLive } from '../useTabLive'
import { NetWorthLine } from './NetWorthLine'
import { agesOf, counted, figures, inTwoTabs, listed, partsNow, rowsOf } from './networth'

export const NETWORTH_KEY = [...PORTFOLIO_KEY, 'networth'] as const
const WHOSE = ['family', 'member', 'personal'] as const
type Whose = (typeof WHOSE)[number]
const WHOSE_LABELS: Record<Whose, string> = {
  family: 'Family',
  member: 'Member',
  personal: 'Personal',
}
export const NO_MEMBER =
  'No other member has an account yet. When you add an entry to a tab, choose New account and its member; it then shows here.'
export const NOT_ONE = 'Not one member’s'

const CARD = 'rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]'
const LABEL = 'text-xs font-semibold text-muted-foreground'
const NOTE = 'text-[0.78125rem] font-medium text-[color:var(--text-secondary)]'
const BUTTON =
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] border border-[color:var(--border-strong)] bg-card px-4 text-[0.9375rem] font-semibold text-[color:var(--brand)] outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50'
/** The sums of a tab that net worth does not read. */
const NOTHING = {
  realised_paise: 0,
  income_paise: 0,
  fees_paise: 0,
  money_in_paise: 0,
  money_out_paise: 0,
  closed_today_paise: 0,
  closed_today_base_paise: 0,
  liabilities_paise: 0,
}

function Today({ found, stale }: { found: NetWorthFigures; stale: boolean }) {
  const { today } = found
  const left = today.unknown + found.sold_unknown
  return (
    <div className="flex flex-col gap-px border-t border-[color:var(--divider)] pt-3">
      <span className={LABEL}>Today’s change</span>
      {today.state === 'ok' && today.paise !== null ? (
        <span className="text-[1.0625rem] font-bold">
          <Signed paise={today.paise} stale={stale} />
        </span>
      ) : (
        <span className="text-[0.9375rem] font-semibold text-[color:var(--text-secondary)]">
          {today.state === 'none' ? 'Nothing here changes with the day' : TODAY_WORDS[today.state]}
        </span>
      )}
      {left > 0 && today.state === 'ok' && (
        <span className={NOTE}>
          Without {left} holding{left === 1 ? '' : 's'} whose change is not known yet.
        </span>
      )}
      {today.pending > 0 && <span className={NOTE}>{NAV_PENDING_NOTE}</span>}
    </div>
  )
}

function Kinds({ found }: { found: NetWorthFigures }) {
  if (found.kinds.length === 0 && found.loans_paise === 0) return null
  const share = (paise: number) =>
    found.assets_paise > 0 ? Math.max(0, (paise / found.assets_paise) * 100) : 0
  return (
    <section aria-label="By kind" className={cn(CARD, 'flex flex-col gap-2.5')}>
      <h3 className="text-base font-bold">What it is held in</h3>
      <ul className="flex flex-col gap-2.5">
        {found.kinds.map((kind) => (
          <li key={kind.key || 'none'} className="flex flex-col gap-1">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
              <span className="min-w-0 font-medium break-words">
                {kind.key === '' ? 'Not classified' : ASSET_CLASS_LABELS[kind.key]}
              </span>
              <span className="ml-auto font-semibold whitespace-nowrap">
                {rupeesText(kind.paise)}{' '}
                <span className="font-medium text-[color:var(--text-secondary)]">
                  {formatAmount(share(kind.paise), 1)}%
                </span>
              </span>
            </div>
            <div className="h-2 rounded-full bg-[color:var(--divider)]">
              <div
                className="h-2 rounded-full bg-[color:var(--brand)]"
                style={{ width: `${Math.min(100, share(kind.paise))}%` }}
              />
            </div>
          </li>
        ))}
      </ul>
      {found.kinds.some((kind) => kind.key === '') && (
        <p className={NOTE}>
          Give an Upstox share its class under Upstox, Allocation. SUDARSHAN does not guess it.
        </p>
      )}
      {found.loans_paise > 0 && (
        <div className="flex flex-wrap items-baseline justify-between gap-x-3 border-t border-[color:var(--divider)] pt-2.5 text-sm">
          <span className="font-medium">Less loans</span>
          <span className="ml-auto font-semibold whitespace-nowrap">
            {rupeesText(-found.loans_paise)}
          </span>
        </div>
      )}
    </section>
  )
}

function PartRow({
  part,
  read,
  live,
  tickAt,
  who,
  onOpen,
}: {
  part: NetWorthPart
  read: NetWorthPart
  live: boolean
  /** When the newest tick came. */
  tickAt: number | null
  /** The member's name, in the family's list. */
  who: string | null
  onOpen: () => void
}) {
  const own = figures([part])
  const cash = part.cash
  return (
    <li className="flex flex-col gap-1.5 border-t border-[color:var(--divider)] py-2 first:border-t-0">
      <button
        type="button"
        onClick={onOpen}
        aria-label={`Open ${part.key === 'tab' ? part.name : 'Upstox'}`}
        className="flex min-h-12 w-full items-center gap-2 rounded-lg text-left outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
      >
        <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-3">
          <span className="min-w-0 text-[0.9375rem] font-semibold break-words">
            {part.name}
            {who !== null && (
              <span className="font-medium text-[color:var(--text-secondary)]"> · {who}</span>
            )}
          </span>
          <span className="ml-auto text-[0.9375rem] font-bold whitespace-nowrap">
            {counted(part) ? (
              rupeesText(own.assets_paise)
            ) : (
              <span className="text-[color:var(--warning-text)]">Not known</span>
            )}
          </span>
        </span>
        <ChevronRight
          aria-hidden="true"
          className="size-4 shrink-0 text-[color:var(--text-tertiary)]"
        />
      </button>
      {agesOf(part, live, read.rows, tickAt).map((age, _, all) => (
        <p
          key={age.words}
          className="flex flex-wrap justify-between gap-x-3 text-xs text-[color:var(--text-secondary)]"
        >
          <span>{age.words}</span>
          {all.length > 1 && <span className="ml-auto">{rupeesText(age.paise)}</span>}
        </p>
      ))}
      {cash !== null && ((cash.held_paise ?? 0) > 0 || cash.unsettled_paise !== 0) && (
        <p className="text-xs text-[color:var(--text-secondary)]">
          Free {rupeesText(cash.free_paise)}
          {(cash.held_paise ?? 0) > 0 &&
            `; held as margin ${rupeesText(cash.held_paise as number)}`}
          {cash.unsettled_paise !== 0 &&
            `; profit not settled yet ${rupeesText(cash.unsettled_paise)}`}
        </p>
      )}
      {part.note && (
        <p className="flex items-start gap-1.5 text-xs font-semibold text-[color:var(--warning-text)]">
          <TriangleAlert aria-hidden="true" className="mt-px size-3.5 shrink-0" />
          {part.note}
        </p>
      )}
      <Loans loans={part.loans} />
    </li>
  )
}

function Figures({
  report,
  whose,
  memberId,
  canChoose,
  onOpenTab,
  onSaved,
  isOpen,
}: {
  report: NetWorthReport
  whose: Whose
  /** Whose parts are counted; null is the family. */
  memberId: number | null
  canChoose: boolean
  onOpenTab: (tab: number | null) => void
  onSaved: () => void
  isOpen: (exchange: string) => boolean | null
}) {
  const rows = useMemo(() => rowsOf(report.parts), [report.parts])
  const live = useTabLive({ rows, fixed: NOTHING, readAt: report.read_at, marketOpen: isOpen })
  const parts = useMemo(() => partsNow(report.parts, live.rows), [report.parts, live.rows])
  const found = useMemo(() => figures(parts, memberId), [parts, memberId])
  const mine = parts.map((part, at) => ({ part, read: report.parts[at] })).filter(
    ({ part }) => memberId === null || part.member_id === memberId
  ) // biome-ignore format: one rule
  const nameOf = (id: number | null) =>
    id === null ? NOT_ONE : (report.members.find((one) => one.id === id)?.name ?? NOT_ONE)
  const without = found.missing.length > 0 ? listed(found.missing) : null
  const stale = live.line.kind === 'delayed' && live.line.stale
  const moves = mine.some(({ part }) => part.rows.some((row) => row.asset.kind === 'listed'))
  const unassigned = report.parts
    .filter((part) => part.member_id === null)
    .reduce(
      (sum, part) => sum + part.loans.reduce((all, loan) => all + loan.outstanding_paise, 0),
      0
    )
  const line = report.lines.find((one) => one.member_id === memberId)?.points ?? []
  const twice = inTwoTabs(mine.map(({ part }) => part))
  const typed = mine.some(({ part }) => part.rows.some((row) => row.asset.kind === 'manual'))
  return (
    <>
      <section aria-label="Net worth" className={cn(CARD, 'flex flex-col gap-3')}>
        <div className="flex flex-col gap-px">
          {without === null ? (
            <span className={LABEL}>Net worth</span>
          ) : (
            <span
              role="alert"
              className="flex items-start gap-1.5 text-sm font-bold text-[color:var(--warning-text)]"
            >
              <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              Without {without}, which could not be read
            </span>
          )}
          <span
            className={cn(
              // One line on the narrowest phone, crores and Larger text included.
              'sd-display text-[min(2rem,7.4vw)] leading-[1.15] font-semibold whitespace-nowrap',
              stale && 'text-muted-foreground'
            )}
          >
            {rupeesText(found.net_paise)}
          </span>
          {found.loans_paise > 0 && (
            <span className={NOTE}>
              Holds {rupeesText(found.assets_paise)}, owes {rupeesText(found.loans_paise)}
            </span>
          )}
        </div>
        <Today found={found} stale={stale} />
        <UnpricedNote count={found.unpriced} />
        {moves && <LiveLine line={live.line} now={live.now} />}
      </section>
      <Kinds found={found} />
      {memberId === null && found.members.length > 1 && (
        <section aria-label="By member" className={cn(CARD, 'flex flex-col gap-1')}>
          <h3 className="text-base font-bold">By member</h3>
          <dl className="flex flex-col divide-y divide-[color:var(--divider)]">
            {found.members.map((one) => (
              <div
                key={one.member_id ?? 'none'}
                className="flex flex-wrap items-baseline justify-between gap-x-3 py-2 text-[0.9375rem]"
              >
                <dt className="min-w-0 break-words">{nameOf(one.member_id)}</dt>
                <dd className="ml-auto font-semibold whitespace-nowrap">
                  {rupeesText(one.net_paise)}
                </dd>
                {one.loans_paise > 0 && (
                  <dd className="w-full text-xs text-[color:var(--text-secondary)]">
                    Holds {rupeesText(one.assets_paise)}, owes {rupeesText(one.loans_paise)}
                  </dd>
                )}
              </div>
            ))}
          </dl>
          {unassigned > 0 && (
            <p className={NOTE}>
              A loan of a tab with several members’ accounts is no one member’s: only the family’s
              figure has it.
            </p>
          )}
        </section>
      )}
      <section aria-label="Over time" className={cn(CARD, 'flex flex-col gap-2')}>
        <h3 className="text-base font-bold">Over time</h3>
        <NetWorthLine
          points={line}
          today={report.today}
          nowPaise={without === null ? found.net_paise : null}
          typed={typed}
        />
      </section>
      <section aria-label="Parts" className={cn(CARD, 'flex flex-col gap-1')}>
        <h3 className="text-base font-bold">What is counted</h3>
        {mine.length === 0 ? (
          <p className="text-sm text-[color:var(--text-secondary)]">Nothing is entered here yet.</p>
        ) : (
          <ul className="flex flex-col">
            {mine.map(({ part, read }) => (
              <PartRow
                key={`${part.key}:${part.tab_id}:${part.member_id}`}
                part={part}
                read={read}
                live={live.line.kind === 'live'}
                tickAt={live.lastTickAt}
                who={whose === 'family' && part.key === 'tab' ? nameOf(part.member_id) : null}
                onOpen={() => onOpenTab(part.tab_id)}
              />
            ))}
          </ul>
        )}
        {twice.length > 0 && (
          <p data-testid="networth-twice" className={NOTE}>
            {listed(twice)} {twice.length === 1 ? 'is' : 'are'} in more than one of your tabs and
            counted in each, because each tab counts as another account.
          </p>
        )}
        <p className={NOTE}>
          Your tabs were read at {clockOfInstant(report.read_at)}. Tap a part to open it.
        </p>
      </section>
      {canChoose && report.shared.length > 0 && whose !== 'member' && (
        <SameShares
          upstox={{
            shared: report.shared,
            same_tabs: report.same_tabs,
            other_fund_tabs: report.other_fund_tabs,
            settings_version: report.settings_version,
          }}
          onSaved={onSaved}
        />
      )}
      {!canChoose &&
        report.shared.map((one) => (
          <p key={`${one.kind ?? 'share'}-${one.tab_id}`} className={NOTE}>
            {one.words}
          </p>
        ))}
      <section aria-label="Not counted" className={cn(CARD, 'flex flex-col gap-1.5')}>
        <h3 className="text-base font-bold">What is not counted</h3>
        {report.not_counted.map((words) => (
          <p key={words} className="text-sm text-[color:var(--text-secondary)]">
            {words}
          </p>
        ))}
      </section>
    </>
  )
}

export function NetWorthView({
  canChoose,
  onOpenTab,
}: {
  /** The owner's settings are on (the insights switch): the choice on a shared share is offered. */
  canChoose: boolean
  onOpenTab: (tab: number | null) => void
}) {
  const [whose, setWhose] = useState<Whose>('family')
  const [picked, setPicked] = useState<number | null>(null)
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const analyzer = useThemeStore((s) => s.appMode) === 'analyzer'
  const day = useIstDay()
  const { isOpen, anyOpen } = useMarketOpen(market)
  const maxAge = useRef<number | undefined>(undefined)
  const query = useQuery({
    queryKey: NETWORTH_KEY,
    queryFn: async ({ signal }): Promise<NetWorthReport> => {
      const asked = maxAge.current
      maxAge.current = undefined
      const result = await portfolioCall('networth', { max_age: asked }, signal)
      if (!result.enabled) {
        throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
      }
      return result.data
    },
    retry: false,
    staleTime: 0,
    refetchOnWindowFocus: false,
  })
  // Between reads only ticks move a figure; a share that was bought or sold is read again, and so are
  // the holdings when Upstox says that they changed (D27), no older than two seconds.
  const { refetch } = query
  const read = useCallback(() => {
    maxAge.current = EVENT_MAX_AGE_S
    return refetch()
  }, [refetch])
  useBookSync(read, {
    events: ['order_update'],
    books: ['holdings'],
    resyncMs: HOLDINGS_RESYNC_MS,
    marketOpen: anyOpen,
    accept: holdingsMayChange,
  })
  const report = query.data
  const others = report?.members.filter((one) => one.id !== report.owner_id) ?? []
  const chosen = others.find((one) => one.id === picked) ?? others[0] ?? null
  const memberId =
    whose === 'family'
      ? null
      : whose === 'personal'
        ? (report?.owner_id ?? null)
        : (chosen?.id ?? null)
  const problem = query.error ? problemOf(query.error) : null
  return (
    <div className="flex flex-col gap-3">
      <MarketCalendarSource key={day} onChange={setMarket} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="sd-display text-[1.375rem] leading-tight font-bold">Net worth</h2>
        <button type="button" className={BUTTON} onClick={() => void query.refetch()}>
          <RefreshCw aria-hidden="true" className="size-4" />
          Read again
        </button>
      </div>
      <Segments
        views={WHOSE}
        labels={WHOSE_LABELS}
        value={whose}
        onChange={setWhose}
        name="Whose net worth"
        wrap
      />
      {whose === 'member' && others.length > 1 && (
        <label className="flex flex-col gap-1.5">
          <span className="text-sm font-semibold text-[color:var(--text-secondary)]">Member</span>
          <select
            className="min-h-12 rounded-[0.875rem] border border-[color:var(--border-strong)] bg-card px-3 text-[0.9375rem]"
            value={chosen?.id ?? ''}
            onChange={(e) => setPicked(Number(e.target.value))}
          >
            {others.map((one) => (
              <option key={one.id} value={one.id}>
                {one.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {whose === 'member' && others.length === 1 && (
        <p className="text-[0.9375rem] font-semibold">{others[0].name}</p>
      )}
      {analyzer && (
        <p className="flex items-center gap-2 rounded-[0.875rem] border border-[color:var(--sandbox-border)] bg-[color:var(--sandbox-tint)] px-3 py-2 text-sm font-medium text-[color:var(--sandbox-ink)]">
          <FlaskConical aria-hidden="true" className="size-4 shrink-0" />
          {ANALYZE_WORDS}
        </p>
      )}
      {problem !== null && (
        <p
          aria-live="polite"
          className={cn(CARD, 'text-sm font-medium text-[color:var(--warning-text)]')}
        >
          {problem.message}
          {report !== undefined && ' The figures below are from the read before.'}
        </p>
      )}
      {report === undefined ? (
        problem === null && (
          <p className={cn(CARD, 'text-sm text-[color:var(--text-secondary)]')} aria-live="polite">
            Adding up your accounts and tabs.
          </p>
        )
      ) : whose === 'member' && chosen === null ? (
        <p className={cn(CARD, 'text-sm text-[color:var(--text-secondary)]')}>{NO_MEMBER}</p>
      ) : (
        <Figures
          report={report}
          whose={whose}
          memberId={memberId}
          canChoose={canChoose}
          onOpenTab={onOpenTab}
          onSaved={() => void query.refetch()}
          isOpen={isOpen}
        />
      )}
    </div>
  )
}
