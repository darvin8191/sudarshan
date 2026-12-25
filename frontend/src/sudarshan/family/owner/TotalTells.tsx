// SUDARSHAN v0.28.0 (M7.41): what the household's total would tell one member beyond what they see. A
// total less the parts a member is shown is the worth of the parts they are not shown, so the owner
// reads which those are under the switch, before he turns it on and while it is on. Which parts a
// member sees is the portfolio's own answer (`networth_close` with the member): the rule their
// requests go by, not a second copy of it here.
import { useQuery } from '@tanstack/react-query'
import { TriangleAlert } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { NetWorthClose } from '@/sudarshan/portfolio/types'
import type { MemberCard, Privacy } from '../types'
import { totalTellsKey } from './keys'
import { portfolioShares } from './portfolioShares'

export const TELLS_NOTHING = 'It tells them nothing more: they see every part of it already.'
export const TELLS_NO_CLOSE =
  'There is no close with every part of it yet, so they are shown no figure until there is one.'
export const TELLS_UNREAD =
  'What it would give away beyond what they see could not be worked out just now.'
const NAMED = 4

/** The parts in this member's total whose worth they are not shown. One worth nothing gives nothing
 *  away, and the cash is not in the total of a member whose funds are hidden. */
export function untold(close: NetWorthClose, privacy: Privacy): string[] {
  return close.parts
    .filter((part) => part.seen !== true && part.net_paise !== 0)
    .filter((part) => part.key !== 'cash' || privacy.funds)
    .map((part) => part.name)
}

export function tellsWords(names: readonly string[]): string {
  if (names.length === 0) return TELLS_NOTHING
  if (names.length === 1)
    return `With what they see already, it tells them exactly what ${names[0]} comes to, which you have not shown them.`
  const more = names.length - NAMED
  const said = more > 1 ? [...names.slice(0, NAMED), `${more} more`] : names
  const list = `${said.slice(0, -1).join(', ')} and ${said[said.length - 1]}`
  return `With what they see already, it tells them what ${list} come to together, which you have not shown them.`
}

export function TotalTells({ card, on }: { card: MemberCard; on: boolean }) {
  const read = useQuery({
    queryKey: totalTellsKey(card.id),
    queryFn: ({ signal }) => portfolioShares.closing(card.id, signal),
    retry: false,
  })
  if (read.isPending) return null
  const names = read.data ? untold(read.data, card.privacy) : []
  const known = read.data !== undefined && read.data.day !== null
  const warns = on && known && names.length > 0
  return (
    <p
      data-testid="total-tells"
      data-warns={warns ? '' : undefined}
      className={cn(
        'flex items-start gap-2 text-[0.8125rem]',
        warns ? 'text-[color:var(--warning-text)]' : 'text-[color:var(--text-secondary)]'
      )}
    >
      {warns && <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />}
      <span>{!read.data ? TELLS_UNREAD : known ? tellsWords(names) : TELLS_NO_CLOSE}</span>
    </p>
  )
}
