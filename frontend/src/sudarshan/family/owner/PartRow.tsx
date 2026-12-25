// SUDARSHAN v0.27.0 (M20.6): one switch of a member's "Also show them": a row with a line under it, or
// one of several of a kind as a small button. A part can have a second switch under it (its money
// or its amounts), there only while the first is on: the same share at a level that gives more.
import { Check, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { type MemberPart, PART_UNNOTED } from './memberParts'
import { SwitchRow } from './parts'

export interface SwitchProps {
  part: MemberPart
  on: boolean
  disabled: boolean
  onFlip: (on: boolean) => void
  /** On here, but OpenAlgo's note does not hold it as it is: the member is shown less. */
  unnoted: boolean
  /** The member's privacy category that `part.without` names is hidden. */
  cut: boolean
  /** The second switch (`MemberPart.more`): whether it is on, whether the member's hidden profit
   *  and loss makes it empty, and what its tap does. */
  more: { on: boolean; hides: boolean; onFlip: (on: boolean) => void }
  /** Something to say under the switch that is worked out for this member. */
  note?: ReactNode
}

export function PartRow({ part, on, disabled, onFlip, unnoted, cut, more, note }: SwitchProps) {
  const id = `part-${part.kind}-${part.ref}`
  return (
    <>
      <SwitchRow
        id={id}
        name={part.name}
        line={cut && part.without ? part.without.line : part.line}
        checked={on}
        disabled={disabled}
        onCheckedChange={onFlip}
      />
      {on && unnoted && (
        <p
          data-testid={`${id}-unnoted`}
          className="flex items-start gap-2 text-[0.8125rem] text-[color:var(--warning-text)]"
        >
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>{PART_UNNOTED.join(' ')}</span>
        </p>
      )}
      {note}
      {part.more && on && (
        <div className="border-l-2 border-[color:var(--divider)] pl-3">
          <SwitchRow
            id={`${id}-more`}
            name={part.more.name}
            label={`${part.name}: ${part.more.name.toLowerCase()}`}
            line={more.hides ? part.more.hidden : part.more.line}
            checked={more.on}
            disabled={disabled}
            onCheckedChange={more.onFlip}
          />
        </div>
      )}
    </>
  )
}

/** One of several of a kind: a switch drawn as a small button, on told by a tick and a fill. */
export function PartChip({ part, on, disabled, onFlip }: SwitchProps) {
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
