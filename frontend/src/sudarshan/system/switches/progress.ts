// SUDARSHAN (M20.8, D25): what a card says while its change runs on the server. Pure: each read of
// the state goes in, what to show comes out. The change can take the app away with it, so a read
// that fails is part of it and not an error; the answer waits in a file of the server's own.
import type { FeaturesState, RunningChange, Way } from '@/api/switches'

export interface Track {
  id: string
  switch: string
  to: Way
  text: string
  /** Since when reads have said nothing of this change, in ms; null while they do. */
  quietSince: number | null
  /** Set once it is over: whether it is as asked. */
  done: { ok: boolean } | null
}

export interface Read {
  /** The state, or null for a read that failed. */
  state: FeaturesState | null
  /** When, in ms. */
  at: number
}

export const STARTING = 'The server is about to start.'
export const WORKING = 'The server is working on it.'
export const RESTARTING =
  'SUDARSHAN is restarting, or this phone is offline. This page asks again by itself.'
export const NO_ANSWER =
  'No answer came from the server. This page shows what its settings say now. Try again; if it happens again, have the server looked at.'
/** How long reads may say nothing of a change before the page gives it up. */
export const QUIET_MS = 45_000

export function begin(id: string, name: string, to: Way): Track {
  return { id, switch: name, to, text: STARTING, quietSince: null, done: null }
}

const from = (change: RunningChange): Track => ({
  ...begin(change.id, change.switch, change.to),
  text: change.text,
  done: change.step === 'not_taken' ? { ok: false } : null,
})

/** The next thing to show after a read. */
export function follow(track: Track | null, read: Read): Track | null {
  const running = read.state?.change ?? null
  if (!track || track.done) {
    // Another phone's change, or this one's from before the page was opened again.
    return running && running.id !== track?.id ? from(running) : track
  }
  if (!read.state) return { ...track, text: RESTARTING, quietSince: null }
  const answer = read.state.last.find((one) => one.id === track.id)
  if (answer) return { ...track, text: answer.text, quietSince: null, done: { ok: answer.ok } }
  if (running?.id === track.id) return from(running)
  // Between two of the server's files for a moment; for longer, something went wrong there.
  const quietSince = track.quietSince ?? read.at
  if (read.at - quietSince >= QUIET_MS) {
    return { ...track, text: NO_ANSWER, quietSince, done: { ok: false } }
  }
  return { ...track, text: WORKING, quietSince }
}
