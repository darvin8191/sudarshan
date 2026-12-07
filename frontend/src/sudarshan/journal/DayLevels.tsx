// SUDARSHAN N12.5 (M16.6): the day's P&L levels, a card in the Reports settings. Three things the
// owner can ask to be told on Telegram, once a day each: a loss, a profit, and the day giving
// back a share of its best. Nothing is set until he types it, and nothing is sent until then.
// The levels share the settings' one version, so the card saves from the version its parent read
// last and asks the parent to read again after every save.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { journalData, problemOf } from './api'
import {
  boxesOf,
  type LevelBoxes,
  type LevelChange,
  readBoxes,
  sayWords,
  spokenWords,
  WORDS,
} from './dayLevels'
import { JOURNAL_KEY } from './keys'
import { Problem } from './parts'
import type { DayLevels as Levels } from './types'

export const DAY_LEVELS_KEY = [...JOURNAL_KEY, 'day-levels'] as const

const CARD = 'rounded-[1.125rem] border bg-card px-4 py-3 shadow-[var(--shadow-card)]'
const BUTTON =
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] border border-input bg-card px-4 text-[0.9375rem] font-semibold outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-60'
const INPUT =
  'min-h-12 w-full min-w-0 rounded-[0.875rem] border border-input bg-background px-3 text-base [font-variant-numeric:tabular-nums]'
const NOTE = 'text-sm text-[color:var(--text-secondary)]'

interface DayLevelsProps {
  /** The settings' version as the page read it last: the levels are saved from it. */
  version: number
  /** False while nothing delivers the journal's messages to Telegram. */
  delivering: boolean
  /** Read the settings again (their version moved). */
  onSaved: () => void
}

interface BoxProps {
  label: string
  value: string
  onChange: (value: string) => void
  problem?: string
  mode?: 'decimal' | 'numeric'
}

function Box({ label, value, onChange, problem, mode = 'decimal' }: BoxProps) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-[0.9375rem] font-semibold">
        {label}
      </label>
      <input
        id={id}
        inputMode={mode}
        autoComplete="off"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={problem !== undefined}
        aria-describedby={problem ? `${id}-problem` : undefined}
        className={INPUT}
      />
      {problem && (
        <p id={`${id}-problem`} className="text-sm font-medium text-[color:var(--down)]">
          Check this: {problem}
        </p>
      )}
    </div>
  )
}

export function DayLevels({ version, delivering, onSaved }: DayLevelsProps) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: DAY_LEVELS_KEY,
    queryFn: async () => (await journalData('day_levels_get', {})) as Levels,
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })
  const levels = query.data
  const [boxes, setBoxes] = useState<LevelBoxes>({ loss: '', profit: '', share: '', floor: '' })
  const shown = useRef<string | null>(null)
  useEffect(() => {
    if (!levels) return
    const read = boxesOf(levels)
    const key = JSON.stringify(read)
    // a box being typed in is not reset by a read that brings nothing new for it
    if (shown.current !== key) setBoxes(read)
    shown.current = key
  }, [levels])

  // Claimed in the handler, before anything redraws (v0.23.0 phone review L3): state is read as
  // the last render left it, so two taps in one task both saw "not saving" and each wrote.
  const saving = useRef(false)
  const save = useMutation({
    mutationFn: (change: LevelChange) => journalData('day_levels_set', { ...change, version }),
    onSettled: () => {
      saving.current = false
      queryClient.invalidateQueries({ queryKey: DAY_LEVELS_KEY })
      onSaved()
    },
  })

  if (query.isPending) return null
  if (query.isError || !levels) {
    return (
      <section aria-label="Day's P&L levels" className={`${CARD} flex flex-col gap-2`}>
        <p className="text-base font-bold">Day&apos;s P&amp;L levels</p>
        <Problem>{problemOf(query.error).message}</Problem>
        <button type="button" className={BUTTON} onClick={() => query.refetch()}>
          Try again
        </button>
      </section>
    )
  }

  const { change, problems } = readBoxes(boxes, levels)
  const set = (name: keyof LevelBoxes) => (value: string) =>
    setBoxes((now) => ({ ...now, [name]: value }))
  const changed = Object.keys(change).length > 0
  const sound = Object.keys(problems).length === 0
  const spoken = spokenWords(levels.spoken)

  return (
    <section aria-label="Day's P&L levels" className={`${CARD} flex flex-col gap-3`}>
      <div>
        <h2 className="text-base font-bold">Day&apos;s P&amp;L levels</h2>
        <p className={NOTE}>{WORDS.once}</p>
      </div>
      {save.isError && <Problem>{problemOf(save.error).message}</Problem>}
      {!delivering && <Problem>{WORDS.notDelivered}</Problem>}

      <div className="flex flex-col gap-1">
        <Box
          label="Tell me when today's loss reaches (₹)"
          value={boxes.loss}
          onChange={set('loss')}
          problem={problems.loss}
        />
        {sayWords('loss', boxes) && <p className={NOTE}>{sayWords('loss', boxes)}</p>}
      </div>
      <div className="flex flex-col gap-1">
        <Box
          label="Tell me when today's profit reaches (₹)"
          value={boxes.profit}
          onChange={set('profit')}
          problem={problems.profit}
        />
        {sayWords('profit', boxes) && <p className={NOTE}>{sayWords('profit', boxes)}</p>}
      </div>
      <div className="flex flex-col gap-1">
        <p className="text-[0.9375rem] font-semibold">Tell me when the day gives back</p>
        <div className="grid grid-cols-1 gap-2 min-[360px]:grid-cols-2">
          <Box
            label="this share of its best (%)"
            value={boxes.share}
            onChange={set('share')}
            problem={problems.share}
            mode="numeric"
          />
          <Box
            label="once the best has passed (₹)"
            value={boxes.floor}
            onChange={set('floor')}
            problem={problems.floor}
          />
        </div>
        {sayWords('giveback', boxes) && <p className={NOTE}>{sayWords('giveback', boxes)}</p>}
      </div>

      {spoken && <output className="text-sm font-semibold">{spoken}</output>}
      <p className={NOTE}>{WORDS.judged}</p>
      <button
        type="button"
        className={BUTTON}
        disabled={!changed || !sound || save.isPending}
        onClick={() => {
          if (saving.current) return
          saving.current = true
          save.mutate(change)
        }}
      >
        {save.isPending ? 'Saving' : changed ? 'Save levels' : 'No changes to save'}
      </button>
    </section>
  )
}
