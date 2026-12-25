import {
  CircleCheck,
  CircleHelp,
  CircleMinus,
  CirclePause,
  Clock,
  type LucideIcon,
  RefreshCw,
} from 'lucide-react'
import type { ReactNode } from 'react'

const MARKS: Record<string, { icon: LucideIcon; tone: string }> = {
  On: { icon: CircleCheck, tone: 'text-[color:var(--live-ink)]' },
  Off: { icon: CircleMinus, tone: 'text-[color:var(--text-secondary)]' },
  'Sandbox only': { icon: CirclePause, tone: 'text-[color:var(--warning-text)]' },
  Changing: { icon: RefreshCw, tone: 'text-[color:var(--text-secondary)]' },
  Waiting: { icon: Clock, tone: 'text-[color:var(--warning-text)]' },
}
const OTHER = { icon: CircleHelp, tone: 'text-[color:var(--text-secondary)]' }

/** A state as an icon and its word, never colour alone. */
export function StateMark({ word }: { word: string }) {
  const { icon: Icon, tone } = MARKS[word] ?? OTHER
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 text-[0.8125rem] font-bold ${tone}`}
      data-state={word}
    >
      <Icon aria-hidden="true" className="size-4" />
      {word}
    </span>
  )
}

/** One card, named by its heading. */
export function Card({
  title,
  aside,
  level = 'h3',
  children,
}: {
  title: string
  aside?: ReactNode
  level?: 'h2' | 'h3'
  children: ReactNode
}) {
  const Heading = level
  return (
    <section
      aria-label={title}
      className="flex flex-col gap-2 rounded-[1.125rem] border bg-card px-4 py-4 shadow-[var(--shadow-card)] md:px-5"
    >
      <div className="flex items-start justify-between gap-3">
        <Heading className="min-w-0 text-[1.0625rem] leading-snug font-bold">{title}</Heading>
        {aside}
      </div>
      {children}
    </section>
  )
}
