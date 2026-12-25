/**
 * The server's switches for the order features a screen shows (v0.27.0): the picked legs placed
 * together (`SUDARSHAN_LEGS_TOGETHER`, M11.7) and a position converted to another product
 * (`SUDARSHAN_CONVERT_POSITION`, M6.9), as the session facts last said them
 * (components/auth/AuthSync.tsx). Off until they say otherwise, and off again for anything that
 * is not one of the three words. They only decide what is offered: the server checks its own
 * setting on every request.
 */
import { useSyncExternalStore } from 'react'

export type OrderFeature = 'legs_together' | 'convert_position'
export type FeatureStage = 'off' | 'sandbox' | 'on'

let stages: Readonly<Record<OrderFeature, FeatureStage>> = {
  legs_together: 'off',
  convert_position: 'off',
}
const listeners = new Set<() => void>()

const stageOf = (said: unknown): FeatureStage =>
  said === 'on' || said === 'sandbox' ? said : 'off'

export function noteOrderFeatures(said: unknown): void {
  const facts = typeof said === 'object' && said !== null ? (said as Record<string, unknown>) : {}
  const next = {
    legs_together: stageOf(facts.legs_together),
    convert_position: stageOf(facts.convert_position),
  }
  if (
    next.legs_together === stages.legs_together &&
    next.convert_position === stages.convert_position
  )
    return
  stages = next
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Whether a feature may be offered in the mode on screen: `sandbox` only in Analyze mode. */
export function useOrderFeature(feature: OrderFeature, sandbox: boolean): boolean {
  const stage = useSyncExternalStore(subscribe, () => stages[feature])
  return stage === 'on' || (stage === 'sandbox' && sandbox)
}
