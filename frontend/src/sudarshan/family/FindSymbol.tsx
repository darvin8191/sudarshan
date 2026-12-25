// SUDARSHAN v0.27.0 (M8.15): finding a share or an index for a member's own list. The words go to
// the family service, which asks OpenAlgo's list of today's contracts for shares and indices only;
// what comes back is a name, a symbol and an exchange, and picking one puts it on the list. There
// is no price here and nothing to order with.
import { useQuery } from '@tanstack/react-query'
import { Check, Plus, Search } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { familyApi } from './api'
import { Problem } from './forms'
import { useSay } from './lang'
import { LIMITS, type ListRow } from './types'
import { wordsOf } from './useSend'

/** A search waits this long after the last letter. */
export const SEARCH_AFTER_MS = 350

export const pairOf = (row: { symbol: string; exchange: string }) =>
  `${row.exchange.toUpperCase()}:${row.symbol.toUpperCase()}`

/** The words once typing has stopped for `after` ms. */
function useSettled(text: string, after: number): string {
  const [settled, setSettled] = useState(text)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(text), after)
    return () => clearTimeout(timer)
  }, [text, after])
  return settled
}

export function FindSymbol({
  open,
  onOpenChange,
  onList,
  full,
  pending,
  problem,
  onPick,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The rows already on the list, by `pairOf`. */
  onList: ReadonlySet<string>
  full: boolean
  pending: boolean
  /** What the last try to add said, when it was refused. */
  problem: string | null
  onPick: (row: ListRow) => void
}) {
  const say = useSay()
  const id = useId()
  const [text, setText] = useState('')
  const words = useSettled(text.trim(), SEARCH_AFTER_MS)
  const enough = words.length >= LIMITS.search_min
  const found = useQuery({
    queryKey: ['family', 'symbols', words.toLowerCase()],
    queryFn: ({ signal }) => familyApi.symbols(words, signal),
    enabled: open && enough,
    retry: false,
    staleTime: 10 * 60_000, // the day's contract list: it does not move while a sheet is open
  })
  const hits = found.data?.hits ?? []
  const notice = full ? say('ownFull', { most: LIMITS.own_symbols }) : problem
  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title={say('findTitle')}
      description={say('findLine')}
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-1.5">
          <label htmlFor={id} className="text-sm font-semibold text-[color:var(--text-secondary)]">
            {say('findLabel')}
          </label>
          <span className="relative">
            <Search
              aria-hidden="true"
              className="absolute top-1/2 left-3 size-5 -translate-y-1/2 text-[color:var(--text-tertiary)]"
            />
            <input
              id={id}
              type="search"
              value={text}
              maxLength={LIMITS.search_max}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              onChange={(event) => setText(event.target.value)}
              aria-describedby={`${id}-hint`}
              className="min-h-12 w-full min-w-0 rounded-[0.875rem] border border-input bg-card pr-3 pl-10 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </span>
          <p
            id={`${id}-hint`}
            className="text-[0.8125rem] font-medium text-[color:var(--text-tertiary)]"
          >
            {say('findHint', { least: LIMITS.search_min })}
          </p>
        </div>
        {notice && <Problem text={notice} />}
        {enough && (
          <output className="block min-h-5 text-[0.9375rem]">
            {found.isPending
              ? say('findSearching')
              : found.error
                ? wordsOf(found.error, say)
                : hits.length === 0
                  ? say('findNone')
                  : ''}
          </output>
        )}
        {enough && hits.length > 0 && (
          <ul className="flex flex-col divide-y divide-[color:var(--divider)]">
            {hits.map((row) => {
              const there = onList.has(pairOf(row))
              return (
                <li key={pairOf(row)}>
                  <button
                    type="button"
                    disabled={there || full || pending}
                    aria-label={
                      there
                        ? `${row.symbol}, ${row.exchange}: ${say('findOn')}`
                        : say('findPick', { symbol: row.symbol, exchange: row.exchange })
                    }
                    onClick={() => onPick(row)}
                    className="flex min-h-14 w-full items-center gap-3 py-1.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-70"
                  >
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-[0.9375rem] font-semibold">
                        {row.symbol}
                        <span className="ml-1.5 text-xs font-medium text-[color:var(--text-tertiary)]">
                          {row.exchange.replace('_INDEX', '')}
                        </span>
                      </span>
                      {row.name !== row.symbol && (
                        <span className="truncate text-xs font-medium text-[color:var(--text-secondary)]">
                          {row.name}
                        </span>
                      )}
                    </span>
                    {there ? (
                      <span className="flex shrink-0 items-center gap-1 text-xs font-semibold text-[color:var(--text-secondary)]">
                        <Check aria-hidden="true" className="size-4" />
                        {say('findOn')}
                      </span>
                    ) : (
                      <Plus aria-hidden="true" className="size-5 shrink-0 text-primary" />
                    )}
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </BottomSheet>
  )
}
