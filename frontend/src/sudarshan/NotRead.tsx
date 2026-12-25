/**
 * What a page of OpenAlgo's could not read, said where its content would be, with Try again (M1.11).
 *
 * These pages drew a failed read as an empty answer: "No strategies yet", "No holidays configured",
 * "Remote MCP is currently disabled", with counts of 0, and a toast that was gone in three seconds.
 * A page now keeps what became of its first read (`FirstRead`) and draws this instead until that
 * read has come once. A later read that fails leaves what is on the page, as before.
 */
import { TriangleAlert } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/** What became of a page's own first read. */
export type FirstRead = 'reading' | 'read' | 'failed'

/** For the state's setter, where a read failed: once something came, a page keeps what it has. */
export const unread = (was: FirstRead): FirstRead => (was === 'read' ? was : 'failed')

export function NotRead({
  onRetry,
  className,
  children,
}: {
  /** Reads it again; while it runs the button says so. */
  onRetry: () => unknown
  className?: string
  /** The sentence: what could not be read. */
  children: ReactNode
}) {
  const [busy, setBusy] = useState(false)
  const again = async () => {
    setBusy(true)
    try {
      await onRetry()
    } finally {
      setBusy(false)
    }
  }
  return (
    <div
      role="alert"
      data-not-read="true"
      className={cn(
        'flex flex-col items-center gap-3 px-4 py-4 text-sm leading-5 font-medium text-foreground',
        className
      )}
    >
      <p className="flex max-w-prose items-start gap-2">
        <TriangleAlert aria-hidden="true" className="size-5 shrink-0 text-[color:var(--down)]" />
        <span>{children}</span>
      </p>
      <Button variant="outline" className="h-12" onClick={again} disabled={busy}>
        {busy ? 'Reading...' : 'Try again'}
      </Button>
    </div>
  )
}
