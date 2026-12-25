/**
 * The most lots one order may carry on an index (D22): the exchange's freeze quantity, which the
 * app keeps for every F&O symbol and gives with the contract (`POST /api/v1/symbol`). Read once
 * for an index and a day; not read, the scalping terminal's own cap stands and the exchange has
 * the last word.
 */
import { useQuery } from '@tanstack/react-query'
import { apiClient } from '@/api/client'
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import type { LegView } from '@/sudarshan/options/model'
import { type Index, lotCap } from './rules'

export async function freezeOf(
  apiKey: string,
  { symbol, exchange }: Pick<LegView, 'symbol' | 'exchange'>
): Promise<number | null> {
  const response = await apiClient.post<{ data?: { freeze_qty?: unknown } }>('/symbol', {
    apikey: apiKey,
    symbol,
    exchange,
  })
  const quantity = Number(response.data?.data?.freeze_qty)
  return Number.isFinite(quantity) && quantity > 1 ? quantity : null
}

export function useLotCap(apiKey: string | null, index: Index, leg: LegView | null): number {
  const day = useIstDay()
  const freeze = useQuery({
    queryKey: ['sd-quick-freeze', index.exchange, index.underlying, day],
    queryFn: () => freezeOf(apiKey ?? '', leg ?? { symbol: '', exchange: '' }),
    enabled: apiKey !== null && leg !== null,
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  })
  return lotCap(leg?.lot ?? null, freeze.data ?? null)
}
