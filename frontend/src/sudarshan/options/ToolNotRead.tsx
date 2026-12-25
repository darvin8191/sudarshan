/**
 * What an option tool of OpenAlgo's could not read, said where its chart would be (M11.5).
 *
 * These pages read the expiries first and then their figures. A failed read of the expiries said
 * nothing at all, and one of the figures left "No OI data available" once its toast had gone, as if
 * the exchange had none. Each page now keeps the sentence and draws this in the chart's place, with
 * Try again.
 */
import { TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { serverSentence } from '@/lib/serverSentence'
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

export function ToolNotRead({ onRetry, children }: { onRetry: () => void; children: ReactNode }) {
  return (
    <div
      role="alert"
      data-tool-not-read="true"
      className="flex h-full flex-col items-center justify-center gap-3 px-4 py-4 text-sm leading-5 font-medium max-md:justify-start"
    >
      <p className="flex max-w-prose items-start gap-2">
        <TriangleAlert aria-hidden="true" className="size-5 shrink-0 text-[color:var(--down)]" />
        <span>{children}</span>
      </p>
      <Button variant="outline" className="h-12" onClick={onRetry}>
        Try again
      </Button>
    </div>
  )
}
