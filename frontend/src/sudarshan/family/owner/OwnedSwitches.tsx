// SUDARSHAN v0.26.0 (M9.27, M7.34): the things the owner keeps that can be shared one by one: his saved
// scans and his goals, one switch each on a member's sheet, up to ten of each. The names come as his
// own Screener and Goals pages read them. One added later is shared with nobody by itself.
import { useQuery } from '@tanstack/react-query'
import { listGoals, PortfolioError } from '@/sudarshan/portfolio/api'
import { screenerApi } from '@/sudarshan/screener/api'
import { LIMITS, type Share } from '../types'
import type { MemberPart } from './memberParts'
import { PartRow, type SwitchProps } from './PartRow'

export const SCANS_TITLE = 'Scans'
export const SCANS_NOTE = `What a saved scan found and when, never its conditions. Up to ${LIMITS.member_scans} for a member.`
export const SCANS_NONE = 'You have no saved scan yet. Save one on the Screener page first.'
export const SCANS_UNREAD = 'Your scans could not be read just now.'
export const GOALS_TITLE = 'Goals'
export const GOALS_NOTE = `A goal's name, its date and whether it is on track. Up to ${LIMITS.member_goals} for a member.`
export const GOALS_NONE = 'You have no goal yet. Add one on the Portfolio page, under Goals, first.'
export const GOALS_UNREAD = 'Your goals could not be read just now.'
export const GOALS_OFF = 'Goals are switched off on the server, so there is none to share yet.'

export const scanPart = (id: number | string, name: string, line = ''): MemberPart => ({
  kind: 'scan',
  ref: String(id),
  name,
  line,
})

export const goalPart = (id: number | string, name: string): MemberPart => ({
  kind: 'goal',
  ref: String(id),
  name,
  // How far it has come is left out without the amounts: a member who is shown the portfolio's
  // value could work the target out from the two (the safe side; said here so the owner knows).
  line: 'Its name, by when, and whether it is on track. Not how far it has come: beside the value of your portfolio that would give the target away.',
  level: 'restricted',
  more: {
    level: 'view',
    name: 'With the amounts',
    line: 'How far it has come, what it holds now, its target and what to add every month.',
    hidden: 'Their profit and loss is hidden above, so they see its name and its date only.',
  },
})

interface Props {
  shares: readonly Share[]
  memberId: number
  switchOf: (part: MemberPart) => SwitchProps
}

function Owned({
  title,
  note,
  words,
  parts,
  gone,
  most,
  shares,
  memberId,
  switchOf,
}: Props & {
  title: string
  note: string
  /** Why there is nothing to switch, or null. */
  words: string | null
  parts: readonly MemberPart[] | null
  /** What a share whose thing is no longer there is called: it can still be switched off. */
  gone: { part: (ref: string) => MemberPart }
  most: number
}) {
  const kind = gone.part('1').kind
  const mine = shares.filter((share) => share.kind === kind && share.member_id === memberId)
  const lost = parts
    ? mine.filter((share) => !parts.some((part) => part.ref === share.ref)).map((s) => s.ref)
    : []
  return (
    <fieldset className="flex flex-col gap-1 py-1.5">
      <legend className="text-sm leading-none font-medium">{title}</legend>
      <p className="text-[0.8125rem] text-[color:var(--text-tertiary)]">{note}</p>
      {words && <p className="text-[0.875rem] text-[color:var(--text-secondary)]">{words}</p>}
      {(parts ?? []).map((part) => {
        const props = switchOf(part)
        const full = mine.length >= most && !props.on
        return <PartRow key={part.ref} {...props} disabled={props.disabled || full} />
      })}
      {lost.map((ref) => (
        <PartRow key={ref} {...switchOf(gone.part(ref))} />
      ))}
    </fieldset>
  )
}

export function ScanSwitches(props: Props) {
  const state = useQuery({
    queryKey: ['sudarshan', 'family-owner', 'scans'],
    queryFn: () => screenerApi.state(),
    retry: false,
    staleTime: 30_000,
  })
  const screens = state.data?.screens ?? []
  let words: string | null = null
  if (state.isPending) words = 'Reading your scans.'
  else if (state.error) words = SCANS_UNREAD
  else if (state.data?.enabled === false) words = state.data.engine.line
  else if (screens.length === 0) words = SCANS_NONE
  return (
    <Owned
      {...props}
      title={SCANS_TITLE}
      note={SCANS_NOTE}
      words={words}
      parts={state.data ? screens.map((s) => scanPart(s.id, s.name, s.where)) : null}
      gone={{
        part: (ref) =>
          scanPart(ref, 'A scan that is no longer there', 'It shows this member nothing.'),
      }}
      most={LIMITS.member_scans}
    />
  )
}

export function GoalSwitches(props: Props) {
  const read = useQuery({
    queryKey: ['sudarshan', 'family-owner', 'goals'],
    queryFn: ({ signal }) => listGoals(signal),
    retry: false,
    staleTime: 30_000,
  })
  const goals = (read.data?.data?.goals ?? []).filter((goal) => !goal.archived)
  const off = read.error instanceof PortfolioError && read.error.code === 'not_ready'
  let words: string | null = null
  if (read.isPending) words = 'Reading your goals.'
  else if (read.error) words = off ? GOALS_OFF : GOALS_UNREAD
  else if (read.data?.enabled === false) words = read.data.message
  else if (goals.length === 0) words = GOALS_NONE
  return (
    <Owned
      {...props}
      title={GOALS_TITLE}
      note={GOALS_NOTE}
      words={words}
      parts={read.data?.enabled ? goals.map((goal) => goalPart(goal.id, goal.name)) : null}
      gone={{
        part: (ref) => ({
          kind: 'goal',
          ref,
          name: 'A goal that is no longer there',
          line: 'It shows this member nothing.',
        }),
      }}
      most={LIMITS.member_goals}
    />
  )
}
