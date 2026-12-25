/** One part of the FII and DII figures, shared by the page and the Dashboard's card (D24). */
import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { type FlowAnswer, type FlowPart, keptFigures, readFlows } from './api'

export const FLOWS_KEY = 'sudarshan-market-flows'
/** The server answers from what it holds; it asks Upstox at most once in 15 minutes by itself. */
const FRESH_MS = 60_000

/**
 * The figures this phone was last given at once, then the server's. Read when the page opens or
 * comes back into view, and as soon as a login makes them readable (`ready`), never on a timer:
 * they come once a day.
 */
export function useFlows<P extends FlowPart>(part: P, { ready }: { ready: boolean }) {
  const query = useQuery({
    queryKey: [FLOWS_KEY, part],
    queryFn: ({ signal }) => readFlows(part, signal),
    initialData: (): FlowAnswer<P> | undefined => {
      const figures = keptFigures(part)
      return figures ? { state: 'ok', words: null, awaited: null, figures } : undefined
    },
    initialDataUpdatedAt: 0,
    staleTime: FRESH_MS,
    refetchOnWindowFocus: true,
    retry: false,
  })
  const { refetch } = query
  const waiting = query.data?.state === 'signin'
  // biome-ignore lint/correctness/useExhaustiveDependencies: once for each login, never once for each answer that still says to sign in
  useEffect(() => {
    if (ready && waiting) void refetch()
  }, [ready])
  return query
}
