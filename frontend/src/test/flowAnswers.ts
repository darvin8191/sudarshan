/**
 * SUDARSHAN M4.19 (D17): order flow's answers as OpenAlgo's real bridge gave them in front of the real
 * sudarshan-flow, on invented pictures and a fixed clock (src/sudarshan/flow/bridge.answers.json,
 * recorded by sudarshan/tests/test_flow_page_answers.py), and the app's connection as the page uses
 * it. The page's tests answer from these, so they hold the page to the bridge as built.
 */
import type { Mock } from 'vitest'
import recorded from '@/sudarshan/flow/bridge.answers.json'
import {
  type BarsAnswer,
  EVENT_UPDATE,
  type FlowList,
  type FlowState,
  JOIN_EVENT,
  type Update,
} from '@/sudarshan/flow/types'

interface Recorded {
  method: string
  path: string
  status: number
  answer: { status: string; enabled?: boolean; data?: unknown; message?: string; error?: unknown }
}
export const ANSWERS = recorded.answers as unknown as Record<string, Recorded>
export type Name = keyof typeof recorded.answers

export const PUSHES = recorded.pushes as unknown as Update[]
export const barsOf = (name: Name): BarsAnswer =>
  structuredClone(ANSWERS[name].answer.data) as BarsAnswer
export const listOf = (name: Name): FlowList =>
  structuredClone(ANSWERS[name].answer.data) as FlowList

export interface Request {
  method: string
  url: string
  params?: Record<string, unknown>
  data?: Record<string, unknown>
}

/** What a request is answered with: a recorded answer by its name, data in the envelope, or no answer. */
export type Said = Name | { data: unknown } | 'nothing'

/** The web client answering as `pick` says; every request is kept in `asked`. */
export function serve(request: Mock, pick: (asked: Request) => Said | Promise<Said>): Request[] {
  const asked: Request[] = []
  request.mockImplementation(async (config: Request) => {
    asked.push({ ...config, url: config.url.replace('/sudarshan/flow/api', '') })
    const said = await pick(asked[asked.length - 1])
    if (said === 'nothing') throw Object.assign(new Error('Network Error'), { isAxiosError: true })
    if (typeof said === 'object') {
      return { data: { status: 'success', enabled: true, data: structuredClone(said.data) } }
    }
    const { status, answer } = ANSWERS[said]
    if (status < 300) return { data: structuredClone(answer), request: {} }
    throw Object.assign(new Error('refused'), {
      isAxiosError: true,
      response: { status, data: structuredClone(answer), request: {} },
    })
  })
  return asked
}

/** A day as recorded, in another state (the states differ only there). */
export const inState = (name: Name, state: FlowState): { data: BarsAnswer } => ({
  data: { ...barsOf(name), state },
})

/** The app's one connection: `asked` holds each request about the room, answered by `answer`. */
export function flowSocket() {
  const handlers = new Map<string, Set<(...args: unknown[]) => void>>()
  const asked: Array<{ leave: boolean; answer: (ok: boolean) => void }> = []
  const fire = (event: string, ...args: unknown[]) => {
    for (const handler of [...(handlers.get(event) ?? [])]) handler(...args)
  }
  const socket = {
    connected: true,
    /** Joins and leaves are granted at once; a test that wants to answer itself turns this off. */
    grants: true,
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, (handlers.get(event) ?? new Set()).add(handler))
    },
    off(event: string, handler: (...args: unknown[]) => void) {
      handlers.get(event)?.delete(handler)
    },
    emit(event: string, ...args: unknown[]) {
      if (event !== JOIN_EVENT) throw new Error(`unexpected ${event}`)
      const ack = args[args.length - 1] as (said: { ok: boolean }) => void
      const leave = (args[0] as { leave?: boolean } | undefined)?.leave === true
      asked.push({ leave, answer: (ok) => ack({ ok }) })
      if (socket.grants) ack({ ok: true })
    },
  }
  return {
    socket,
    asked,
    push: (update: unknown) => fire(EVENT_UPDATE, update),
    drop: () => {
      socket.connected = false
      fire('disconnect')
    },
    connect: () => {
      socket.connected = true
      fire('connect')
    },
    listeners: () => [...handlers.values()].reduce((sum, set) => sum + set.size, 0),
  }
}
