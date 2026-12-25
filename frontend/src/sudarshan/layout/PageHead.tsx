/**
 * The head of a page of SUDARSHAN's own (icon, name, one sentence), and the two states such a
 * page has before there is anything to show: reading, and a read that failed (M1.11).
 *
 * The head is in both. The app bar names no page, so a message with no title over it did not say
 * which page it was on, and a page opened from a Telegram button has nothing behind the phone's
 * Back: a failed read therefore has its Try again and a link to the page before it.
 */
import { Loader2, type LucideIcon, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'

export interface Heading {
  icon: LucideIcon
  title: string
  /** What the page is for, in one sentence. */
  lead: string
}

/** The column these pages are drawn in. */
export const PAGE = 'flex flex-col gap-4 md:mx-auto md:max-w-2xl'

export function PageHead({ page }: { page: Heading }) {
  const { icon: Icon, title, lead } = page
  return (
    <div className="flex flex-col gap-1">
      <h1 className="flex items-center gap-2 text-[1.75rem] leading-none font-bold md:text-[2rem]">
        <Icon aria-hidden="true" className="size-7" />
        {title}
      </h1>
      <p className="text-[0.9375rem] text-[color:var(--text-secondary)]">{lead}</p>
    </div>
  )
}

/** While the page's own read runs, the one after Try again too; `words` for a screen reader. */
export function PageReading({ page, words }: { page: Heading; words: string }) {
  return (
    <div className={PAGE}>
      <PageHead page={page} />
      <output className="flex items-center justify-center py-16">
        <Loader2 className="size-8 animate-spin text-muted-foreground" aria-hidden="true" />
        <span className="sr-only">{words}</span>
      </output>
    </div>
  )
}

/** The page could not be read: what happened (`children`), Try again, and the way back. */
export function PageNotRead({
  page,
  onRetry,
  back = { to: '/dashboard', name: 'Dashboard' },
  children,
}: {
  page: Heading
  onRetry: () => void
  back?: { to: string; name: string }
  children: ReactNode
}) {
  return (
    <div className={PAGE}>
      <PageHead page={page} />
      <p role="alert" className="sd-risk-note">
        <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
        {children}
      </p>
      <Button className="h-12" onClick={onRetry}>
        Try again
      </Button>
      <Link
        to={back.to}
        className="inline-flex h-12 items-center self-start font-semibold text-[color:var(--brand)] underline"
      >
        {`Back to ${back.name}`}
      </Link>
    </div>
  )
}
