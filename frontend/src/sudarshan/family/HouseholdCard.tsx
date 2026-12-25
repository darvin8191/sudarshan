// SUDARSHAN v0.28.0 (M7.41): the household's net worth on the member's Portfolio page, there only for a
// member the owner switched it on for. One figure at the last close that has every part, never the
// figure of the moment, and never what it is made of. It is hidden with the member's profit and
// loss, and without the trading account's cash while their funds are hidden: both said here.
import { useQuery } from '@tanstack/react-query'
import { formatRupees } from '@/sudarshan/dashboard/format'
import { FamilyError, familyApi } from './api'
import { dateOf } from './bits'
import { useSay } from './lang'
import { useFamilyMeOptional, useShows } from './session'
import type { Household, Language } from './types'
import { wordsOf } from './useSend'

/** An open screen reads it again, as every part the owner can switch off: what he took back, or
 *  hid with their profit and loss, is gone within a minute though nobody touches the phone. */
export const HOUSEHOLD_REREAD_MS = 60_000

const LINE = 'text-sm font-medium text-[color:var(--text-secondary)]'

function dayOf(day: number, language: Language | undefined): string {
  return new Intl.DateTimeFormat(`${language === 'gu' ? 'gu' : 'en'}-IN-u-nu-latn`, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(dateOf(day))
}

function Figure({ view }: { view: Household }) {
  const say = useSay()
  const language = useFamilyMeOptional()?.member.language
  if (view.hidden.includes('pnl')) return <p className={LINE}>{say('householdNoPnl')}</p>
  if (view.state === 'off') return <p className={LINE}>{say('householdOff')}</p>
  if (view.state === 'down') return <p className={LINE}>{say('goalsDown')}</p>
  if (view.total_paise === null || view.day === null) {
    return <p className={LINE}>{say('householdNone')}</p>
  }
  return (
    <>
      <p
        data-testid="household-total"
        className="sd-display text-[min(2rem,7.4vw)] leading-[1.05] font-bold whitespace-nowrap tabular-nums"
      >
        {formatRupees(view.total_paise / 100)}
      </p>
      <p className={LINE}>{say('householdAt', { day: dayOf(view.day, language) })}</p>
      {!view.with_cash && <p className={LINE}>{say('householdNoCash')}</p>}
    </>
  )
}

function Card() {
  const say = useSay()
  const read = useQuery({
    queryKey: ['family', 'household'],
    queryFn: ({ signal }) => familyApi.household(signal),
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: HOUSEHOLD_REREAD_MS,
  })
  // A read that failed keeps the figure, which has its day beside it. One that says it is not
  // shared any more does not: nothing of it stays until the session is read again.
  const taken = read.error instanceof FamilyError && read.error.code === 'not_shared'
  return (
    <section
      aria-labelledby="sd-family-household"
      data-testid="household"
      className="flex flex-col gap-2 rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]"
    >
      <h2
        id="sd-family-household"
        className="text-[0.84375rem] font-semibold text-muted-foreground"
      >
        {say('householdTitle')}
      </h2>
      {read.data && !taken ? (
        <Figure view={read.data} />
      ) : (
        <p className={LINE}>
          {read.isPending ? say('householdReading') : wordsOf(read.error, say)}
        </p>
      )}
    </section>
  )
}

/** The card, for a member it is switched on for; for anyone else nothing is there or asked. */
export function HouseholdCard() {
  return useShows().household ? <Card /> : null
}
