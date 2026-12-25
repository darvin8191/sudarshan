/**
 * What an option tool of OpenAlgo's could not read, said where its chart would be (M11.5).
 *
 * These pages read the expiries first and then their figures. A failed read of the expiries said
 * nothing at all, and one of the figures left "No OI data available" once its toast had gone, as if
 * the exchange had none. Each page now keeps the sentence and draws this in the chart's place, with
 * Try again.
 */
import type { ReactNode } from 'react'
import { serverSentence } from '@/lib/serverSentence'
import { NotRead } from '@/sudarshan/NotRead'
import { plainWords } from '@/sudarshan/plainWords'

/** A failed read in the words its toast has; `fallback` is the page's own text for it. */
export function toolNotRead(error: unknown, fallback: string): string {
  return plainWords(serverSentence(error, fallback))
}

/** Why there is no expiry to choose: the read failed, or the contract list has none. */
export function noExpiry(underlying: string, read: { error?: unknown; status?: string }): string {
  if (read.status === 'success')
    return `The contract list has no option expiry of ${underlying}. Choose another underlying, or open Master Contract in the menu and download the list again.`
  return toolNotRead(read.error, 'Failed to fetch expiry dates')
}

/** `NotRead` in a chart's place: in the middle of its box, at the top of it on a phone. */
export function ToolNotRead({
  onRetry,
  children,
}: {
  onRetry: () => unknown
  children: ReactNode
}) {
  return (
    <NotRead onRetry={onRetry} className="h-full justify-center max-md:justify-start">
      {children}
    </NotRead>
  )
}
