/**
 * One set of legs on its way (M11.7): asked for once, followed until the server has said what
 * became of every leg. Kept outside the screen, so leaving the payoff and coming back (or the
 * sheet closing) loses neither the answer nor the fact that a set is being placed.
 *
 * The request is sent once and never again. While it is on its way, and when its answer is lost,
 * the server's record of the set is asked for each second (`GET .../<request>`): the state of the
 * owner's own orders, not market data. No answer at all is "not confirmed", never "failed".
 */
import { useSyncExternalStore } from 'react'
import { webClient } from '@/api/client'
import {
  answerBody,
  answeredHeld,
  refusalReason,
  thrownOutcome,
} from '@/sudarshan/books/sendOutcome'
import { mayHaveGone, readTold, type SetLeg, type SetTold } from './legsTogether'
import { rememberTraded } from './tradeMemory'

const PATH = '/sudarshan/books/api/legs'
/** How long the answer is waited for, and how long a set with no answer is followed after it. */
export const PLACE_TIMEOUT_MS = 60_000
export const FOLLOW_MS = 1_000
export const FOLLOW_FOR_MS = 150_000

export const NOT_SENT_TEXT = 'Nothing was sent. Reload the page and try again.'
export const LOST_TEXT =
  'No answer came for these legs: some may have gone through. Check Orders before placing any of them again.'

export interface LegsRun {
  /** The set's key (`setKeyOf`). */
  set: string
  request: string
  sandbox: boolean
  /** What was asked. */
  legs: readonly SetLeg[]
  /** `placing` until every leg's result is known; `over`; `refused`, nothing sent; `lost`. */
  state: 'placing' | 'over' | 'refused' | 'lost'
  told: SetTold | null
  /** The server's sentence for a refusal, or what a lost answer means. */
  message: string | null
}

let run: LegsRun | null = null
const listeners = new Set<() => void>()

function commit(next: LegsRun | null): void {
  run = next
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The set last placed, or being placed, whichever legs it is of. */
export function useLegsRun(): LegsRun | null {
  return useSyncExternalStore(subscribe, () => run)
}

/** Forget a set that is over. One still being placed stays. */
export function clearLegsRun(): void {
  if (run && run.state !== 'placing') commit(null)
}

export function resetLegsRunForTests(): void {
  run = null
}

function requestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function')
    return crypto.randomUUID()
  const word = () =>
    Math.floor(Math.random() * 0xffffffff)
      .toString(16)
      .padStart(8, '0')
  return `${word()}-${word()}-${word()}`
}

/** What a set placed, or may have placed, is said before the same legs are placed again. */
function note(set: string, told: SetTold, at = Date.now()): void {
  for (const leg of told.legs) {
    if (mayHaveGone(leg))
      rememberTraded(
        set,
        `${leg.exchange}:${leg.symbol}`,
        leg.state === 'unconfirmed' ? 'unconfirmed' : 'placed',
        at
      )
  }
}

function settle(request: string, change: Partial<LegsRun>): void {
  if (!run || run.request !== request || run.state !== 'placing') return
  const told = change.told ?? run.told
  if (change.state === 'over' && told) note(run.set, told)
  if (change.state === 'lost') {
    if (told) note(run.set, told)
    else
      for (const leg of run.legs)
        rememberTraded(run.set, `${leg.exchange}:${leg.symbol}`, 'unconfirmed')
  }
  commit({ ...run, ...change })
}

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** Ask the server's record until the set is over, or for as long as an answer may still come. */
async function follow(request: string, answered: () => boolean): Promise<void> {
  const until = Date.now() + FOLLOW_FOR_MS
  while (run?.request === request && run.state === 'placing') {
    await pause(FOLLOW_MS)
    if (run?.request !== request || run.state !== 'placing') return
    try {
      const told = readTold((await webClient.get(`${PATH}/${request}`, { timeout: 5_000 })).data)
      if (told?.done) return settle(request, { state: 'over', told })
      if (told && run?.request === request && run.state === 'placing') commit({ ...run, told })
    } catch (error) {
      // No record, though the request has had its answer or its time: nobody can say what went.
      const known = answerBody(error) as { status?: unknown } | undefined
      if (known?.status === 'error' && answered())
        return settle(request, { state: 'lost', message: LOST_TEXT })
    }
    if (Date.now() > until) return settle(request, { state: 'lost', message: LOST_TEXT })
  }
}

/**
 * Ask the server to place this set, once. False when a set is still being placed: nothing is
 * asked. `again`: the owner has read that these legs were placed before and wants them again.
 */
export function placeTogether(
  set: string,
  sandbox: boolean,
  legs: readonly SetLeg[],
  again: boolean
): boolean {
  if (run?.state === 'placing') return false // claimed before anything awaits
  const request = requestId()
  commit({ set, request, sandbox, legs, state: 'placing', told: null, message: null })
  let answered = false
  void (async () => {
    try {
      const body = { request, mode: sandbox ? 'sandbox' : 'live', legs, again }
      const answer = await webClient.post(PATH, body, { timeout: PLACE_TIMEOUT_MS })
      const told = readTold(answer.data)
      if (told?.done) return settle(request, { state: 'over', told })
      if (!told && answeredHeld(answer.data) === null)
        return settle(request, { state: 'refused', message: NOT_SENT_TEXT })
    } catch (error) {
      if (thrownOutcome(error) === 'refused') {
        const said = answerBody(error) as { earlier?: unknown } | undefined
        const earlier = readTold(said?.earlier)
        if (earlier) note(set, earlier, earlier.at) // the next confirmation says so first
        return settle(request, {
          state: 'refused',
          message: refusalReason(error) ?? NOT_SENT_TEXT,
        })
      }
    } finally {
      answered = true
    }
  })()
  void follow(request, () => answered)
  return true
}
