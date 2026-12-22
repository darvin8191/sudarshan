import { useQuery } from '@tanstack/react-query'
import { Scale } from 'lucide-react'
import type { ScreenerError } from './api'
import { BREADTH_KEY } from './keys'
import { readBreadth } from './push'
import type { Breadth } from './types'

/**
 * The F&O breadth (M9.9): read when the page opens, kept by the service's push at each minute's
 * close and read again after a reconnect, never on a timer. A card on another page can use the
 * same hook beside `useScreenerPush`.
 */
export function useBreadth(enabled: boolean) {
  return useQuery<Breadth, ScreenerError>({
    queryKey: BREADTH_KEY,
    queryFn: ({ signal }) => readBreadth(signal),
    enabled,
    staleTime: 60_000,
    retry: false,
  })
}

/**
 * "F&O breadth at 10:15: 128 of 205 above VWAP, 117 above yesterday's close · ...", the service's
 * own sentence with its time. Nothing at all while no Active screen follows the F&O stocks, or
 * when it could not be read: it is a line beside the page, never a reason to stop on it.
 */
export function BreadthLine({ enabled }: { enabled: boolean }) {
  const { data } = useBreadth(enabled)
  if (!enabled || !data?.line) return null
  return (
    <p
      data-breadth="true"
      className="flex items-start gap-1.5 px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]"
    >
      <Scale aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0">{data.line}</span>
    </p>
  )
}
