import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useSocketContext } from '@/components/socket/SocketProvider'
import { type ScreenerError, screenerApi } from './api'
import type { Returns, ReturnsPeriod, RunPush } from './types'

export const RETURNS_KEY = ['sudarshan', 'screener', 'returns'] as const
export const returnsKey = (screenId: number, days: ReturnsPeriod, all: boolean) =>
  [...RETURNS_KEY, screenId, days, all] as const
/** A run of the screen is read again once its pushes have settled for this long. */
export const REREAD_MS = 2_000

/**
 * A screen's After entry figures (M9.20): read when the tab opens, and again 2 s after the
 * screen's own run is pushed (one read for a burst) or after the app's socket connects again
 * (runs may have come while it was away). Never on a timer, never on focus: the figures move only
 * when the screen made an entry or a candle closed with a run.
 */
export function useReturns(screenId: number, days: ReturnsPeriod, all: boolean) {
  const client = useQueryClient()
  const { socket } = useSocketContext()
  const query = useQuery<Returns, ScreenerError>({
    queryKey: returnsKey(screenId, days, all),
    queryFn: ({ signal }) => screenerApi.returns(screenId, { days, all }, signal),
    staleTime: Number.POSITIVE_INFINITY,
    refetchOnMount: 'always',
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
  })

  useEffect(() => {
    if (!socket) return
    let timer: ReturnType<typeof setTimeout> | null = null
    const later = () => {
      if (timer !== null) clearTimeout(timer)
      timer = setTimeout(() => {
        timer = null
        void client.invalidateQueries({ queryKey: [...RETURNS_KEY, screenId] })
      }, REREAD_MS)
    }
    const onRun = (push: RunPush) => {
      if (push?.screen_id === screenId) later()
    }
    socket.on('sudarshan_screener_run', onRun)
    socket.on('connect', later)
    return () => {
      if (timer !== null) clearTimeout(timer)
      socket.off('sudarshan_screener_run', onRun)
      socket.off('connect', later)
    }
  }, [client, socket, screenId])

  return query
}
