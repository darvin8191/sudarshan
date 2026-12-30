// SUDARSHAN M4.19 (D17): the Order flow page's hooks. The list of instruments and the day shown are
// read through TanStack Query; the day is then carried on by the service's pushes (live.ts) and never
// asked for on a timer. It is read again, from its last closed minute, when a push shows a hole, when
// the connection or the phone comes back, and when the next session's day begins.
import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSocketContext } from '@/components/socket/SocketProvider'
import { type FlowError, flowCall, problemOf, retryable } from './api'
import { type Day, isUpdate, readFrom, withAnswer, withPush } from './day'
import { Holder, holdRoom, type Room, screenName } from './live'
import type { FlowList, Update } from './types'

export const LIST_KEY = ['sudarshan', 'flow', 'list'] as const
export const dayKey = (id: string, day: string | null) =>
  ['sudarshan', 'flow', 'day', id, day ?? 'latest'] as const

/** A page open before the session holds its instrument from this long before the open. */
export const HOLD_AHEAD_MS = 2 * 60_000
/** A read for a hole is not asked for again sooner than this. */
export const REREAD_MS = 2_000
const LONGEST_WAIT_MS = 6 * 3_600_000

const retry = (count: number, error: unknown) => count < 2 && retryable(error)

export function useFlowList() {
  return useQuery({
    queryKey: LIST_KEY,
    queryFn: ({ signal }) => flowCall('instruments_get', undefined, signal),
    retry,
    staleTime: 30_000,
  })
}

/** Save the whole list (one tap, one request, never repeated by itself). */
export function useSaveList() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (args: {
      version: number
      items: Array<{ symbol: string; exchange: string }>
    }): Promise<FlowList> => flowCall('instruments_set', args),
    retry: false,
    onSuccess: (list) => client.setQueryData(LIST_KEY, list),
    onError: (error) => {
      const { code } = problemOf(error, 'write')
      if (code === 'version_conflict' || code === 'not_confirmed') {
        void client.invalidateQueries({ queryKey: LIST_KEY })
      }
    },
  })
}

/** One read of a day, joined to what is held of it, pushes that came meanwhile included. */
async function readDay(
  client: QueryClient,
  id: string,
  asked: string | null,
  signal: AbortSignal
): Promise<Day> {
  const key = dayKey(id, asked)
  const after = readFrom(client.getQueryData<Day>(key) ?? null)
  const answer = await flowCall(
    'bars',
    {
      id,
      ...(asked === null ? {} : { day: asked }),
      ...(after === null ? {} : { after }),
    },
    signal
  )
  return withAnswer(client.getQueryData<Day>(key) ?? null, answer, Date.now(), after)
}

/** When its session begins, by the server's clock: today's that has not begun, else the next one. */
function opensAt(day: Day): number | null {
  if (day.state === 'before') return day.session?.start_ms ?? null
  return day.state === 'closed' ? day.next_ms : null
}

export interface FlowNow {
  day: Day | null
  pending: boolean
  problem: FlowError | null
  room: Room
  refetch(): void
}

/** The day of an instrument as it stands now: `asked` null follows today, else it is a kept day. */
export function useFlowDay(id: string | null, asked: string | null): FlowNow {
  const client = useQueryClient()
  const { socket } = useSocketContext()
  const query = useQuery({
    queryKey: dayKey(id ?? '', asked),
    queryFn: ({ signal }) => readDay(client, id as string, asked, signal),
    enabled: id !== null,
    retry,
    // A kept day does not change; today is carried on by the pushes.
    staleTime: asked === null ? 0 : Number.POSITIVE_INFINITY,
    structuralSharing: false,
  })
  const day = query.data ?? null
  const off = query.error !== null && problemOf(query.error).code === 'off'
  const [room, setRoom] = useState<Room>('unknown')
  const [holdProblem, setHoldProblem] = useState<FlowError | null>(null)
  const [visible, setVisible] = useState(() => document.visibilityState !== 'hidden')

  const lastRead = useRef(Number.NEGATIVE_INFINITY)
  const readAgain = useCallback(
    (which: string) => {
      const key = dayKey(which, null)
      const now = Date.now()
      if (now - lastRead.current < REREAD_MS || client.isFetching({ queryKey: key }) > 0) return
      lastRead.current = now
      void client.invalidateQueries({ queryKey: key })
    },
    [client]
  )

  /** A push, or a hold's answer: joined to the day that is held, which is read again when it must. */
  const take = useCallback(
    (update: Update) => {
      const key = dayKey(update.id, null)
      const held = client.getQueryData<Day>(key)
      if (!held) return
      const next = withPush(held, update, Date.now())
      if (next) client.setQueryData(key, next)
      if (next ? next.lacks !== null : update.day > held.day) readAgain(update.id)
    },
    [client, readAgain]
  )

  // The room, for as long as the page is open and order flow is not off.
  const follows = asked === null && !off
  const shown = useRef(id)
  shown.current = id
  useEffect(() => {
    if (!socket || !follows) return
    const stop = holdRoom(socket, {
      onUpdate: take,
      onRoom: (next, again) => {
        setRoom(next)
        if (again && shown.current !== null) readAgain(shown.current)
      },
    })
    return () => {
      stop()
      setRoom('unknown')
    }
  }, [socket, follows, take, readAgain])

  useEffect(() => {
    const change = () => {
      const now = document.visibilityState !== 'hidden'
      setVisible(now)
      // Timers and the connection stood still while the phone slept.
      if (now && shown.current !== null) readAgain(shown.current)
    }
    document.addEventListener('visibilitychange', change)
    return () => document.removeEventListener('visibilitychange', change)
  }, [readAgain])

  // The hold: while its session is on, and from a little before it begins.
  const [, tick] = useState(0)
  const opens = day ? opensAt(day) : null
  const toOpen = day && opens !== null ? opens - (Date.now() + day.offset) : null
  const trades = day !== null && ['counting', 'waiting', 'no_feed', 'refused'].includes(day.state)
  const due = trades || (toOpen !== null && toOpen <= HOLD_AHEAD_MS)
  const holder = useMemo(
    () =>
      new Holder(
        screenName(),
        (answer) => {
          if (isUpdate(answer)) take(answer)
        },
        setHoldProblem
      ),
    [take]
  )
  useEffect(() => {
    holder.hold(follows && visible && due ? id : null)
  }, [holder, follows, visible, due, id])
  useEffect(() => () => holder.hold(null), [holder])
  useEffect(() => {
    if (toOpen === null || due || id === null || !follows) return
    const timer = setTimeout(
      () => {
        tick((n) => n + 1)
        readAgain(id)
      },
      Math.min(LONGEST_WAIT_MS, toOpen - HOLD_AHEAD_MS + 250)
    )
    return () => clearTimeout(timer)
  }, [toOpen, due, id, follows, readAgain])

  const problem = query.isError ? problemOf(query.error) : follows ? holdProblem : null
  return {
    day,
    pending: query.isPending && id !== null,
    problem,
    room,
    refetch: () => void query.refetch(),
  }
}
