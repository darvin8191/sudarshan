/**
 * The way from the option chain to the quick-order screen (D22): shown for the indices it buys,
 * once the owner has turned it on. Off, the chain looks as it always did.
 */
import { Pointer } from 'lucide-react'
import { Link } from 'react-router'
import { indexOf } from './rules'
import { useQuickSettings } from './setting'

export function QuickOrderLink({ underlying, expiry }: { underlying: string; expiry: string }) {
  const { reach } = useQuickSettings()
  const index = indexOf(underlying)
  if (reach === 'off' || index === null) return null
  const query = new URLSearchParams({ u: index.underlying, expiry })
  return (
    <Link
      to={`/quick-order?${query}`}
      className="ml-auto inline-flex min-h-12 items-center gap-1.5 rounded-full border border-input bg-card px-4 text-sm font-semibold whitespace-nowrap text-foreground outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Pointer aria-hidden="true" className="size-4 text-[color:var(--brand)]" />
      Quick order
    </Link>
  )
}
