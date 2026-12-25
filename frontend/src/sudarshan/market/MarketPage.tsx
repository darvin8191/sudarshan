/**
 * "Market today" (`/market`, D24): what FIIs and DIIs did in the last published session, and what
 * moves NIFTY now. Both answers stand in the first screenful of a phone; the futures and options,
 * the sessions and the months behind them follow.
 *
 * Prices are ticks: the index and its shares are followed only while this page is open. The FII and
 * DII figures come once a day and are not prices; each card names the day they are of, and the last
 * ones this phone was given stay on it while a newer read fails. Reads only: nothing here places,
 * changes or cancels an order.
 */
import { memo, useState } from 'react'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { useDayFactsShared } from '@/sudarshan/dashboard/StatusRow'
import { CashCard, CashHistory } from './CashCards'
import { FoCard } from './FoCard'
import { MovesCard } from './MovesCard'
import { useFlows } from './useFlows'
import { monthAwaitedWords } from './words'

const Calendar = memo(MarketCalendarSource)

export default function MarketPage() {
  const access = usePriceAccess()
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const day = useIstDay()
  const { isOpen: marketOpen } = useMarketOpen(market)
  const dayFacts = useDayFactsShared(day)
  const ready = access.state === 'ready'
  const cash = useFlows('cash', { ready })
  const fo = useFlows('fo', { ready })
  const months = useFlows('months', { ready })
  const now = Date.now()

  return (
    <div className="flex flex-col gap-2.5 md:gap-4">
      <h1 className="sd-display text-[1.75rem] leading-none font-bold md:text-[2rem]">
        Market today
      </h1>
      <Calendar key={day} onChange={setMarket} />
      <AccessNotice access={access} />
      <div className="grid items-start gap-2.5 md:gap-4 lg:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-2.5 md:gap-4">
          <CashCard
            answer={cash.data}
            now={now}
            busy={cash.isFetching}
            onRetry={() => void cash.refetch()}
          />
          {access.apiKey !== null && (
            <MovesCard apiKey={access.apiKey} marketOpen={marketOpen} dayFacts={dayFacts} />
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-2.5 md:gap-4">
          <FoCard
            answer={fo.data}
            now={now}
            busy={fo.isFetching}
            onRetry={() => void fo.refetch()}
          />
          {cash.data?.figures && (
            <CashHistory
              cash={cash.data.figures}
              months={months.data?.figures ?? null}
              monthsNote={
                months.data?.words ??
                (months.data?.awaited ? monthAwaitedWords(months.data.awaited) : null)
              }
              busy={months.isFetching}
              onRetry={months.data?.state === 'signin' ? null : () => void months.refetch()}
            />
          )}
        </div>
      </div>
    </div>
  )
}
