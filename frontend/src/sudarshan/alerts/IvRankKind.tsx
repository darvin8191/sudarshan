/**
 * The fields of an alert on NIFTY's or BANKNIFTY's own IV rank (M10.2, D9): India VIX's (VixRankKind.tsx),
 * and where the index's own IV stood at the last daily record, read once as the kind is picked, with how
 * many of the year's days were worked out from closing prices. The alert itself is judged on ticks.
 */
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import { useRecordedIv } from '@/sudarshan/options/useRecordedIv'
import type { KindFieldsProps } from './fields'
import { type IvRankForm, isKept, standsWords } from './ivRank'
import { RankFields, STANDS } from './VixRankKind'

export function IvRankKind(props: KindFieldsProps<IvRankForm>) {
  const { own, instrument } = props
  const kept = instrument != null && isKept(instrument.symbol, instrument.exchange)
  const name = kept ? instrument.symbol.toUpperCase() : ''
  const read = useRecordedIv(name, kept ? 'NSE_INDEX' : '', 0)
  const today = useIstDay()
  const words = kept ? standsWords(name, read, today, own) : null
  return (
    <RankFields
      {...props}
      legend={kept ? `${name}'s own IV in its last year` : 'IV in its last year'}
    >
      {words !== null && (
        <p data-own-iv="true" className={STANDS}>
          {words}
        </p>
      )}
    </RankFields>
  )
}
