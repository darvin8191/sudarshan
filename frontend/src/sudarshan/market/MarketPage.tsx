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
import { useQuery } from '@tanstack/react-query'
import { memo, useState } from 'react'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import type { MarketOpen } from '@/sudarshan/dashboard/live'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import type { DayFacts } from '@/sudarshan/dashboard/marketPhase'
import { useDayFactsShared } from '@/sudarshan/dashboard/StatusRow'
import { type IndexShares, readIndexShares } from './api'
import { CashCard, CashHistory } from './CashCards'
import { FoCard } from './FoCard'
import { type IndexName, MovesCard } from './MovesCard'
import { useFlows } from './useFlows'
import { useIndexMoves } from './useIndexMoves'
import { monthAwaitedWords } from './words'

const Calendar = memo(MarketCalendarSource)

/** The part of the page that moves with ticks, so a tick draws this card and nothing else. */
function Moves({
  apiKey,
  marketOpen,
  dayFacts,
}: {
  apiKey: string
  marketOpen: MarketOpen
  dayFacts: DayFacts | null
}) {
  const [name, setName] = useState<IndexName>('NIFTY')
  const list = useQuery<IndexShares, Error>({
    queryKey: ['sudarshan-market-index', name],
    queryFn: ({ signal }) => readIndexShares(name, signal),
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  })
  const index = list.data ?? null
  const now = useIndexMoves(apiKey, index, marketOpen, dayFacts)
  return (
    <MovesCard
      name={name}
      onPick={setName}
      index={index}
      failed={list.isError && !list.isFetching ? list.error.message : null}
      onRetry={() => void list.refetch()}
      now={now}
    />
  )
}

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
            <Moves apiKey={access.apiKey} marketOpen={marketOpen} dayFacts={dayFacts} />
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
