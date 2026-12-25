import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useId, useRef, useState } from 'react'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { figure } from '@/sudarshan/books/cards/format'
import {
  ActionWords,
  Confirm,
  Money,
  OUTLINED,
  price,
  SANDBOX_SENTENCE,
} from '@/sudarshan/books/cards/parts'
import { Segmented } from '@/sudarshan/journal/Segmented'
import { contractOf } from '@/sudarshan/watchlist/api'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { describe } from '@/sudarshan/watchlist/rows'
import type { Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import { changeWatch, setWatch, type WatchProblem } from './api'
import { resultAt } from './levels'
import type { LevelsAsked, Side, Unit, Watch } from './types'
import { WATCHES_KEY } from './useWatches'
import { KIND, SAFER, SAFER_IN_SANDBOX, type Shown, TITLE, whatItDoes } from './words'

const UNITS = [
  { id: 'points', label: 'Points' },
  { id: 'percent', label: '%' },
] as const

const read = (text: string): number | null => {
  const plain = text.replace(/,/g, '').trim()
  return /^\d+(\.\d+)?$|^\.\d+$/.test(plain) ? Number(plain) : null
}
const typed = (value: number | null | undefined): string =>
  value === null || value === undefined ? '' : String(value)

/** One box with its words, and the sentence that is about it. */
function Field({
  label,
  value,
  onChange,
  wrong,
  disabled,
  children,
}: {
  label: string
  value: string
  onChange: (text: string) => void
  wrong: boolean
  disabled: boolean
  children?: ReactNode
}) {
  const id = useId()
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-[0.9375rem] font-semibold">
        {label}
      </label>
      <Input
        id={id}
        className="h-12 text-base"
        inputMode="decimal"
        autoComplete="off"
        value={value}
        disabled={disabled}
        aria-invalid={wrong || undefined}
        onChange={(event) => onChange(event.target.value)}
      />
      {children}
    </div>
  )
}

/**
 * Set the server's stop, target and trail for a position, or change them (M5.20). Nothing is
 * decided here: the server reads the position from Upstox's books, checks every level against the
 * price and answers in words. What will happen is written out before it is asked, and the
 * question repeats it.
 */
export function WatchSheet({
  position,
  ltp,
  apiKey,
  sandbox,
  editing,
  onClose,
}: {
  position: Position
  ltp: number | null
  apiKey: string | null
  sandbox: boolean
  editing: Watch | null
  onClose: () => void
}) {
  const { symbol, exchange, product } = position
  const named = describe(symbol, exchange)
  const client = useQueryClient()
  const contract = useQuery({
    queryKey: ['sudarshan', 'contract', exchange, symbol],
    queryFn: () => contractOf(apiKey ?? '', symbol, exchange),
    enabled: apiKey !== null,
    staleTime: 6 * 60 * 60_000,
    retry: false,
  })
  const [stop, setStop] = useState(typed(editing?.stop))
  const [target, setTarget] = useState(typed(editing?.target))
  const [trails, setTrails] = useState(Boolean(editing?.trail))
  const [gap, setGap] = useState(typed(editing?.trail?.gap_value))
  const [gapUnit, setGapUnit] = useState<Unit>(editing?.trail?.gap_unit ?? 'points')
  const [start, setStart] = useState(typed(editing?.trail?.start_value ?? 0))
  const [startUnit, setStartUnit] = useState<Unit>(editing?.trail?.start_unit ?? 'points')
  const [problem, setProblem] = useState<{ message: string; field: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  // What the question says is what is sent: taken once, when it opens.
  const [asked, setAsked] = useState<null | { levels: LevelsAsked; lines: string[] }>(null)
  const once = useRef(false)

  const held = Number(position.quantity) || 0
  const side: Side = held < 0 ? 'short' : 'long'
  const average = editing?.average_now ?? figure(position.average_price) ?? 0
  const shown: Shown = {
    side,
    quantity: Math.abs(held),
    average,
    tick: editing?.tick ?? contract.data?.tickSize ?? 0.05,
    exchange,
    last: ltp,
  }

  /** The boxes as numbers, or null while one cannot be read. */
  const levels = ((): LevelsAsked | null => {
    const [atStop, atTarget, behind, from] = [stop, target, gap, start].map(read)
    if (stop.trim() !== '' && atStop === null) return null
    if (target.trim() !== '' && atTarget === null) return null
    if (trails && (behind === null || (start.trim() !== '' && from === null))) return null
    return {
      stop: atStop,
      target: atTarget,
      trail:
        trails && behind !== null
          ? {
              gap_value: behind,
              gap_unit: gapUnit,
              start_value: from ?? 0,
              start_unit: startUnit,
            }
          : null,
    }
  })()
  const nothing = levels !== null && !levels.stop && !levels.target && !levels.trail
  const lines = levels && !nothing && average > 0 ? whatItDoes(shown, levels) : []
  const change = (set: (text: string) => void) => (text: string) => {
    setProblem(null)
    set(text)
  }
  const result = (level: number | null) =>
    level !== null && level > 0 && average > 0 ? (
      <span className="flex flex-wrap items-center gap-x-1.5 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
        P&amp;L there about
        <Money value={resultAt(side, average, shown.quantity, level)} />
      </span>
    ) : null

  const save = async () => {
    if (asked === null || once.current) return
    once.current = true
    setBusy(true)
    setProblem(null)
    try {
      await (editing
        ? changeWatch(editing, asked.levels)
        : setWatch(sandbox ? 'sandbox' : 'live', { exchange, symbol, product }, asked.levels))
      showToast.success(
        editing ? `Server watch changed: ${named.title}` : `The server watches ${named.title}`
      )
      onClose()
    } catch (error) {
      const { message, field } = error as WatchProblem
      setProblem({ message, field })
    } finally {
      once.current = false
      setBusy(false)
      void client.invalidateQueries({ queryKey: WATCHES_KEY })
    }
  }

  return (
    <BottomSheet
      open
      onOpenChange={(next) => !next && onClose()}
      title={editing ? 'Change the server watch' : TITLE}
      description={`${named.title} · ${named.detail} · ${ltp === null ? 'No price yet' : `Last ₹${price(ltp, exchange)}`}`}
      wrap
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          if (levels !== null && !nothing && !busy) setAsked({ levels, lines })
        }}
      >
        <div className="grid grid-cols-2 gap-3">
          <Field
            label="Stop at"
            value={stop}
            onChange={change(setStop)}
            wrong={problem?.field === 'stop'}
            disabled={busy}
          >
            {result(read(stop))}
          </Field>
          <Field
            label="Target at"
            value={target}
            onChange={change(setTarget)}
            wrong={problem?.field === 'target'}
            disabled={busy}
          >
            {result(read(target))}
          </Field>
        </div>
        <label className="flex min-h-12 items-center gap-3 text-[0.9375rem] font-semibold">
          <input
            type="checkbox"
            className="size-5"
            checked={trails}
            disabled={busy}
            onChange={(event) => {
              setProblem(null)
              setTrails(event.target.checked)
            }}
          />
          Trail the stop behind the best price
        </label>
        {trails && (
          <div className="flex flex-col gap-3 rounded-[0.875rem] border px-3 py-3">
            <Field
              label="How far behind"
              value={gap}
              onChange={change(setGap)}
              wrong={problem?.field === 'gap'}
              disabled={busy}
            >
              <Segmented
                label="How far behind, in"
                value={gapUnit}
                options={UNITS}
                onChange={setGapUnit}
              />
            </Field>
            <Field
              label="From a profit of"
              value={start}
              onChange={change(setStart)}
              wrong={problem?.field === 'start'}
              disabled={busy}
            >
              <Segmented
                label="From a profit of, in"
                value={startUnit}
                options={UNITS}
                onChange={setStartUnit}
              />
            </Field>
            <p className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
              Each per unit, not in all. A percent is counted from your average price, ₹
              {price(average, exchange)}.
            </p>
          </div>
        )}
        {lines.length > 0 && (
          <ul
            aria-label="What the server will do"
            className="flex flex-col gap-1 text-[0.9375rem] font-semibold"
          >
            {lines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {problem && (
          <p
            role="alert"
            className="text-[0.9375rem] font-semibold text-[color:var(--warning-text)]"
          >
            {problem.message}
          </p>
        )}
        <button
          type="submit"
          disabled={levels === null || nothing || busy}
          className={cn(OUTLINED, 'w-full font-bold')}
        >
          <ActionWords sandbox={sandbox}>
            {busy ? 'Saving' : editing ? 'Change' : 'Start watching'}
          </ActionWords>
        </button>
        <ul className="flex list-disc flex-col gap-1 pl-5 text-[0.875rem] text-[color:var(--text-secondary)]">
          <li>{KIND}</li>
          <li>{sandbox ? SAFER_IN_SANDBOX : SAFER}</li>
          <li>It closes the whole position, whatever you hold then, and never opens one.</li>
        </ul>
      </form>
      <Confirm
        open={asked !== null}
        title={editing ? 'Change the server watch?' : 'Start the server watch?'}
        description={
          <span className="flex flex-col gap-2">
            {asked?.lines.map((line) => (
              <span key={line}>{line}</span>
            ))}
            {sandbox && <span>{SANDBOX_SENTENCE}</span>}
          </span>
        }
        confirmLabel={editing ? 'Change' : 'Start'}
        confirmClassName="bg-primary text-primary-foreground hover:bg-primary/90"
        onConfirm={() => void save()}
        onClose={() => setAsked(null)}
      />
    </BottomSheet>
  )
}
