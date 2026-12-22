// SUDARSHAN (M20.8): the System page's card and its level mark, shared by the page and the
// assistant's card (AssistantCard.tsx).
import { CircleCheck, CircleHelp, CircleMinus, OctagonX, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import type { CheckLevel } from '@/api/system'
import { LEVEL_WORDS } from './words'

const CARD = 'rounded-[1.125rem] border bg-card px-4 py-4 shadow-[var(--shadow-card)] md:px-5'
const TITLE = 'flex items-center gap-2 text-[1.0625rem] font-bold'

const LEVEL_ICONS: Record<CheckLevel, { icon: typeof CircleCheck; tone: string }> = {
  fine: { icon: CircleCheck, tone: 'text-[color:var(--live-ink)]' },
  warning: { icon: TriangleAlert, tone: 'text-[color:var(--warning-text)]' },
  failing: { icon: OctagonX, tone: 'text-[color:var(--down)]' },
  unread: { icon: CircleHelp, tone: 'text-[color:var(--text-secondary)]' },
  off: { icon: CircleMinus, tone: 'text-[color:var(--text-secondary)]' },
}

/** A level as an icon and its word, never colour alone. */
export function LevelMark({ level }: { level: CheckLevel }) {
  const { icon: Icon, tone } = LEVEL_ICONS[level] ?? LEVEL_ICONS.unread
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 text-[0.8125rem] font-bold ${tone}`}
      data-level={level}
    >
      <Icon aria-hidden="true" className="size-4" />
      {LEVEL_WORDS[level] ?? LEVEL_WORDS.unread}
    </span>
  )
}

export function Card({
  title,
  icon,
  children,
}: {
  title: string
  icon?: ReactNode
  children: ReactNode
}) {
  return (
    <section className={CARD} aria-label={title}>
      <h2 className={TITLE}>
        {icon}
        {title}
      </h2>
      <div className="mt-2 flex flex-col gap-3">{children}</div>
    </section>
  )
}
