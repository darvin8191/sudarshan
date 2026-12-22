// SUDARSHAN v0.26.0 (M20.6): the switches of one member beyond the books and the lists, on that
// member's sheet (`memberParts.ts`). Each is one share row for this member alone, made and taken
// away at its own version, and works the moment it is tapped: there is no Save. OpenAlgo notes it
// as it passes, and the member's phone shows the part only while both agree.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'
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
} from './memberParts'
import { SaidLine, SwitchRow, useOnce } from './parts'
import { ScanSwitches } from './ScanSwitches'
import { rowFor } from './shareRules'

interface SwitchProps {
  part: MemberPart
  on: boolean
  disabled: boolean
  onFlip: (on: boolean) => void
}

function PartRow({ part, on, disabled, onFlip }: SwitchProps) {
  return (
    <SwitchRow
      id={`part-${part.kind}-${part.ref}`}
      name={part.name}
      line={part.line}
      checked={on}
      disabled={disabled}
      onCheckedChange={onFlip}
    />
  )
}

/** One of several of a kind: a switch drawn as a small button, on told by a tick and a fill. */
function PartChip({ part, on, disabled, onFlip }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={part.name}
      disabled={disabled}
      onClick={() => onFlip(!on)}
      className="group flex min-h-12 items-center outline-none disabled:opacity-50"
    >
      <span
        className={cn(
          'flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-sm group-focus-visible:ring-2 group-focus-visible:ring-ring',
          on
            ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary'
            : 'border-input bg-card font-semibold text-[color:var(--text-secondary)]'
        )}
      >
        {on && <Check aria-hidden="true" className="size-4" />}
        {part.short ?? part.name}
      </span>
    </button>
  )
}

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

  const kinds = [...new Set(MEMBER_PARTS.map((part) => part.kind))] as ShareKind[]
  const switchOf = (part: MemberPart): SwitchProps => {
    const row = shares.data ? rowFor(shares.data, part.kind, part.ref, card.id) : undefined
    return {
      part,
      on: row !== undefined,
      disabled: once.pending || shares.isPending,
      onFlip: (on) => flip(part, row, on),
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
              </fieldset>
            )
          })}
          <ScanSwitches
            shares={shares.data ?? []}
            memberId={card.id}
            disabled={once.pending || shares.isPending}
            onFlip={flip}
          />
        </>
      )}
    </section>
  )
}
