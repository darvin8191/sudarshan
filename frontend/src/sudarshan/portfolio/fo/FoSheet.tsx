// SUDARSHAN M7.20 (v0.26.0): one purchase or sale of a future or an option in the owner's own tab.
// The contract is found through the app's instrument search, or typed field by field (an expired
// one is in no list: its lot size then comes from the contract note). It is a record of a trade
// made elsewhere: nothing here places, changes or cancels an order.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { usePriceAccess } from '@/sudarshan/access'
import { type SearchResult, searchSymbols } from '@/sudarshan/watchlist/api'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { addFo, changeFo, deleteFo, PortfolioError, type PortfolioResult } from '../api'
import { dayOfInstant } from '../days'
import { Box } from '../sheets/EntryFields'
import { dayToInput } from '../sheets/parse'
import { CHOICE, FIELD, LABEL, OFF, ON, PRIMARY, ProblemLine, SECONDARY } from '../sheets/TabFields'
import { useSend } from '../sheets/useSend'
import { PORTFOLIO_KEY } from '../tab/ActivityTab'
import { dayText } from '../tab/format'
import {
  type Account,
  FO_EXCHANGES,
  FO_KINDS,
  type FoBook,
  type FoContract,
  type FoEntry,
  type FoExchange,
} from '../types'
import {
  contractInput,
  contractOfSymbol,
  EXCHANGE_LABELS,
  emptyForm,
  entryInput,
  type FoForm,
  formOf,
  KIND_LABELS,
} from './positions'

export const NO_ACCOUNT =
  'Add an account first: on this tab tap Add, choose New account, then come back here.'
const ROW =
  'flex min-h-12 w-full items-center justify-between gap-3 rounded-[0.875rem] px-3 text-left outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50'
const isFo = (r: SearchResult): boolean =>
  (FO_EXCHANGES as readonly string[]).includes(r.exchange.toUpperCase()) &&
  contractOfSymbol(r.symbol) !== null

/** What is being entered: a new trade on the tab, or a kept one with its contract. */
export type FoTarget = { kind: 'new' } | { kind: 'edit'; entry: FoEntry; contract: FoContract }

function done<T>(result: PortfolioResult<T>): T {
  if (!result.enabled) {
    throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
  }
  return result.data
}

function Choices<T extends string>({
  legend,
  options,
  labels,
  value,
  onChange,
}: {
  legend: string
  options: readonly T[]
  labels: Record<T, string>
  value: T
  onChange: (next: T) => void
}) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className={LABEL}>{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((o) => (
          <button
            key={o}
            type="button"
            aria-pressed={value === o}
            className={cn(CHOICE, value === o ? ON : OFF)}
            onClick={() => onChange(o)}
          >
            {labels[o]}
          </button>
        ))}
      </div>
    </fieldset>
  )
}

/** The instrument search, for F&O contracts only: a tap fills the fields under it. */
function Find({ onPick }: { onPick: (r: SearchResult) => void }) {
  const access = usePriceAccess()
  const [text, setText] = useState('')
  const [asked, setAsked] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text.trim()), 250)
    return () => clearTimeout(timer)
  }, [text])
  const found = useQuery({
    queryKey: ['sudarshan', 'symbol-search', asked.toUpperCase()],
    queryFn: () => searchSymbols(access.apiKey ?? '', asked),
    enabled: asked.length >= 2 && access.apiKey !== null,
    staleTime: 5 * 60_000,
    retry: false,
  })
  const contracts = (found.data ?? []).filter(isFo).slice(0, 8)
  return (
    <div className="flex flex-col gap-1.5">
      <label className="flex flex-col gap-1.5">
        <span className={LABEL}>Find the contract</span>
        <span className="flex min-h-12 items-center gap-2 rounded-[0.875rem] border border-input bg-card px-3 focus-within:ring-[3px] focus-within:ring-ring/50">
          <Search
            aria-hidden="true"
            className="size-5 shrink-0 text-[color:var(--text-tertiary)]"
          />
          <input
            type="search"
            autoComplete="off"
            spellCheck={false}
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="NIFTY 24000 CE"
            className="h-full min-h-12 min-w-0 flex-1 bg-transparent text-base outline-none"
          />
        </span>
      </label>
      <div aria-live="polite" className="flex flex-col">
        {asked.length >= 2 &&
          (access.apiKey === null ? (
            <Note>The search needs today’s Upstox login. Fill in the fields below instead.</Note>
          ) : found.isError ? (
            <Note>The search is not answering. Fill in the fields below instead.</Note>
          ) : contracts.length === 0 && !found.isFetching ? (
            <Note>
              No contract matches. An expired one is in no list: fill in the fields below.
            </Note>
          ) : (
            contracts.map((r) => (
              <button
                key={`${r.exchange}:${r.symbol}`}
                type="button"
                className={ROW}
                onClick={() => {
                  onPick(r)
                  setText('')
                  setAsked('')
                }}
              >
                <span className="min-w-0 break-all font-semibold">{r.symbol}</span>
                <span className="shrink-0 text-xs font-semibold text-[color:var(--text-tertiary)]">
                  {EXCHANGE_LABELS[r.exchange.toUpperCase() as FoExchange]}
                </span>
              </button>
            ))
          ))}
      </div>
    </div>
  )
}

function Note({ children }: { children: React.ReactNode }) {
  return <p className="px-1 py-1 text-sm text-[color:var(--text-secondary)]">{children}</p>
}

export function FoSheet({
  target,
  onClose,
  tabId,
  accounts,
}: {
  /** Null while the sheet is closed. */
  target: FoTarget | null
  onClose: () => void
  tabId: number
  accounts: readonly Account[]
}) {
  const own = accounts.filter((a) => !a.system)
  const first = own[0]?.id ?? null
  const [form, setForm] = useState<FoForm>(() => emptyForm(dayOfInstant(Date.now()), first))
  const [asking, setAsking] = useState(false)
  const requestId = useRef('')
  const queries = useQueryClient()
  const send = useSend()
  const editing = target?.kind === 'edit' ? target : null
  const key = target === null ? null : editing ? editing.entry.id : 'new'

  // biome-ignore lint/correctness/useExhaustiveDependencies: a fresh form on each opening only
  useEffect(() => {
    if (target === null) return
    setForm(
      target.kind === 'edit'
        ? formOf(target.entry, target.contract)
        : emptyForm(dayOfInstant(Date.now()), first)
    )
    setAsking(false)
    requestId.current = crypto.randomUUID()
    send.clear()
  }, [key])

  if (target === null) return null
  const set = <K extends keyof FoForm>(name: K, value: FoForm[K]) =>
    setForm((was) => ({ ...was, [name]: value }))
  const contract = contractInput(form)
  const entry = entryInput(form)
  const ready = contract !== null && entry !== null && !send.pending

  const finish = (book: FoBook) => {
    queries.setQueryData([...PORTFOLIO_KEY, 'fo', tabId], book)
    void queries.invalidateQueries({ queryKey: PORTFOLIO_KEY })
    onClose()
  }
  const save = async () => {
    if (!ready || contract === null || entry === null) return
    await send.run(async () => {
      finish(
        done(
          editing
            ? await changeFo({ id: editing.entry.id, version: editing.entry.version, entry })
            : await addFo({ id: tabId, request_id: requestId.current, contract, entry })
        )
      )
    })
  }
  const remove = async () => {
    if (!editing) return
    await send.run(async () => {
      finish(done(await deleteFo({ id: editing.entry.id, version: editing.entry.version })))
    })
  }
  const pick = (r: SearchResult) => {
    const found = contractOfSymbol(r.symbol)
    if (found === null) return
    setForm((was) => ({
      ...was,
      exchange: r.exchange.toUpperCase() as FoExchange,
      underlying: found.underlying,
      expiry: dayToInput(found.expiry),
      kind: found.option_type,
      strike: found.strike_u ? String(found.strike_u / 10_000) : '',
      lotSize: r.lotsize ? String(r.lotsize) : '',
    }))
  }

  return (
    <BottomSheet
      open
      onOpenChange={(next) => !next && onClose()}
      title={editing ? 'Change the F&O trade' : 'Add an F&O trade'}
      description={
        editing ? editing.contract.name : 'A record of a trade you made. No order is placed.'
      }
    >
      <form
        className="flex flex-col gap-4 overflow-y-auto px-4 pb-4"
        onSubmit={(event) => {
          event.preventDefault()
          void save()
        }}
      >
        {own.length === 0 && <ProblemLine problem={{ message: NO_ACCOUNT }} />}
        {!editing && (
          <>
            <Find onPick={pick} />
            <Choices
              legend="Traded on"
              options={FO_EXCHANGES}
              labels={EXCHANGE_LABELS}
              value={form.exchange}
              onChange={(v) => set('exchange', v)}
            />
            <Choices
              legend="Contract"
              options={FO_KINDS}
              labels={KIND_LABELS}
              value={form.kind}
              onChange={(v) => set('kind', v)}
            />
            <div className="grid grid-cols-2 gap-2">
              <Box
                label="Index or share"
                inputMode="text"
                value={form.underlying}
                onChange={(v) => set('underlying', v)}
              />
              <Box
                label="Expiry"
                type="date"
                value={form.expiry}
                onChange={(v) => set('expiry', v)}
              />
              {form.kind !== 'FUT' && (
                <Box label="Strike (₹)" value={form.strike} onChange={(v) => set('strike', v)} />
              )}
              <Box
                label="Lot size"
                inputMode="numeric"
                value={form.lotSize}
                onChange={(v) => set('lotSize', v)}
                hint="Empty for a contract that still trades"
              />
            </div>
          </>
        )}
        <Choices
          legend="You"
          options={['BUY', 'SELL'] as const}
          labels={{ BUY: 'Bought', SELL: 'Sold' }}
          value={form.side}
          onChange={(v) => set('side', v)}
        />
        <div className="grid grid-cols-2 gap-2">
          <Box
            label="Lots"
            inputMode="numeric"
            value={form.lots}
            onChange={(v) => set('lots', v)}
          />
          <Box label="Price of one unit (₹)" value={form.price} onChange={(v) => set('price', v)} />
          <Box label="On" type="date" value={form.date} onChange={(v) => set('date', v)} />
          <Box
            label="Charges (₹)"
            value={form.charges}
            onChange={(v) => set('charges', v)}
            hint="All of them, STT too"
          />
        </div>
        <label className="flex flex-col gap-1.5">
          <span className={LABEL}>Account</span>
          <select
            className={FIELD}
            value={form.accountId ?? ''}
            onChange={(e) => set('accountId', Number(e.target.value))}
          >
            {own.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </label>
        <Box
          label="Note (optional)"
          inputMode="text"
          value={form.note}
          onChange={(v) => set('note', v)}
        />
        <ProblemLine problem={send.problem} />
        {editing && asking ? (
          <div className="flex flex-col gap-2 rounded-[0.875rem] border border-[color:var(--border-strong)] p-3">
            <p className="text-sm font-semibold">
              Delete this trade of {dayText(editing.entry.trade_date)}? It cannot be brought back.
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                className={cn(SECONDARY, 'flex-1')}
                onClick={() => setAsking(false)}
              >
                Keep it
              </button>
              <button
                type="button"
                className={cn(PRIMARY, 'flex-1')}
                disabled={send.pending}
                onClick={() => void remove()}
              >
                Delete
              </button>
            </div>
          </div>
        ) : (
          <div className="flex gap-2">
            {editing ? (
              <button
                type="button"
                className={cn(SECONDARY, 'flex-1')}
                onClick={() => setAsking(true)}
              >
                Delete
              </button>
            ) : (
              <button type="button" className={cn(SECONDARY, 'flex-1')} onClick={onClose}>
                Cancel
              </button>
            )}
            <button type="submit" className={cn(PRIMARY, 'flex-1')} disabled={!ready}>
              {send.pending ? 'Saving' : 'Save'}
            </button>
          </div>
        )}
      </form>
    </BottomSheet>
  )
}
