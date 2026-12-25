// SUDARSHAN (M20.8, D25): the Features page's routes (blueprints/sudarshan_switches.py). A change
// carries the account password; it is sent, never read back and never kept here.
import { webClient } from './client'

export type Way = 'on' | 'off'

/** One feature the page turns on and off (sudarshan/switches/catalogue.py). */
export interface FeatureSwitch {
  id: string
  /** The heading it stands under. */
  group: string
  title: string
  what: string
  /** Good to know before it is turned on, and what else its turning off does; '' for none. */
  note: string
  off_note: string
  /** Null when the server's files do not say. */
  state: Way | null
  /** What is felt while it changes, a sentence a service. */
  restarts: string[]
  /** SUDARSHAN itself restarts: this page is away for a moment. */
  restarts_app: boolean
  /** Why it cannot be turned that way now; '' when it can. */
  why_not: Record<Way, string>
}

/** A setting the page shows and never changes. */
export interface FixedSetting {
  id: string
  title: string
  state: string
  /** Its own reason; '' for the common one. */
  why: string
}

/** The change that waits or runs on the server, whichever phone asked for it. */
export interface RunningChange {
  id: string
  switch: string
  to: Way
  title: string
  step: string
  text: string
  at: number
}

export interface PastChange {
  id: string
  switch: string
  to: Way
  /** It is as it was asked. */
  ok: boolean
  text: string
  /** Seconds since 1970. */
  at: number
}

export interface InstallStep {
  text: string
  command: string
  /** What it prints when it worked; '' for nothing. */
  see: string
}

export interface FeaturesState {
  /** The owner has installed the server's part of this page. */
  ready: boolean
  /** "15:45" while the market is open, else ''. */
  market_until: string
  switches: FeatureSwitch[]
  fixed: FixedSetting[]
  change: RunningChange | null
  last: PastChange[]
  steps: InstallStep[]
}

export type ChangeAnswer = { id: string } | { refused: string }

const BASE = '/sudarshan/switches/api'
/** The app may be restarting: a read that hangs is given up, and made again. */
const READ_MS = 8_000
const NO_REASON = 'SUDARSHAN did not say why it was refused. Nothing was changed. Try again.'

export const switchesApi = {
  state: async (): Promise<FeaturesState> => {
    const response = await webClient.get<{ data: FeaturesState }>(`${BASE}/state`, {
      timeout: READ_MS,
    })
    const state = response.data?.data
    // A restarting server answers with a page of its own, not with the state.
    if (!Array.isArray(state?.switches)) throw new Error('The state could not be read.')
    return state
  },
  /** Ask for one feature on or off. Every answer but a lost session is read: its sentence shows. */
  change: async (id: string, to: Way, password: string): Promise<ChangeAnswer> => {
    const response = await webClient.post(
      `${BASE}/change`,
      { switch: id, to, password },
      { validateStatus: (status) => status !== 401 }
    )
    const ident = response.data?.data?.id
    if (response.status === 202 && typeof ident === 'string') return { id: ident }
    const message = response.data?.message
    return { refused: typeof message === 'string' && message ? message : NO_REASON }
  },
}
