// SUDARSHAN v0.26.0 (M20.6): the switches of one member beyond the books and the lists, on that
// member's sheet (`memberParts.ts`). Each is one share row for this member alone, made and taken
// away at its own version, and works the moment it is tapped: there is no Save. OpenAlgo notes it
// as it passes, and the member's phone shows the part only while both agree.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ownerApi } from '../ownerApi'
import type { MemberCard, Share } from '../types'
import { SHARES_KEY } from './keys'
import { MEMBER_PARTS, type MemberPart, PARTS_NOTE, PARTS_TITLE, PARTS_UNREAD } from './memberParts'
import { SaidLine, SwitchRow, useOnce } from './parts'
import { rowFor } from './shareRules'

export function MemberSwitches({ card }: { card: MemberCard }) {
  const client = useQueryClient()
  const reread = () => client.invalidateQueries({ queryKey: SHARES_KEY })
  const shares = useQuery({
    queryKey: SHARES_KEY,
    queryFn: ({ signal }) => ownerApi.shareList(signal),
    refetchOnWindowFocus: true,
    retry: false,
  })
  const once = useOnce((_said, error) => {
    if (error === null || error.unconfirmed || error.code === 'conflict') void reread()
  })

  const flip = (part: MemberPart, row: Share | undefined, on: boolean) => {
    if (on === (row !== undefined)) return
    if (row) {
      void once.run(
        () => ownerApi.shareRemove({ id: row.id, version: row.version }),
        () => `${part.name}: switched off.`
      )
      return
    }
    void once.run(
      () =>
        ownerApi.shareSet({
          kind: part.kind,
          ref: part.ref,
          member_id: card.id,
          role: null,
          level: 'view',
          expires_at: null,
        }),
      () => `${part.name}: switched on.`
    )
  }

  return (
    <section aria-labelledby="member-parts" className="flex flex-col gap-1">
      <h3 id="member-parts" className="text-sm font-semibold">
        {PARTS_TITLE}
      </h3>
      <p className="text-[0.8125rem] text-[color:var(--text-tertiary)]">{PARTS_NOTE}</p>
      <SaidLine said={once.said} />
      {shares.isError ? (
        <p className="text-[0.9375rem] text-[color:var(--warning-text)]">
          {`${PARTS_UNREAD} ${shares.error.message}`}
        </p>
      ) : (
        MEMBER_PARTS.map((part) => {
          const row = shares.data ? rowFor(shares.data, part.kind, part.ref, card.id) : undefined
          return (
            <SwitchRow
              key={`${part.kind}:${part.ref}`}
              id={`part-${part.kind}-${part.ref}`}
              name={part.name}
              line={part.line}
              checked={row !== undefined}
              disabled={once.pending || shares.isPending}
              onCheckedChange={(on) => flip(part, row, on)}
            />
          )
        })
      )}
    </section>
  )
}
