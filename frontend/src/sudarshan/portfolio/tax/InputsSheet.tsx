// SUDARSHAN P7 F2 (M7.27): the owner's inputs to the tax working paper (design p7 9.1; owner
// decisions 5, 7, 8, 9): losses brought forward from his filed returns beside SUDARSHAN's own
// figure, the prices of 31 Jan 2018 of the old holdings the paper lists, days marked as delivery,
// purchases from before Upstox's records, buyback tenders, his readings of the open rules,
// how each account counts (an account of his own tabs can be set as not for tax), and which ETFs
// he counts as equity ones (v0.26.0; the kinds never taxed like shares say why instead). Nothing is
// saved before its dry run has said, in the service's sentences, what it changes in the year on
// screen; a changed field asks for the dry run again.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Plus } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { deleteTaxInput, getTaxInputs, PortfolioError, saveTaxInput } from '../api'
import { dayOfInstant } from '../days'
import { Box } from '../sheets/EntryFields'
import { DANGER, FIELD, LABEL, PRIMARY, ProblemLine, SECONDARY } from '../sheets/TabFields'
import { useSend } from '../sheets/useSend'
import { dayText, priceText, quantityText } from '../tab/format'
import { ACCOUNT_KIND_LABELS, CARRY_BUCKETS, type TaxInputs, type TaxPack } from '../types'
import { fyLabel, fyOfDay, rs } from './format'
import {
  ALLOCATE,
  BUCKET_LABELS,
  countedAccounts,
  type Draft,
  draftOf,
  ETF_WORDS,
  etfDraft,
  etfWords,
  FORM_TITLES,
  fmvWanted,
  type InputKind,
  KIND_WORDS,
  type ListKind,
  MODE_WORDS,
  modeDraft,
  newDraft,
  OWN_MODES,
  ownFigure,
  READINGS,
  readingWords,
  rowOf,
  settingsDraft,
} from './inputs'
import { TAX_KEY } from './keys'

const ROW =
  'flex min-h-12 w-full items-center gap-2 py-1.5 text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50'
const ADD = `${SECONDARY} w-full text-[color:var(--brand)]`
/** The kinds entered against one of the taxpayer's accounts that count. */
const ON_ACCOUNT: ReadonlySet<InputKind> = new Set(['day_override', 'opening_lot', 'trade_mark'])

function Choice({
  label,
  value,
  onChange,
  options,
  none = 'Choose',
}: {
  label: string
  value: string
  onChange: (value: string) => void
  options: readonly { value: string; label: string }[]
  /** What the empty choice says; null when there is none. */
  none?: string | null
}) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5">
      <span className={LABEL}>{label}</span>
      <select className={FIELD} value={value} onChange={(e) => onChange(e.target.value)}>
        {none !== null && <option value="">{none}</option>}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}

function Form({
  draft,
  inputs,
  fy,
  onDone,
  onBack,
}: {
  draft: Draft
  inputs: TaxInputs
  fy: number
  onDone: () => void
  onBack: () => void
}) {
  const [fields, setFields] = useState(draft.fields)
  const [effect, setEffect] = useState<string[] | null>(null)
  const [removing, setRemoving] = useState(false)
  const send = useSend()
  const requestId = useRef(crypto.randomUUID())
  const set = (name: string) => (value: string) => {
    setFields((was) => ({ ...was, [name]: value }))
    setEffect(null) // the dry run spoke of other values
    send.clear()
  }
  const args = {
    kind: draft.kind,
    row: rowOf({ ...draft, fields }, inputs.member_id),
    id: draft.id,
    version: draft.version,
  }
  const check = () =>
    send.run(async () => {
      const result = await saveTaxInput({
        ...args,
        dry_run: true,
        fy,
        // A row that names no one (a price, an ETF's tag) is tried on this taxpayer's paper.
        ...('member_id' in args.row ? {} : { member: inputs.member_id }),
      })
      if (result.enabled) setEffect(result.data.effect)
    })
  const save = async () => {
    if (await send.run(() => saveTaxInput({ ...args, request_id: requestId.current }))) onDone()
  }
  const remove = async () => {
    const { id, version } = draft
    if (id === undefined || version === undefined) return
    if (await send.run(() => deleteTaxInput({ id, version, kind: draft.kind }))) onDone()
  }
  const running = fyOfDay(dayOfInstant(Date.now()))
  const kept = draft.kind === 'equity_etf' && draft.id !== undefined
  return (
    <div className="flex flex-col gap-3">
      <h3 className="text-base font-bold">{FORM_TITLES[draft.kind]}</h3>
      {draft.kind === 'equity_etf' && (
        <>
          <p className="flex flex-col">
            <span className="text-[0.9375rem] font-semibold break-words">{fields.name}</span>
            <span className="text-xs break-all text-[color:var(--text-tertiary)]">
              {fields.isin}
            </span>
          </p>
          <p className="text-sm text-[color:var(--text-secondary)]">
            {kept ? ETF_WORDS.tagged : ETF_WORDS.about}
          </p>
        </>
      )}
      {draft.kind === 'account_mode' && (
        <>
          <p className="text-[0.9375rem] font-semibold break-words">
            {inputs.accounts.find((a) => a.id === draft.id)?.name}
          </p>
          <Choice
            label="How it counts for tax"
            value={fields.tax_mode ?? ''}
            onChange={set('tax_mode')}
            options={OWN_MODES.map((mode) => ({ value: mode, label: MODE_WORDS[mode] }))}
          />
          <p className="text-xs text-[color:var(--text-tertiary)]">
            An account that is not for tax is left out of the working paper: its sales, its
            dividends and its losses. Its entries stay in its tab.
          </p>
        </>
      )}
      {draft.kind === 'carry' && (
        <>
          <Choice
            label="Financial year of the loss"
            value={fields.loss_fy ?? ''}
            onChange={set('loss_fy')}
            options={Array.from({ length: 8 }, (_, n) => running - 1 - n).map((year) => ({
              value: String(year),
              label: fyLabel(year),
            }))}
          />
          <Choice
            label="Kind of loss"
            value={fields.bucket ?? ''}
            onChange={set('bucket')}
            options={CARRY_BUCKETS.map((bucket) => ({
              value: bucket,
              label: BUCKET_LABELS[bucket],
            }))}
          />
          <Box
            label="Loss carried forward, in rupees"
            value={fields.amount ?? ''}
            onChange={set('amount')}
            hint="As your filed return for that year shows it."
          />
        </>
      )}
      {draft.kind === 'settings' && (
        <>
          {READINGS.map((reading) => {
            const words: Record<string, string> = reading.words
            return (
              <Choice
                key={reading.name}
                label={reading.label}
                value={fields[reading.name] ?? ''}
                onChange={set(reading.name)}
                none={`${words[reading.values[0]]} (the usual reading)`}
                options={reading.values.slice(1).map((value) => ({ value, label: words[value] }))}
              />
            )
          })}
          <Choice
            label={ALLOCATE.label}
            value={fields.allocate_expenses ?? 'yes'}
            onChange={set('allocate_expenses')}
            none={null}
            options={[
              { value: 'yes', label: `${ALLOCATE.yes} (the usual reading)` },
              { value: 'no', label: ALLOCATE.no },
            ]}
          />
          <p className="text-xs text-[color:var(--text-tertiary)]">
            The law leaves these open. Ask your CA which reading to use.
          </p>
        </>
      )}
      {ON_ACCOUNT.has(draft.kind) && (
        <Choice
          label="Account"
          value={fields.account_id ?? ''}
          onChange={set('account_id')}
          options={countedAccounts(inputs).map((a) => ({ value: String(a.id), label: a.name }))}
        />
      )}
      {(draft.kind === 'fmv' || ON_ACCOUNT.has(draft.kind)) && (
        <Box
          label="ISIN of the share"
          value={fields.isin ?? ''}
          onChange={set('isin')}
          inputMode="text"
          hint="12 letters and digits, such as INE002A01018."
        />
      )}
      {draft.kind === 'fmv' && (
        <Box
          label="Highest price on 31 January 2018, in rupees"
          value={fields.price ?? ''}
          onChange={set('price')}
          hint="For one share, not adjusted for a later split or bonus."
        />
      )}
      {draft.kind === 'day_override' && (
        <Box
          label="Day to count as delivery"
          type="date"
          value={fields.day ?? ''}
          onChange={set('day')}
        />
      )}
      {draft.kind === 'opening_lot' && (
        <>
          <Box
            label="Day it was bought"
            type="date"
            value={fields.acquired_day ?? ''}
            onChange={set('acquired_day')}
          />
          <Box
            label="Quantity bought"
            value={fields.qty ?? ''}
            onChange={set('qty')}
            hint="As bought on that day, before any later split or bonus."
          />
          <Box
            label="What it cost in all, in rupees"
            value={fields.cost ?? ''}
            onChange={set('cost')}
            hint="For the whole quantity, not for one share."
          />
          <Box
            label="Note (optional)"
            value={fields.note ?? ''}
            onChange={set('note')}
            inputMode="text"
          />
        </>
      )}
      {draft.kind === 'trade_mark' && (
        <>
          <Box
            label="Day of the tender"
            type="date"
            value={fields.day ?? ''}
            onChange={set('day')}
          />
          <Box label="Quantity tendered" value={fields.qty ?? ''} onChange={set('qty')} />
          <Box
            label="Buyback price for one share, in rupees"
            value={fields.price ?? ''}
            onChange={set('price')}
          />
          <Box
            label="Upstox’s trade id (optional)"
            value={fields.trade_id ?? ''}
            onChange={set('trade_id')}
            inputMode="text"
            hint="Fill it when Upstox’s trade history lists the tender as a sale: that sale is then counted as the buyback. Leave it empty when the history has no row for it."
          />
        </>
      )}
      <ProblemLine problem={send.problem} />
      {effect !== null && (
        <section
          aria-label="What this changes"
          className="rounded-[0.875rem] border border-[color:var(--brand)] bg-[color:var(--brand-tint)] px-3 py-2"
        >
          <h4 className="text-sm font-bold">What this changes</h4>
          {effect.map((line) => (
            <p key={line} className="text-sm">
              {line}
            </p>
          ))}
          <p className="pt-1 text-xs text-[color:var(--text-secondary)]">
            Nothing is saved until you tap Save.
          </p>
        </section>
      )}
      {/* A tag that is kept has nothing to change: it is only taken off. */}
      {kept ? null : effect === null ? (
        <button
          type="button"
          className={PRIMARY}
          disabled={send.pending}
          onClick={() => void check()}
        >
          {send.pending ? 'Working it out' : 'See what it changes'}
        </button>
      ) : (
        <button
          type="button"
          className={PRIMARY}
          disabled={send.pending}
          onClick={() => void save()}
        >
          {send.pending ? 'Saving' : 'Save'}
        </button>
      )}
      <button type="button" className={SECONDARY} disabled={send.pending} onClick={onBack}>
        Back to the list
      </button>
      {draft.id !== undefined &&
        draft.kind !== 'account_mode' &&
        draft.kind !== 'settings' &&
        (removing ? (
          <button
            type="button"
            className={DANGER}
            disabled={send.pending}
            onClick={() => void remove()}
          >
            {kept ? 'Yes, remove the tag' : 'Yes, remove this entry'}
          </button>
        ) : (
          <button type="button" className={SECONDARY} onClick={() => setRemoving(true)}>
            {kept ? 'Remove the tag' : 'Remove this entry'}
          </button>
        ))}
    </div>
  )
}

function Group({
  kind,
  children,
  onAdd,
  empty,
}: {
  kind: ListKind
  children: React.ReactNode
  onAdd: () => void
  empty: boolean
}) {
  return (
    <section aria-label={KIND_WORDS[kind].title} className="flex flex-col gap-1">
      <h3 className="text-base font-bold">{KIND_WORDS[kind].title}</h3>
      {empty && (
        <p className="text-sm text-[color:var(--text-secondary)]">{KIND_WORDS[kind].none}</p>
      )}
      <ul className="flex flex-col divide-y divide-[color:var(--divider)]">{children}</ul>
      <button type="button" className={ADD} onClick={onAdd}>
        <Plus aria-hidden="true" className="size-4" />
        {KIND_WORDS[kind].add}
      </button>
    </section>
  )
}

function Item({
  title,
  sub,
  figure,
  onOpen,
}: {
  title: string
  sub?: string | null
  figure?: string
  onOpen?: () => void
}) {
  const body = (
    <>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-[0.9375rem] font-semibold break-words">{title}</span>
        {sub && <span className="text-xs text-[color:var(--text-tertiary)]">{sub}</span>}
      </span>
      {figure && <span className="shrink-0 text-[0.9375rem] whitespace-nowrap">{figure}</span>}
      {onOpen && <ChevronRight aria-hidden="true" className="size-4 shrink-0" />}
    </>
  )
  return (
    <li>
      {onOpen ? (
        <button type="button" className={ROW} onClick={onOpen}>
          {body}
        </button>
      ) : (
        <div className={ROW}>{body}</div>
      )}
    </li>
  )
}

function Lists({
  inputs,
  pack,
  onDraft,
}: {
  inputs: TaxInputs
  pack: TaxPack | undefined
  onDraft: (draft: Draft) => void
}) {
  const mine = inputs.carries.filter((row) => row.source === 'owner')
  const computed = inputs.carries.filter((row) => row.source === 'computed')
  const wanted = fmvWanted(pack, inputs)
  const names = new Map(inputs.accounts.map((a) => [a.id, a.name]))
  const etfs = inputs.etfs ?? []
  return (
    <div className="flex flex-col gap-5">
      <Group kind="carry" empty={mine.length === 0} onAdd={() => onDraft(newDraft('carry'))}>
        {mine.map((row) => {
          const own = ownFigure(pack, row)
          return (
            <Item
              key={row.id}
              title={`${BUCKET_LABELS[row.bucket]} of ${fyLabel(row.loss_fy)}`}
              sub={
                own
                  ? `Your figure is used. SUDARSHAN’s own figure: ${rs(own.paise)}`
                  : 'Your figure'
              }
              figure={rs(row.paise)}
              onOpen={() => onDraft(draftOf('carry', row))}
            />
          )
        })}
        {computed.map((row) => (
          <Item
            key={row.id}
            title={`${BUCKET_LABELS[row.bucket]} of ${fyLabel(row.loss_fy)}`}
            sub="SUDARSHAN’s own figure, from the years it can read"
            figure={rs(row.paise)}
          />
        ))}
      </Group>
      <Group
        kind="fmv"
        empty={inputs.fmvs.length === 0 && wanted.length === 0}
        onAdd={() => onDraft(newDraft('fmv'))}
      >
        {wanted.map((isin) => (
          <Item
            key={isin}
            title={isin}
            sub="A sale waits for this price"
            figure="Add"
            onOpen={() => onDraft(newDraft('fmv', { isin }))}
          />
        ))}
        {inputs.fmvs.map((row) => (
          <Item
            key={row.id}
            title={row.isin}
            figure={priceText(row.fmv_u)}
            onOpen={() => onDraft(draftOf('fmv', row))}
          />
        ))}
      </Group>
      <section aria-label={FORM_TITLES.equity_etf} className="flex flex-col gap-1">
        <h3 className="text-base font-bold">{FORM_TITLES.equity_etf}</h3>
        <ul className="flex flex-col divide-y divide-[color:var(--divider)]">
          {etfs.map((etf) => (
            <Item
              key={etf.isin}
              title={etf.symbol ?? etf.name ?? etf.isin}
              sub={etfWords(etf)}
              figure={etf.id !== null ? 'Change' : etf.not_equity === null ? 'Tag' : undefined}
              onOpen={
                etf.id !== null || etf.not_equity === null
                  ? () => onDraft(etfDraft(etf))
                  : undefined
              }
            />
          ))}
        </ul>
        <p className="text-xs text-[color:var(--text-tertiary)]">
          {etfs.length === 0 ? ETF_WORDS.none : ETF_WORDS.never}
        </p>
      </section>
      <Group
        kind="day_override"
        empty={inputs.day_overrides.length === 0}
        onAdd={() => onDraft(newDraft('day_override'))}
      >
        {inputs.day_overrides.map((row) => (
          <Item
            key={row.id}
            title={`${row.isin} on ${dayText(row.day)}`}
            sub={names.get(row.account_id) ?? null}
            onOpen={() => onDraft(draftOf('day_override', row))}
          />
        ))}
      </Group>
      <Group
        kind="opening_lot"
        empty={inputs.opening_lots.length === 0}
        onAdd={() => onDraft(newDraft('opening_lot'))}
      >
        {inputs.opening_lots.map((row) => (
          <Item
            key={row.id}
            title={row.isin}
            sub={`${quantityText(row.qty_u)} bought ${dayText(row.acquired_day)} · ${
              row.source === 'owner' ? (names.get(row.account_id) ?? '') : 'From Upstox’s report'
            }`}
            figure={rs(row.cost_paise)}
            onOpen={row.source === 'owner' ? () => onDraft(draftOf('opening_lot', row)) : undefined}
          />
        ))}
      </Group>
      <Group
        kind="trade_mark"
        empty={inputs.trade_marks.length === 0}
        onAdd={() => onDraft(newDraft('trade_mark'))}
      >
        {inputs.trade_marks.map((row) => (
          <Item
            key={row.id}
            title={`${row.isin} on ${dayText(row.day)}`}
            sub={`${quantityText(row.qty_u)} at ${priceText(row.price_u)} · ${names.get(row.account_id) ?? ''}`}
            onOpen={() => onDraft(draftOf('trade_mark', row))}
          />
        ))}
      </Group>
      <section aria-label={FORM_TITLES.settings} className="flex flex-col gap-1">
        <h3 className="text-base font-bold">{FORM_TITLES.settings}</h3>
        <ul className="flex flex-col divide-y divide-[color:var(--divider)]">
          {READINGS.map((reading) => (
            <Item
              key={reading.name}
              title={reading.label}
              sub={readingWords(reading, inputs.settings)}
              onOpen={() => onDraft(settingsDraft(inputs.settings))}
            />
          ))}
          <Item
            title={ALLOCATE.label}
            sub={
              inputs.settings.allocate_expenses
                ? `${ALLOCATE.yes} (the usual reading)`
                : ALLOCATE.no
            }
            onOpen={() => onDraft(settingsDraft(inputs.settings))}
          />
        </ul>
      </section>
      <section aria-label="Accounts" className="flex flex-col gap-1">
        <h3 className="text-base font-bold">Accounts</h3>
        <ul className="flex flex-col divide-y divide-[color:var(--divider)]">
          {inputs.accounts.map((account) => (
            <Item
              key={account.id}
              title={account.name}
              sub={`${ACCOUNT_KIND_LABELS[account.kind]} · ${MODE_WORDS[account.tax_mode]}`}
              figure={account.kind === 'upstox' ? undefined : 'Change'}
              onOpen={account.kind === 'upstox' ? undefined : () => onDraft(modeDraft(account))}
            />
          ))}
        </ul>
        <p className="text-xs text-[color:var(--text-tertiary)]">
          The Upstox account always counts from Upstox’s reports. An account of your own tabs counts
          from its entries, or can be set as not for tax.
        </p>
      </section>
    </div>
  )
}

export function InputsSheet({
  open,
  onClose,
  pack,
  member,
  fy,
  etf = null,
}: {
  open: boolean
  onClose: () => void
  pack: TaxPack | undefined
  member: number | undefined
  fy: number
  /** Opened to tag this ETF (its ISIN, from a sale outside the paper): its form comes first. */
  etf?: string | null
}) {
  const queries = useQueryClient()
  const [draft, setDraft] = useState<Draft | null>(null)
  const inputs = useQuery({
    queryKey: [...TAX_KEY, 'inputs', member ?? null] as const,
    queryFn: async ({ signal }) => {
      const result = await getTaxInputs({ member }, signal)
      if (!result.enabled) {
        throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
      }
      return result.data
    },
    enabled: open,
    retry: false,
    refetchOnWindowFocus: false,
  })
  useEffect(() => {
    if (!open) setDraft(null)
  }, [open])
  const asked = open && etf !== null ? inputs.data?.etfs?.find((e) => e.isin === etf) : undefined
  // biome-ignore lint/correctness/useExhaustiveDependencies: once for each ETF the sheet is opened on, never again when the list is read anew
  useEffect(() => {
    if (asked) setDraft(etfDraft(asked))
  }, [asked?.isin])
  return (
    <BottomSheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title="Inputs"
      description="For the working paper. Verify with your CA."
      step={draft === null ? 'list' : `form-${draft.kind}-${draft.id ?? 'new'}`}
    >
      {inputs.error ? (
        <ProblemLine problem={inputs.error as PortfolioError} />
      ) : inputs.data === undefined ? (
        <p className="py-4 text-sm text-[color:var(--text-secondary)]">Reading your inputs.</p>
      ) : draft === null ? (
        <Lists inputs={inputs.data} pack={pack} onDraft={setDraft} />
      ) : (
        <Form
          key={`${draft.kind}-${draft.id ?? 'new'}`}
          draft={draft}
          inputs={inputs.data}
          fy={fy}
          onBack={() => setDraft(null)}
          onDone={() => {
            setDraft(null)
            // The inputs and every year's paper rest on what was just changed.
            void queries.invalidateQueries({ queryKey: TAX_KEY })
          }}
        />
      )}
    </BottomSheet>
  )
}
