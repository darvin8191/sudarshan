import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, FileUp, FlaskConical, LoaderCircle, Save, TriangleAlert } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { ACTION, OUTLINED } from '@/sudarshan/books/cards/parts'
import { readLists, WATCHLISTS_KEY } from '@/sudarshan/watchlist/useWatchlists'
import { toast } from '@/utils/toast'
import { screenerApi } from './api'
import {
  INDEX_LISTS,
  NAME_MAX,
  ONCE_A_DAY,
  ONCE_BY_ID,
  RUN_TIMEFRAMES,
  SHIPPED_LISTS,
} from './catalog'
import { STATE_KEY, UNIVERSES_KEY } from './keys'
import { PreviewSheet } from './PreviewSheet'
import { RuleBuilder } from './RuleBuilder'
import { AlertsSheet, TargetSheet } from './SettingsSheets'
import { alertWords, freshTarget, targetWords } from './settings'
import { putRow } from './stateCache'
import { asGroup, clausesOf, countOn, freshClause, groupOf } from './tree'
import type {
  Preview,
  ScreenerState,
  ScreenRow,
  ScreenSpec,
  TimeFrame,
  Universe,
  UniverseOption,
} from './types'
import { WORDS } from './types'
import { usePreviewCheck } from './usePreviewCheck'
import type { Address } from './useScreenerAddress'
import { useSend } from './useSend'

const NO_LISTS: Array<{ id: number; name: string }> = []

const INPUT =
  'min-h-12 w-full rounded-xl border border-input bg-card px-3 text-[0.9375rem] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring'

/** A screen with nothing written yet: F&O stocks, each 15-minute close, one condition to fill in. */
export function blankSpec(): ScreenSpec {
  const where = groupOf('all', [])
  return {
    schema: 1,
    name: '',
    universe: { kind: 'fno_stocks' },
    run: { on: 'close', tf: 15 },
    where: groupOf('all', [freshClause(where, 15)]),
  }
}

/** A saved screen as the editor holds it: its conditions always a group (`asGroup`). */
const readSpec = (spec: ScreenSpec): ScreenSpec => ({ ...spec, where: asGroup(spec.where) })

/** The universe a choice stands for. */
export function universeOf(option: UniverseOption): Universe {
  switch (option.kind) {
    case 'options':
      return { kind: 'options', underlying: option.underlying ?? 'NIFTY' }
    case 'index_list':
      return { kind: 'index_list', id: option.id ?? 'NIFTY50' }
    case 'watchlist':
      return { kind: 'watchlist', list_id: option.list_id ?? 0 }
    default:
      return { kind: option.kind }
  }
}

const sameUniverse = (a: Universe, b: Universe) => JSON.stringify(a) === JSON.stringify(b)

/** The choices when the service has not listed any: the plain kinds and the shipped index lists. */
const FALLBACK: UniverseOption[] = [
  { kind: 'fno_stocks', label: 'F&O stocks', note: null },
  { kind: 'fno_futures', label: 'Stock futures', note: null },
  { kind: 'index_futures', label: 'Index futures', note: null },
  { kind: 'indices', label: 'Indices', note: null },
  ...INDEX_LISTS.filter((list) => SHIPPED_LISTS.includes(list.id)).map((list) => ({
    kind: 'index_list' as const,
    id: list.id,
    label: list.label,
    note: null,
  })),
]

/** Minutes the exchange trades: shares and indices, and futures and options. */
const DAYS = [375, 390]

/**
 * 'Each 15-min candle close', or the sentence of a check that comes once a day. A size that does
 * not divide the day leaves a shorter last candle, which is said here and on that check.
 */
export function runWords(run: ScreenSpec['run']): string {
  if (run.on !== 'close') return ONCE_BY_ID.get(run.on)?.says ?? ''
  const each = `Each ${run.tf}-min candle close`
  return DAYS.some((day) => day % run.tf !== 0)
    ? `${each}, from 09:15; the day's last candle can be shorter, and its check says so`
    : each
}

/** The tf a new condition starts on: the screen's own candles, the first minute, or the day. */
export function startTf(run: ScreenSpec['run']): TimeFrame {
  if (run.on === 'close') return run.tf
  return run.on === 'market_open' ? 1 : 'D'
}

/**
 * The screen as it is written (design 5.2): its name, where it looks, when it checks, and its
 * conditions in the rule builder. The service checks the draft as the owner edits and its words
 * show beside the condition they are about. Save is sent once, with the screen's version when
 * it is an edit: two phones editing one screen get "This screen was changed on another screen.
 * Open it again, then edit it."
 */
export function ScreenEditor({
  row,
  given,
  address,
  openSheet,
  closeSheet,
  onSaved,
}: {
  /** The saved screen being edited; absent for a new one. */
  row?: ScreenRow
  /** What a new screen starts from, as the service checked it (NewScreen): a draft, not saved. */
  given?: { spec: ScreenSpec; preview: Preview }
  address: Address
  openSheet: (sheet: string, extra?: Record<string, string>) => void
  closeSheet: () => void
  onSaved: (row: ScreenRow) => void
}) {
  const client = useQueryClient()
  // A screen made through the service's API may hold one bare condition: the editor reads it as a
  // group of one, and Save stays off until the owner changes something.
  const stored = useMemo(() => (row ? readSpec(row.spec) : null), [row])
  const [draft, setDraft] = useState<ScreenSpec>(
    () => stored ?? (given ? readSpec(given.spec) : blankSpec())
  )
  // What the draft was started from: a newer version elsewhere stops Save once the draft is touched.
  const [base, setBase] = useState(() => ({ spec: stored, version: row?.version ?? 0 }))
  const requestId = useRef(crypto.randomUUID())
  const send = useSend()
  const listsQuery = useQuery({
    queryKey: WATCHLISTS_KEY,
    queryFn: readLists,
    staleTime: 15_000,
    retry: false,
  })
  const lists = listsQuery.data ?? NO_LISTS
  const universes = useQuery({
    queryKey: UNIVERSES_KEY,
    queryFn: screenerApi.universes,
    staleTime: 5 * 60_000,
    retry: false,
  })
  const options = universes.data?.universes.length ? universes.data.universes : FALLBACK

  // A screen that never said where its matches go gets the service's default: a new list named
  // after it. Null is the owner's choice of none.
  const target = draft.target === undefined ? freshTarget(draft.name) : draft.target
  const touched = JSON.stringify(draft) !== JSON.stringify(base.spec)
  const dirty = stored ? JSON.stringify(draft) !== JSON.stringify(stored) : true
  const changedElsewhere = row !== undefined && row.version !== base.version && touched
  const check = usePreviewCheck(draft, !changedElsewhere, given?.preview)

  // A newer version of the screen takes the place of a draft that was never touched.
  useEffect(() => {
    if (!row || !stored || row.version === base.version || touched) return
    setBase({ spec: stored, version: row.version })
    setDraft(stored)
  }, [row, stored, base.version, touched])

  const problems = useMemo(() => {
    const out = new Map<string, string>()
    const problem =
      check.state.status === 'problem'
        ? check.state.problem
        : send.problem?.code === 'invalid'
          ? send.problem
          : null
    // The service names the part by a path ("c1.right", "c1.args.pct"): the card is the id before it.
    const id = problem?.field?.split('.')[0]
    if (problem && id && clausesOf(draft.where).some((clause) => clause.id === id)) {
      out.set(id, problem.message)
    }
    return out
  }, [check.state, send.problem, draft.where])

  const general =
    check.state.status === 'problem' && !problems.size
      ? check.state.problem.message
      : send.problem && !(send.problem.code === 'invalid' && problems.size)
        ? send.problem.code === 'unanswered'
          ? WORDS.not_confirmed
          : send.problem.code === 'conflict'
            ? WORDS.conflict
            : send.problem.message
        : null

  const set = (change: Partial<ScreenSpec>) => {
    send.clear()
    setDraft((held) => ({ ...held, ...change }))
  }
  const selected = options.findIndex((option) => sameUniverse(universeOf(option), draft.universe))
  const note = selected >= 0 ? options[selected].note : null
  const noneOn = countOn(draft.where) === 0

  const save = async () => {
    let saved: ScreenRow | null = null
    const ok = await send.run(async () => {
      saved = row
        ? await screenerApi.change(row.id, { version: row.version, action: 'edit', spec: draft })
        : await screenerApi.create({ spec: draft, request_id: requestId.current })
    })
    if (ok && saved) {
      const next: ScreenRow = saved
      setBase({ spec: readSpec(next.spec), version: next.version })
      setDraft(readSpec(next.spec))
      client.setQueryData<ScreenerState>(STATE_KEY, (state) =>
        state ? putRow(state, next) : state
      )
      toast.success('Screen saved.')
      onSaved(next)
    } else if (send.last.current?.code === 'conflict') {
      void client.invalidateQueries({ queryKey: STATE_KEY })
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <section className="flex flex-col gap-3 rounded-[1.125rem] border bg-card p-3 shadow-[var(--shadow-card)]">
        <label className="flex flex-col gap-1 text-sm font-semibold">
          Name
          <input
            type="text"
            value={draft.name}
            maxLength={NAME_MAX}
            onChange={(event) => set({ name: event.target.value })}
            className={INPUT}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm font-semibold">
          Where it looks
          <select
            value={selected}
            onChange={(event) => {
              const option = options[Number(event.target.value)]
              if (option) set({ universe: universeOf(option) })
            }}
            className={INPUT}
          >
            {selected < 0 && <option value={-1}>Your list</option>}
            {options.map((option, index) => (
              <option
                key={`${option.kind}:${option.id ?? option.list_id ?? option.underlying ?? ''}`}
                value={index}
              >
                {option.label}
              </option>
            ))}
          </select>
          {note && (
            <span className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
              {note}
            </span>
          )}
        </label>
        {universes.data?.given?.some((list) => list.old || !list.as_of) && (
          <button
            type="button"
            aria-haspopup="dialog"
            onClick={() => openSheet('lists')}
            className={cn(OUTLINED, 'self-start')}
          >
            <FileUp aria-hidden="true" className="size-5" />
            Give a NIFTY list
          </button>
        )}
        <fieldset className="flex flex-col gap-1.5">
          <legend className="pb-1 text-sm font-semibold">When it checks</legend>
          <div className="flex flex-wrap gap-1.5">
            {RUN_TIMEFRAMES.map((tf) => {
              const on = draft.run.on === 'close' && draft.run.tf === tf
              return (
                <button
                  key={tf}
                  type="button"
                  aria-pressed={on}
                  onClick={() => set({ run: { on: 'close', tf } })}
                  className={cn(
                    OUTLINED,
                    on && 'border-primary bg-[color:var(--brand-tint)] font-bold text-primary'
                  )}
                >
                  {tf} min
                </button>
              )
            })}
            {ONCE_A_DAY.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                aria-pressed={draft.run.on === id}
                onClick={() => set({ run: { on: id } })}
                className={cn(
                  OUTLINED,
                  draft.run.on === id &&
                    'border-primary bg-[color:var(--brand-tint)] font-bold text-primary'
                )}
              >
                {label}
              </button>
            ))}
          </div>
          <p className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
            {runWords(draft.run)}
          </p>
        </fieldset>
      </section>

      <RuleBuilder
        where={draft.where}
        onChange={(where) => set({ where })}
        runTf={startTf(draft.run)}
        problems={problems}
        address={address}
        openSheet={openSheet}
        closeSheet={closeSheet}
      />

      <section className="flex flex-col divide-y rounded-[1.125rem] border bg-card shadow-[var(--shadow-card)]">
        <button
          type="button"
          aria-haspopup="dialog"
          onClick={() => openSheet('target')}
          className="flex min-h-14 w-full items-center justify-between gap-3 px-4 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
        >
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-sm font-bold">Add matches to a watchlist</span>
            <span className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
              {targetWords(
                target,
                target?.list_id != null
                  ? (lists.find((list) => list.id === target.list_id)?.name ?? null)
                  : null
              )}
            </span>
          </span>
          <ChevronRight aria-hidden="true" className="size-5 shrink-0" />
        </button>
        <button
          type="button"
          aria-haspopup="dialog"
          onClick={() => openSheet('alerts')}
          className="flex min-h-14 w-full items-center justify-between gap-3 px-4 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
        >
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-sm font-bold">Alerts</span>
            <span className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
              {alertWords(draft.alerts)}
            </span>
          </span>
          <ChevronRight aria-hidden="true" className="size-5 shrink-0" />
        </button>
      </section>

      {noneOn && (
        <p className="flex items-start gap-1.5 text-[0.8125rem] font-semibold text-[color:var(--warning-text)]">
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          Turn on at least one condition.
        </p>
      )}
      {changedElsewhere && (
        <p
          role="alert"
          className="flex items-start gap-1.5 text-sm font-semibold text-[color:var(--warning-text)]"
        >
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {WORDS.conflict}
        </p>
      )}
      {general && (
        <p role="alert" className="flex items-start gap-1.5 text-sm font-semibold text-destructive">
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {general}
        </p>
      )}
      {check.state.status === 'checking' && (
        <p className="flex items-center gap-1.5 text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]">
          <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
          Checking what you wrote
        </p>
      )}

      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => {
            check.now()
            openSheet('preview')
          }}
          disabled={changedElsewhere}
          className={cn(OUTLINED, 'flex-1')}
        >
          <FlaskConical aria-hidden="true" className="size-5" />
          Test on the last candle
        </button>
        <button
          type="button"
          disabled={
            send.pending || changedElsewhere || !draft.name.trim() || (row !== undefined && !dirty)
          }
          onClick={() => void save()}
          className={cn(ACTION, 'flex-1 bg-primary text-primary-foreground hover:bg-primary/90')}
        >
          <Save aria-hidden="true" className="size-5" />
          {send.pending ? 'Saving' : 'Save'}
        </button>
      </div>

      <TargetSheet
        open={address.sheet === 'target'}
        name={draft.name}
        target={target}
        lists={lists}
        onChange={(target) => set({ target })}
        onClose={closeSheet}
      />
      <AlertsSheet
        open={address.sheet === 'alerts'}
        alerts={draft.alerts}
        onChange={(alerts) => set({ alerts })}
        onClose={closeSheet}
      />
      <PreviewSheet open={address.sheet === 'preview'} state={check.state} onClose={closeSheet} />
    </div>
  )
}
