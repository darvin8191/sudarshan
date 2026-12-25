// SUDARSHAN v0.27.0 (M20.6): the switches of one member beyond the books and the lists, on that
// member's sheet (`memberParts.ts`). Each is one share row for this member alone, made and taken
// away at its own version, and works the moment it is tapped: there is no Save. OpenAlgo notes it
// as it passes, and the member's phone shows the part only while both agree.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ownerApi } from '../ownerApi'
import type { MemberCard, Share, ShareKind } from '../types'
import { SHARES_KEY } from './keys'
import {
  GROUPS,
  MEMBER_PARTS,
  type MemberPart,
  PARTS_NOTE,
  PARTS_TITLE,
  PARTS_UNREAD,
  partsUnnoted,
} from './memberParts'
import { GoalSwitches, ScanSwitches } from './OwnedSwitches'
import { PartChip, PartRow, type SwitchProps } from './PartRow'
import { SaidLine, useOnce } from './parts'
import { rowFor } from './shareRules'
import { TotalTells } from './TotalTells'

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

  // The same share at another level, at its own version: what the member sees changes at once.
  const relevel = (part: MemberPart, row: Share | undefined, on: boolean) => {
    const { more } = part
    if (!row || !more || on === (row.level === more.level)) return
    void once.run(
      () =>
        ownerApi.shareSet({
          kind: part.kind,
          ref: part.ref,
          member_id: card.id,
          role: null,
          level: on ? more.level : (part.level ?? 'view'),
          expires_at: row.expires_at,
          version: row.version,
        }),
      () => `${part.name}, ${more.name.toLowerCase()}: switched ${on ? 'on' : 'off'}.`
    )
  }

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
          level: part.level ?? 'view',
          expires_at: null,
        }),
      () => `${part.name}: switched on.`
    )
  }

  const kinds = [...new Set(MEMBER_PARTS.map((part) => part.kind))] as ShareKind[]
  const switchOf = (part: MemberPart): SwitchProps => {
    const row = shares.data ? rowFor(shares.data, part.kind, part.ref, card.id) : undefined
    return {
      part,
      on: row !== undefined,
      disabled: once.pending || shares.isPending,
      onFlip: (on) => flip(part, row, on),
      // What the bridge says of its own note (absent from an older server: taken as noted).
      unnoted: row !== undefined && row.noted === false,
      cut: part.without !== undefined && !card.privacy[part.without.category],
      more: {
        on: row !== undefined && row.level === part.more?.level,
        hides: !card.privacy.pnl,
        onFlip: (on) => relevel(part, row, on),
      },
      // With their P&L hidden the total itself is not shown, so it can tell them nothing.
      note: part.kind === 'household' && card.privacy.pnl && (
        <TotalTells card={card} on={row !== undefined} />
      ),
    }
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
        <>
          {kinds.map((kind) => {
            const parts = MEMBER_PARTS.filter((part) => part.kind === kind)
            const group = GROUPS[kind]
            if (!group) return parts.map((part) => <PartRow key={part.ref} {...switchOf(part)} />)
            return (
              <fieldset key={kind} className="flex flex-col gap-1 py-1.5">
                <legend className="text-sm leading-none font-medium">{group.title}</legend>
                <p className="text-[0.8125rem] text-[color:var(--text-tertiary)]">{group.line}</p>
                <div className="flex flex-wrap gap-x-2">
                  {parts.map((part) => (
                    <PartChip key={part.ref} {...switchOf(part)} />
                  ))}
                </div>
                {parts.some((part) => switchOf(part).unnoted) && (
                  <p
                    data-testid={`parts-${kind}-unnoted`}
                    className="text-[0.8125rem] text-[color:var(--warning-text)]"
                  >
                    {partsUnnoted(
                      parts.filter((part) => switchOf(part).unnoted).map((p) => p.short ?? p.name)
                    )}
                  </p>
                )}
              </fieldset>
            )
          })}
          <GoalSwitches shares={shares.data ?? []} memberId={card.id} switchOf={switchOf} />
          <ScanSwitches shares={shares.data ?? []} memberId={card.id} switchOf={switchOf} />
        </>
      )}
    </section>
  )
}
