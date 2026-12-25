import { useSyncExternalStore } from 'react'

/** The server watch's setting (`SUDARSHAN_BRACKET`, sudarshan/bracket/README.md). */
export type WatchStage = 'off' | 'sandbox' | 'on'

/**
 * As the session facts last said it (components/auth/AuthSync.tsx). The server says nothing at
 * all while the watch is off, so off until it says otherwise, and off again for any other word.
 */
let stage: WatchStage = 'off'
const listeners = new Set<() => void>()

export function noteWatchStage(said: unknown): void {
  const next: WatchStage = said === 'on' || said === 'sandbox' ? said : 'off'
  if (next === stage) return
  stage = next
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useWatchStage(): WatchStage {
  return useSyncExternalStore(subscribe, () => stage)
}

/** Whether the server may watch what the page shows: sandbox positions, or Live ones too. */
export const covers = (stage: WatchStage, sandbox: boolean): boolean =>
  stage === 'on' || (stage === 'sandbox' && sandbox)
