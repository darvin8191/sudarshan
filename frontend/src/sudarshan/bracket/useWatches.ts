import { useQuery } from '@tanstack/react-query'
import { readWatches } from './api'
import { useWatchStage } from './stage'
import type { Watch, WatchedPosition, WatchState } from './types'

export const WATCHES_KEY = ['sudarshan', 'bracket', 'state'] as const
/** While a sheet is open: the server's own state, on this server; Upstox is asked nothing. */
export const READ_EVERY_MS = 3_000
/** An answer this much older than the next one was due says nothing about now. */
const OLD_AFTER_MS = 12_000

/**
 * What the server watches, read while something shows it, and not at all while the setting is
 * off. Two things keep an earlier answer from being said to be so now: `problem`, why it could
 * not be read (a phone without a connection included), and `old`, the last answer is from before
 * the phone was locked or the page was away, and the next one is on its way.
 */
export function useWatches(wanted: boolean, everyMs: number = READ_EVERY_MS) {
  const on = useWatchStage() !== 'off' && wanted
  const query = useQuery<WatchState | null, Error>({
    queryKey: WATCHES_KEY,
    queryFn: ({ signal }) => readWatches(signal),
    enabled: on,
    refetchInterval: on ? everyMs : false,
    refetchOnWindowFocus: true,
    staleTime: 0,
    retry: false,
    networkMode: 'always', // offline it must fail and say so, not wait in silence
  })
  // Read here so that a new request redraws the page: that is when an old answer is noticed.
  const asking = query.isFetching
  const old = asking && Date.now() - query.dataUpdatedAt > everyMs + OLD_AFTER_MS
  return {
    state: on ? (query.data ?? null) : null,
    problem: on && query.isError ? query.error.message : null,
    old: on && query.data !== undefined && old,
  }
}

const same = (watch: Watch, position: WatchedPosition, sandbox: boolean): boolean =>
  watch.book === (sandbox ? 'sandbox' : 'live') &&
  watch.exchange === position.exchange &&
  watch.symbol === position.symbol &&
  watch.product === position.product

/** The open watch of a position, and the last one that ended. */
export function watchOf(
  state: WatchState | null,
  position: WatchedPosition,
  sandbox: boolean
): { open: Watch | null; ended: Watch | null } {
  return {
    open: state?.watches.find((watch) => same(watch, position, sandbox)) ?? null,
    ended: state?.ended.find((watch) => same(watch, position, sandbox)) ?? null,
  }
}
