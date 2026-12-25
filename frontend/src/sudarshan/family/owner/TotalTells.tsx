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

/** What is in this member's total and not on their screens: a part they are not shown, and the
 *  loans on a tab they are (their page shows what it holds, never what is owed on it). A part worth
 *  nothing gives nothing away, and the cash is not in the total while their funds are hidden. */
export function untold(close: NetWorthClose, privacy: Privacy): string[] {
  return close.parts
    .filter((part) => part.key !== 'cash' || privacy.funds)
    .flatMap((part) => {
      if (part.seen === true) return part.loans_paise === 0 ? [] : [`the loans on ${part.name}`]
      return part.net_paise === 0 && part.loans_paise === 0 ? [] : [part.name]
    })
}

export function tellsWords(names: readonly string[]): string {
  if (names.length === 0) return TELLS_NOTHING
  const start = 'With this and what they see already, they can work out'
  if (names.length === 1) return `${start} ${names[0]} to the rupee, which you have not shown them.`
  const more = names.length - NAMED
  const said = more > 1 ? [...names.slice(0, NAMED), `${more} more`] : names
  const list = `${said.slice(0, -1).join(', ')} and ${said[said.length - 1]}`
  return `${start} ${list} together, which you have not shown them.`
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
