// SUDARSHAN v0.26.0 (M9.27): the owner's saved scans on a member's sheet, one switch each. The
// names come from the screener as its own page reads them; a switch gives this member what that
// scan finds, with its time, and never its conditions.
import { useQuery } from '@tanstack/react-query'
import { screenerApi } from '@/sudarshan/screener/api'
import type { Share } from '../types'
import { LIMITS } from '../types'
import type { MemberPart } from './memberParts'
import { SwitchRow } from './parts'

export const SCANS_TITLE = 'Scans'
export const SCANS_NOTE = `What a saved scan found and when, never its conditions. Up to ${LIMITS.member_scans} for a member.`
export const SCANS_NONE = 'You have no saved scan yet. Save one on the Screener page first.'
export const SCANS_UNREAD = 'Your scans could not be read just now.'

export const scanPart = (id: number, name: string): MemberPart => ({
  kind: 'scan',
  ref: String(id),
  name,
  line: '',
})

export function ScanSwitches({
  shares,
  memberId,
  disabled,
  onFlip,
}: {
  shares: readonly Share[]
  memberId: number
  disabled: boolean
  onFlip: (part: MemberPart, row: Share | undefined, on: boolean) => void
}) {
  const state = useQuery({
    queryKey: ['sudarshan', 'family-owner', 'scans'],
    queryFn: () => screenerApi.state(),
    retry: false,
    staleTime: 30_000,
  })
  const mine = shares.filter((s) => s.kind === 'scan' && s.member_id === memberId)
  const screens = state.data?.screens ?? []
  // A scan deleted since is still switched on here: it shows nothing, and can be switched off.
  const gone = mine.filter((s) => !screens.some((screen) => String(screen.id) === s.ref))
  const full = mine.length >= LIMITS.member_scans
  let words: string | null = null
  if (state.isPending) words = 'Reading your scans.'
  else if (state.error) words = SCANS_UNREAD
  else if (state.data?.enabled === false) words = state.data.engine.line
  else if (screens.length === 0) words = SCANS_NONE
  return (
    <fieldset className="flex flex-col gap-1 py-1.5">
      <legend className="text-sm leading-none font-medium">{SCANS_TITLE}</legend>
      <p className="text-[0.8125rem] text-[color:var(--text-tertiary)]">{SCANS_NOTE}</p>
      {words && <p className="text-[0.875rem] text-[color:var(--text-secondary)]">{words}</p>}
      {screens.map((screen) => {
        const row = mine.find((s) => s.ref === String(screen.id))
        return (
          <SwitchRow
            key={screen.id}
            id={`part-scan-${screen.id}`}
            name={screen.name}
            line={screen.where}
            checked={row !== undefined}
            disabled={disabled || (full && row === undefined)}
            onCheckedChange={(on) => onFlip(scanPart(screen.id, screen.name), row, on)}
          />
        )
      })}
      {!state.isPending &&
        !state.error &&
        gone.map((row) => (
          <SwitchRow
            key={row.ref}
            id={`part-scan-${row.ref}`}
            name="A scan that is no longer there"
            line="It shows this member nothing."
            checked
            disabled={disabled}
            onCheckedChange={(on) => onFlip(scanPart(Number(row.ref), 'That scan'), row, on)}
          />
        ))}
    </fieldset>
  )
}
