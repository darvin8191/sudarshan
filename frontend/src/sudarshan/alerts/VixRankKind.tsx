/**
 * The fields of an alert on India VIX's place in its last year (M10.2, D9): the rank or the
 * percentile, the way and the level, and where it stands now by the IV tab's own rules
 * (options/volContext.ts), from the daily closes that tab reads once a day. Each control is 48 dp.
 */
import type { ReactNode } from 'react'
import { Input } from '@/components/ui/input'
import { usePriceAccess } from '@/sudarshan/access'
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import { useDailyCloses } from '@/sudarshan/options/useVolContext'
import { MIN_SESSIONS, VIX, VIX_KEY, yearOf } from '@/sudarshan/options/volContext'
import { BOX, Choices, Field, type KindFieldsProps, marksOf } from './fields'
import { isVix, PLACE_WORDS, placeOf, type VixRankForm } from './vixRank'

/** The rank or the percentile, the way and the level: the same for India VIX and an index's own IV. */
export function RankFields({
  own,
  set,
  errorOf,
  invalid,
  inputId,
  legend,
  children,
}: KindFieldsProps<VixRankForm> & { legend: string; children?: ReactNode }) {
  const bad = own.level !== '' && placeOf(own.level) === null
  const { errorAt, markAt } = marksOf(
    { level: bad ? PLACE_WORDS : null },
    errorOf,
    invalid,
    inputId
  )
  return (
    <>
      <Choices
        legend={legend}
        value={own.what}
        options={[
          { value: 'rank' as const, label: 'Rank' },
          { value: 'percentile' as const, label: 'Percentile' },
        ]}
        onPick={(what) => set({ what }, 'what')}
        error={errorOf('what')}
      />
      <Choices
        legend="Crosses"
        value={own.direction}
        options={[
          { value: 'above' as const, label: 'Above' },
          { value: 'below' as const, label: 'Below' },
          { value: 'either' as const, label: 'Either way' },
        ]}
        onPick={(direction) => set({ direction }, 'direction')}
        error={errorOf('direction')}
      />
      <Field
        id={inputId('level')}
        label={own.what === 'rank' ? 'Rank, 1 to 99' : 'Percentile, 1 to 99'}
        after={errorAt('level')}
      >
        <Input
          id={inputId('level')}
          inputMode="numeric"
          autoComplete="off"
          value={own.level}
          onChange={(event) => set({ level: event.target.value }, 'level')}
          className={BOX}
          {...markAt('level')}
        />
      </Field>
      {children}
    </>
  )
}

export function VixRankKind(props: KindFieldsProps<VixRankForm>) {
  const { own, instrument, price = null } = props
  return (
    <RankFields {...props} legend="India VIX in its last year">
      {instrument && isVix(instrument.symbol, instrument.exchange) && price !== null && (
        <PlaceNow what={own.what} price={price} />
      )}
    </RankFields>
  )
}

const ONLY_VIX = [VIX]

/** "Now 45 at 13.42, of its last 252 sessions (10.12 to 22.40)." Nothing until its year is read. */
function PlaceNow({ what, price }: { what: VixRankForm['what']; price: number }) {
  const { apiKey } = usePriceAccess()
  const today = useIstDay()
  const read = useDailyCloses(apiKey, ONLY_VIX).get(VIX_KEY)
  if (read?.state !== 'ok') return null
  const year = yearOf(read.closes, price, today)
  const place = year.kind === 'placed' ? (what === 'rank' ? year.rank : year.percentile) : null
  const text =
    year.kind === 'few'
      ? `India VIX’s history has ${year.sessions} daily closes, and its place in the year needs ${MIN_SESSIONS}.`
      : `Now ${place ?? 'no rank'} at ${price.toFixed(2)}, of its last ${year.sessions} sessions (${year.low.toFixed(2)} to ${year.high.toFixed(2)}).`
  return <p className={STANDS}>{text}</p>
}

/** The line under the level: where the figure stands. */
export const STANDS = '-mt-2 text-sm font-medium text-[color:var(--text-secondary)]'
