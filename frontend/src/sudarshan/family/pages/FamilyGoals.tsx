// SUDARSHAN v0.27.0 (M7.34): the goals the account owner shares with a member. Each goal: how far it
// is, by when, and whether it is on track; what it holds, its target and what to add each month
// only where the owner switched the amounts on for that goal. Read only: there is nothing here to
// change a goal with, and what it counts (which tabs, at what assumed return) is not in the answer.
//
// How far a goal is moves with the portfolio, so it is hidden with the member's profit and loss,
// in words and never as 0. It is worked out when the screen opens and once a minute while it is
// open, and the screen says when.
import { useQuery } from '@tanstack/react-query'
import { TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { EmptyCard, LoadingCards, ProblemCard } from '@/sudarshan/books/cards/parts'
import { formatNumber, formatRupees } from '@/sudarshan/dashboard/format'
import { familyApi } from '../api'
import { clockOf, dateOf, NoteLine, todayKey } from '../bits'
import { type Say, useSay } from '../lang'
import { useFamilyMeOptional, useShows } from '../session'
import type { Goal, Language } from '../types'
import { useFamilyScreen } from '../useBook'
import { wordsOf } from '../useSend'

export const GOALS_REREAD_MS = 60_000

const rupees = (paise: number) => formatRupees(paise / 100, { decimals: 0 })

function monthOf(day: number, language: Language | undefined): string {
  return new Intl.DateTimeFormat(`${language === 'gu' ? 'gu' : 'en'}-IN-u-nu-latn`, {
    timeZone: 'UTC',
    month: 'long',
    year: 'numeric',
  }).format(dateOf(day))
}

/** "By December 2030 · 48 months left", or that the date has passed. */
function byWords(goal: Goal, say: Say, language: Language | undefined): string | null {
  if (goal.target_day === null) return null
  const month = monthOf(goal.target_day, language)
  if (goal.target_day < todayKey()) return say('goalPast', { month })
  const left = goal.months_left
  const words =
    left === null
      ? null
      : left === 0
        ? say('goalLastMonth')
        : say(left === 1 ? 'goalOneMonth' : 'goalMonths', { count: formatNumber(left) })
  return [say('goalBy', { month }), words].filter(Boolean).join(' · ')
}

/** Whether it is on track; with its amounts, what to add each month. */
function paceWords(goal: Goal, say: Say): string | null {
  if (goal.on_track === null) return null
  if (goal.on_track) return say('goalOnTrack')
  return goal.monthly_paise !== null && goal.monthly_paise > 0
    ? say('goalAdd', { amount: rupees(goal.monthly_paise) })
    : say('goalNeedsMore')
}

function Warning({ children }: { children: ReactNode }) {
  return (
    <span className="flex items-start gap-1.5 text-[0.8125rem] leading-snug font-semibold text-[color:var(--warning-text)]">
      <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0">{children}</span>
    </span>
  )
}

function GoalCard({
  goal,
  say,
  language,
}: {
  goal: Goal
  say: Say
  language: Language | undefined
}) {
  const by = byWords(goal, say, language)
  const pace = paceWords(goal, say)
  return (
    <li
      data-goal={goal.id}
      className="flex flex-col gap-2 rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]"
    >
      <span className="flex min-w-0 flex-col">
        <span className="text-base leading-tight font-bold break-words">{goal.name}</span>
        {goal.name_alt && (
          <span className="text-sm text-[color:var(--text-secondary)]">{goal.name_alt}</span>
        )}
      </span>
      {goal.percent !== null && (
        <>
          <span className="text-2xl leading-tight font-bold tabular-nums">
            {formatNumber(goal.percent, { maximumFractionDigits: 1 })}%
          </span>
          <div
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.min(100, Math.floor(goal.percent))}
            aria-label={goal.name}
            className="h-2 rounded-full bg-[color:var(--divider)]"
          >
            <div
              className="h-2 rounded-full bg-primary"
              style={{ width: `${Math.min(100, goal.percent)}%` }}
            />
          </div>
        </>
      )}
      {goal.value_paise !== null && goal.target_paise !== null && (
        <span className="text-[0.9375rem] font-semibold tabular-nums" data-testid="goal-amounts">
          {say('goalOf', { value: rupees(goal.value_paise), target: rupees(goal.target_paise) })}
        </span>
      )}
      {by && (
        <span className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
          {by}
        </span>
      )}
      {pace && <span className="text-[0.8125rem] font-semibold">{pace}</span>}
      {goal.percent === null && goal.on_track !== null && (
        // Shared without its amounts: how far it has come is one of them (v0.27.0).
        <span
          className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]"
          data-testid="goal-no-percent"
        >
          {say('goalNoPercent')}
        </span>
      )}
      {goal.problem && <Warning>{say('goalProblem')}</Warning>}
      {goal.partial && !goal.problem && goal.percent !== null && (
        <Warning>{say('goalPartial')}</Warning>
      )}
    </li>
  )
}

export default function FamilyGoals() {
  useFamilyScreen('goals')
  const say = useSay()
  const language = useFamilyMeOptional()?.member.language
  const shared = useShows().goals
  const query = useQuery({
    queryKey: ['family', 'goals'],
    queryFn: ({ signal }) => familyApi.goals(signal),
    enabled: shared,
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: GOALS_REREAD_MS,
  })
  if (!shared) return <EmptyCard title={say('notShared')} />
  if (query.isPending) return <LoadingCards />
  if (query.error && !query.data)
    return <ProblemCard message={wordsOf(query.error, say)} onRetry={() => void query.refetch()} />
  const view = query.data
  if (!view) return null
  return (
    <div className="flex flex-col gap-3">
      <p className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
        {say('goalsLine')}
      </p>
      {view.state !== 'ok' && (
        <NoteLine testId="goals-note" text={say(view.state === 'off' ? 'goalsOff' : 'goalsDown')} />
      )}
      {view.state === 'ok' && view.goals.length === 0 && <EmptyCard title={say('goalsNone')} />}
      {view.goals.length > 0 && view.hidden.includes('pnl') && (
        <NoteLine testId="goals-hidden" text={say('goalsNoPnl')} />
      )}
      {view.goals.length > 0 && (
        <>
          <ul className="flex flex-col gap-2">
            {view.goals.map((goal) => (
              <GoalCard key={goal.id} goal={goal} say={say} language={language} />
            ))}
          </ul>
          <p className="px-1 text-xs font-medium text-[color:var(--text-tertiary)]">
            {say('countedAt', { time: clockOf(view.at) })}
          </p>
        </>
      )}
    </div>
  )
}
