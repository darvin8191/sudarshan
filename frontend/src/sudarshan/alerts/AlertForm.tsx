import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronDown, Info, LoaderCircle, Search } from 'lucide-react'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import {
  type AlertDraft,
  type AlertExchange,
  type AlertKind,
  type AlertRow,
  type AlertsError,
  type MarketAlertsState,
  marketAlertsApi,
  type Params,
  type Prefs,
  type PriceOp,
  problemOf,
} from '@/api/marketAlerts'
import { SymbolSearchDialog } from '@/components/trading/SymbolSearchDialog'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import type { SearchRow } from '@/lib/trading/terminal'
import { cn } from '@/lib/utils'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { ACTION, OUTLINED, WarningLine } from '@/sudarshan/books/cards/parts'
import { searchSymbols } from '@/sudarshan/chart/api'
import { useNow } from '@/sudarshan/dashboard/hooks'
import { keyOf, priceOf } from '@/sudarshan/dashboard/live'
import { useFrameLines } from '@/sudarshan/live/useFrameLines'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { describe, isIndex } from '@/sudarshan/watchlist/rows'
import { toast } from '@/utils/toast'
import { PriceLine } from './AlertCard'
import { NO_ANSWER_HOLD_MS, noteDropped } from './actions'
import { BOX, Choices, FIELD, Field, FieldError, LEGEND, SELECT } from './fields'
import { contractOf, FIGURE_KINDS, FIGURE_NOT_FOR, SCREENER_WORDS, startPercent } from './figures'
import {
  type AlertPrefill,
  draftOf,
  endWords,
  type Form,
  formProblem,
  initialForm,
  istToday,
  KINDS,
  kindDefaults,
  moreWords,
  paramsOf,
  shownFields,
  withOwn,
} from './form'
import { type FormParts, HowOften, KindSection } from './KindSection'
import { isOwnKind, partOf } from './kinds'
import { BusyIcon, HELD } from './lines'
import { ALERTS_PATH } from './marketAlerts'
import { needsQuote, segmentOpen } from './measure'
import { dropRow, PREFS_KEY, putRow, STATE_KEY } from './stateCache'
import { useMarketAlertsState } from './useMarketAlertsState'
import { NO_VOLUME, WAY_DEFAULTS, windowsFor } from './volume'
import {
  ALERT_VENUES,
  aheadToday,
  checksAtWords,
  EXPIRY_NOTE,
  foundWords,
  isCovered,
  isDerivative,
  isOther,
  levelFrom,
  marketDayOf,
  NOT_FOR,
  NOT_PLAIN,
  OP_WORDS,
  plainNumber,
  priceNote,
  tickOf,
  timePreview,
  whyNotOn,
} from './words'

export type { AlertPrefill } from './form'

const OPS = Object.entries(OP_WORDS).map(([value, label]) => ({ value: value as PriceOp, label }))
/**
 * What the instrument search offers: what an alert can be set on, and no expression (v0.29.3); each
 * result in words, a contract by its expiry (M10.2, D10).
 */
const OFFERED = { offers: isCovered, words: ALERT_VENUES, says: foundWords }

/** N16.3: the choices folded under "More choices", which a refusal of one opens. */
const MORE_FIELDS: ReadonlySet<string> = new Set([
  'frequency',
  'candle',
  'cooldown_s',
  'ends',
  'channels',
  'note',
])

/**
 * The form for a new alert, or for one already set (M10.3), in a sheet: the instrument, the kind
 * (Price, % move, Day high/low, VWAP) and its fields, how often, the wait between alerts, the end,
 * where it is sent and a note. An edit opens on the alert's own settings and sends them all back,
 * changed or not, but its end only when changed. The level is read back as the engine will read
 * it ("Checks at ₹100.05 (nearest tick)"), and the live price says when a crossing would wait or
 * a level check would fire at once. Save sends once; a refusal marks the field it names, in the
 * server's words.
 */
export function AlertFormSheet({
  row = null,
  prefill = null,
  onClose,
  onSaved,
}: {
  /** The alert to edit; none for a new one. */
  row?: AlertRow | null
  prefill?: AlertPrefill | null
  onClose: () => void
  onSaved: (row: AlertRow, created: boolean) => void
}) {
  const client = useQueryClient()
  const access = usePriceAccess()
  const apiKey = access.apiKey
  const ready = access.state === 'ready'
  const [form, setForm] = useState(() => initialForm(row, prefill))
  // As the page around the form holds it. For MCX and currency it is read here too (from the
  // watchlist or the chart, where nothing holds it): only the service knows when those trade.
  const state = useMarketAlertsState(isOther(form.instrument?.exchange ?? '')).data
  // The version the form opened on: an edit made elsewhere meanwhile meets the server's conflict.
  const [version] = useState(() => row?.version ?? 0)
  const [problem, setProblem] = useState<{ field: string | null; text: string } | null>(() => {
    const why = prefill && whyNotOn(prefill.exchange)
    return why ? { field: 'instrument', text: why } : null
  })
  // `sending` from the tap until the answer; `held` while an answer that never came is looked
  // for in the alerts, Save off meanwhile so a second tap cannot make a second alert.
  const [saving, setSaving] = useState<'sending' | 'held' | null>(null)
  const once = useRef(false)
  // Whether the form is still open: an answer that comes after it closed opens nothing.
  const isOpen = useRef(true)
  const holdTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(() => {
    isOpen.current = true
    return () => {
      isOpen.current = false
      if (holdTimer.current) clearTimeout(holdTimer.current)
    }
  }, [])
  const navigate = useNavigate()

  // The instrument search is a history entry of its own over the form's, so the phone's Back
  // closes the search before the form. The entry keeps the host's state (its overlay's mark,
  // a watchlist symbol, the chart's sheet) and adds its own.
  const location = useLocation()
  const searching = (location.state as { sdAlertSearch?: unknown } | null)?.sdAlertSearch === true
  const searchClosedFor = useRef<string | null>(null)
  const openSearch = () => {
    if (searching) return
    const { pathname, search, hash } = location
    const held = location.state !== null && typeof location.state === 'object' ? location.state : {}
    navigate({ pathname, search, hash }, { state: { ...held, sdAlertSearch: true } })
  }
  // A pick closes the search and the dialog then says it closed: one step back for both.
  const closeSearch = () => {
    if (!searching || searchClosedFor.current === location.key) return
    searchClosedFor.current = location.key
    navigate(-1)
  }
  const ids = useId()
  const fieldId = (field: string) => `${ids}-${field}`
  const inputId = (field: string) => `${ids}-input-${field}`

  const { instrument } = form
  const part = partOf(form.kind)
  const index = instrument !== null && isIndex(instrument.exchange)
  // A stock in its closing auction says so, not "Delayed": the auction is known from the alert
  // being edited, or from any alert the page holds on the same instrument.
  const known = useMemo(() => {
    if (!instrument) return null
    const same = (each: AlertRow | null): each is AlertRow =>
      each !== null &&
      each.symbol === instrument.symbol &&
      each.exchange === instrument.exchange &&
      each.auction !== null
    return [row, ...(state?.alerts ?? [])].find(same) ?? null
  }, [instrument, row, state])
  const draftRow = useMemo(
    () =>
      ({
        kind: form.kind,
        params: paramsOf(form),
        symbol: instrument?.symbol ?? '',
        exchange: instrument?.exchange ?? 'NSE',
        auction: known?.auction ?? null,
        check: known?.check?.code === 'closing_auction' ? known.check : null,
      }) as unknown as AlertRow,
    [form, instrument, known]
  )
  const instruments = useMemo(
    () => (instrument ? [{ symbol: instrument.symbol, exchange: instrument.exchange }] : []),
    [instrument]
  )
  const { lines, feed } = useFrameLines({
    instruments,
    mode: needsQuote(draftRow) ? 'Quote' : 'LTP',
    enabled: ready,
  })
  const line = instrument ? lines.get(keyOf(instrument.symbol, instrument.exchange)) : undefined
  // Until its first tick, the price the form opened with, for that instrument only.
  const opened =
    prefill &&
    instrument &&
    prefill.symbol === instrument.symbol &&
    prefill.exchange.toUpperCase() === instrument.exchange
      ? prefill.price
      : null
  const ltp = priceOf(line)?.ltp ?? opened
  const watched =
    form.source === 'bid'
      ? (line?.data.bid_price ?? null)
      : form.source === 'ask'
        ? (line?.data.ask_price ?? null)
        : ltp

  // N16.3 (decision O12): the level is not filled from the live price; that price is its hint, so
  // the form never opens on a caution that the price is already there. A form opened from a
  // symbol starts empty too, the price it opened with as the hint until the first tick.
  const levelHint = ltp !== null ? levelFrom(ltp, instrument?.exchange) : undefined

  const change = (next: (now: Form) => Form, field?: string) => {
    setForm(next)
    if (!field || problem?.field === field || problem?.field === null) setProblem(null)
  }
  const set = (patch: Partial<Form>, field?: string) =>
    change((now) => ({ ...now, ...patch }), field)
  /** The kind's own fields, for a kind with a module of its own (kinds.ts). */
  const setOwn = (patch: object, field?: string) => change((now) => withOwn(now, patch), field)
  // A number typed as anything but plain digits is refused at once, in the form's own words.
  const setLevel = (level: string) => {
    set({ level }, 'level')
    if (!plainNumber(level)) setProblem({ field: 'level', text: NOT_PLAIN.level })
  }
  // A kind brings its own defaults only when it changes: the one already pressed keeps the rest.
  const pickKind = (kind: AlertKind) => {
    if (kind === form.kind) return
    const start =
      kind === 'oi' && instrument && form.oiPercent === ''
        ? { oiPercent: startPercent(instrument.symbol, instrument.exchange) }
        : {}
    // a volume alert keeps the way last picked, with that way's own frequency
    const way = kind === 'volume' ? WAY_DEFAULTS[form.volWay] : {}
    set({ ...kindDefaults(kind), ...start, ...way }, 'kind')
  }
  // Open interest is a contract's and IV and delta an option's; IV also waits for its unit,
  // before any instrument is picked too (the instrument's own reason comes first once it is).
  const contract = instrument ? contractOf(instrument.symbol, instrument.exchange) : null
  const kindOff = (kind: AlertKind): string | undefined => {
    if (kind === 'vwap') return index ? NOT_FOR.indexVwap : undefined
    if (kind === 'volume') return index ? NO_VOLUME : undefined
    if (isOwnKind(kind)) {
      return instrument ? partOf(kind).off?.(instrument.symbol, instrument.exchange) : undefined
    }
    if (!FIGURE_KINDS.has(kind)) return undefined
    const unit = kind === 'iv' && state?.iv && !state.iv.ready ? state.iv.reason : undefined
    if (!instrument) return unit
    if (kind === 'oi') return contract ? undefined : FIGURE_NOT_FOR.contract
    return contract === 'option' ? unit : FIGURE_NOT_FOR.option
  }
  // A refusal marks its field where the field is on screen, and shows above Save otherwise.
  const shown = shownFields(form).add('instrument').add('channels')
  const marked = problem?.field && shown.has(problem.field) ? problem.field : null
  // N16.3: How often, Wait, Ends, Send to and Note fold under one row for a new alert (an edit
  // opens with them shown). A refusal of one of them opens the fold, and it stays open.
  const [more, setMore] = useState(row !== null)
  const folded =
    marked !== null && MORE_FIELDS.has(marked) && !(marked === 'candle' && part?.candles)
  const open = more || folded
  useEffect(() => {
    if (folded) setMore(true)
  }, [folded])
  const errorOf = (field: string) =>
    marked === field && problem ? <FieldError id={fieldId(field)} text={problem.text} /> : null
  const invalid = (field: string) =>
    marked === field ? { 'aria-invalid': true, 'aria-describedby': fieldId(field) } : {}
  // biome-ignore lint/correctness/useExhaustiveDependencies: each new refusal is the trigger
  useEffect(() => {
    if (marked) document.getElementById(`${ids}-${marked}`)?.scrollIntoView({ block: 'center' })
  }, [ids, marked, problem])

  const name = instrument ? describe(instrument.symbol, instrument.exchange).title : ''
  const checksAt =
    instrument && form.kind === 'price'
      ? checksAtWords(instrument.exchange, form.op, form.level, instrument.tick, instrument.symbol)
      : null
  const hint =
    instrument && form.kind === 'price'
      ? priceNote(name, instrument.exchange, form.op, form.level, watched, instrument.symbol)
      : null
  const marketDay = instrument
    ? marketDayOf(state?.markets, instrument.symbol, instrument.exchange)
    : null
  // Where alerts go by default, read from the server each time the form opens: the switches
  // take a tap only once that read has answered (/state's copy only fills in meanwhile).
  const settings = useQuery<Prefs, AlertsError>({
    queryKey: PREFS_KEY,
    queryFn: marketAlertsApi.prefs,
    placeholderData: state?.prefs,
    staleTime: 0,
    retry: false,
  })
  const settled =
    settings.data !== undefined &&
    !settings.isPlaceholderData &&
    !settings.isFetching &&
    !settings.isError
  const channels = form.channels ?? settings.data ?? null
  const parts: FormParts = {
    form,
    set,
    setOwn,
    refuse: (field, text) => setProblem({ field, text }),
    errorOf,
    invalid,
    inputId,
    price: ltp,
    pickInstrument: (symbol, exchange) =>
      isCovered(exchange) &&
      set({ instrument: { symbol, exchange, tick: tickOf(exchange, null) } }, 'instrument'),
    editing: row !== null,
  }

  const pick = (found: SearchRow) => {
    closeSearch()
    const exchange = String(found.exchange ?? '').toUpperCase()
    if (!isCovered(exchange)) {
      setProblem({ field: 'instrument', text: whyNotOn(exchange) ?? NOT_FOR.exchange })
      return
    }
    const quoted = isIndex(exchange) // no VWAP, no bid or ask
    // A kind the new instrument has no figure for gives way to Price, as VWAP does on an index.
    const now = contractOf(String(found.symbol), exchange)
    const lost =
      (quoted && (form.kind === 'vwap' || form.kind === 'volume')) ||
      (form.kind === 'oi' && now === null) ||
      ((form.kind === 'iv' || form.kind === 'greek') && now !== 'option') ||
      part?.off?.(String(found.symbol), exchange) !== undefined
    set(
      {
        instrument: {
          symbol: String(found.symbol),
          exchange,
          tick: tickOf(exchange, found.tick_size),
        },
        level: '',
        ...(form.kind === 'oi' && !row
          ? { oiPercent: startPercent(String(found.symbol), exchange) }
          : {}),
        ...(lost ? kindDefaults('price') : {}),
        ...(quoted ? { source: 'ltp' as const } : {}),
        // An hour's window fits a day of MCX or currency, and none of NSE or BSE.
        ...(windowsFor(exchange).some(({ value, off }) => off && value === form.volWindow)
          ? { volWindow: 5 as const }
          : {}),
      },
      'instrument'
    )
  }
  const search = useCallback(
    (query: string, exchange?: string, limit?: number) =>
      apiKey ? searchSymbols(apiKey, query, exchange, limit) : Promise.resolve([]),
    [apiKey]
  )

  const save = async () => {
    if (!instrument || once.current) return
    const typed = formProblem(form)
    if (typed) {
      setProblem(typed)
      return
    }
    once.current = true
    setSaving('sending')
    setProblem(null)
    const draft = draftOf(form, instrument, ltp)
    // The alerts as they stood before the tap: one there afterwards and not before is this one.
    const before = client.getQueryData<MarketAlertsState>(STATE_KEY)
    const done = (saved: AlertRow) => {
      if (isOpen.current) onSaved(saved, !row)
      // Closed meanwhile: say it was saved, and open nothing over what the owner went back to.
      else toastAlertSet(saved, navigate, !row)
    }
    try {
      const saved = row
        ? await marketAlertsApi.change(row.id, { version, action: 'edit', alert: draft })
        : await marketAlertsApi.create(draft)
      client.setQueryData<MarketAlertsState>(STATE_KEY, (held) =>
        held ? putRow(held, saved) : held
      )
      done(saved)
    } catch (error) {
      const found = problemOf(error)
      if (found.code === 'unanswered') {
        // It may have been saved. Save stays off while the alerts are read again, and the
        // form closes onto the alert if it is there; otherwise Save works again after a while.
        if (isOpen.current) {
          setSaving('held')
          setProblem({ field: null, text: NO_ANSWER_SAVE })
        }
        holdTimer.current = setTimeout(() => {
          holdTimer.current = null
          once.current = false
          if (isOpen.current) setSaving(null)
        }, NO_ANSWER_HOLD_MS)
        const landed = await savedMeanwhile(client, draft, row, version, before)
        if (landed) done(landed)
        return
      }
      once.current = false
      if (isOpen.current) setSaving(null)
      if (found.code === 'gone' && row) {
        noteDropped(row.id)
        client.setQueryData<MarketAlertsState>(STATE_KEY, (held) =>
          held ? dropRow(held, row.id) : held
        )
        if (isOpen.current) toast.info(found.message)
        return
      }
      if (found.code === 'conflict' || found.code === 'refused') {
        void client.invalidateQueries({ queryKey: STATE_KEY })
      }
      if (isOpen.current) setProblem({ field: found.field, text: found.message })
    }
  }

  const general = problem && !marked ? problem.text : null

  return (
    <BottomSheet
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={row ? 'Edit alert' : 'New alert'}
      description={instrument ? describe(instrument.symbol, instrument.exchange).detail : undefined}
    >
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          void save()
        }}
        className="@container flex flex-col gap-4"
      >
        <section className={FIELD} aria-label="Instrument">
          {/* An alert on a position is picked from the positions (PositionKind), not searched. */}
          {form.kind !== 'position' && (
            <button
              type="button"
              onClick={openSearch}
              aria-describedby={marked === 'instrument' ? fieldId('instrument') : undefined}
              className={cn(OUTLINED, 'justify-between')}
            >
              <span className="truncate">{instrument ? name : 'Pick an instrument'}</span>
              <span className="inline-flex items-center gap-1 text-sm text-[color:var(--brand)]">
                <Search aria-hidden="true" className="size-4" />
                {instrument ? 'Change' : 'Search'}
              </span>
            </button>
          )}
          <AccessNotice access={access} />
          {instrument && ready && (
            <FormPrice
              row={draftRow}
              line={line}
              feed={feed}
              marketOpen={
                marketDay?.open ??
                segmentOpen(state?.segments, {
                  instrument_key: `${SEGMENT[instrument.exchange]}|`,
                })
              }
              ivUnit={state?.iv?.unit ?? null}
            />
          )}
          {marketDay && (
            <p className="text-sm font-medium text-[color:var(--text-secondary)]">
              {marketDay.words}
            </p>
          )}
          {marketDay?.calendar && (
            <p className="text-xs font-medium text-muted-foreground">{marketDay.calendar}</p>
          )}
          {errorOf('instrument')}
        </section>

        <Choices
          legend="Alert when"
          value={form.kind}
          options={KINDS.map((kind) => ({ ...kind, off: kindOff(kind.value) })).filter(
            ({ value, off }) => off === undefined || !partOf(value)?.rare || value === form.kind
          )}
          onPick={pickKind}
          error={errorOf('kind')}
          oneRow
          // Price is where a form opens; the fields of another kind take the room of the reasons
          // an index has (four, half a small screen).
          picked={form.kind !== 'price'}
        />

        {form.kind === 'price' && (
          <>
            <Field id={inputId('op')} label="Check" after={errorOf('op')} beside>
              <select
                id={inputId('op')}
                value={form.op}
                onChange={(event) => set({ op: event.target.value as PriceOp }, 'op')}
                className={SELECT}
                {...invalid('op')}
              >
                {OPS.map((op) => (
                  <option key={op.value} value={op.value}>
                    {op.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field
              id={inputId('level')}
              label="Price level"
              beside
              after={
                <>
                  {checksAt && (
                    <span className="text-sm font-medium text-[color:var(--text-secondary)]">
                      {checksAt}
                    </span>
                  )}
                  {errorOf('level')}
                </>
              }
            >
              <Input
                id={inputId('level')}
                inputMode="decimal"
                autoComplete="off"
                value={form.level}
                placeholder={levelHint}
                onChange={(event) => setLevel(event.target.value)}
                className={BOX}
                {...invalid('level')}
              />
            </Field>
            {hint?.warn && <WarningLine text={hint.text} />}
            {hint && !hint.warn && (
              <p className="flex items-start gap-1.5 text-sm font-medium text-[color:var(--info)]">
                <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                {hint.text}
              </p>
            )}
            <Choices
              legend="Watch"
              value={form.source}
              options={[
                { value: 'ltp' as const, label: 'Last price' },
                {
                  value: 'bid' as const,
                  label: 'Bid',
                  off: index ? NOT_FOR.indexQuotes : undefined,
                },
                {
                  value: 'ask' as const,
                  label: 'Ask',
                  off: index ? NOT_FOR.indexQuotes : undefined,
                },
              ]}
              onPick={(source) =>
                set(
                  {
                    source,
                    frequency:
                      source !== 'ltp' && form.frequency === 'at_close' ? 'once' : form.frequency,
                  },
                  'source'
                )
              }
              error={errorOf('source')}
            />
          </>
        )}

        {form.kind === 'time' && (
          <>
            <Field id={inputId('at')} label="At" after={errorOf('at')}>
              <Input
                id={inputId('at')}
                type="time"
                step={60}
                value={form.at}
                onChange={(event) => set({ at: event.target.value }, 'at')}
                className={BOX}
                {...invalid('at')}
              />
            </Field>
            <Choices
              legend="On"
              value={form.days}
              options={[
                { value: 'trading' as const, label: 'Trading days' },
                { value: 'expiry' as const, label: 'Expiry days' },
              ]}
              onPick={(days) =>
                set(
                  // Alerts read no positions: a new expiry-day reminder says to check them, and
                  // that note goes again on trading days while it is as the form wrote it (L2).
                  days === 'expiry' && !row && form.note.trim() === ''
                    ? { days, note: EXPIRY_NOTE }
                    : days === 'trading' && !row && form.note === EXPIRY_NOTE
                      ? { days, note: '' }
                      : { days },
                  'days'
                )
              }
              error={errorOf('days')}
            />
            <p className="-mt-2 text-xs font-medium text-muted-foreground">
              For a contract, its own expiry day.
            </p>
            {instrument && /^\d\d:\d\d$/.test(form.at) && (
              <TimePreview
                name={name}
                at={form.at}
                days={form.days}
                once={form.frequency === 'once'}
                contract={isDerivative(instrument.exchange)}
              />
            )}
          </>
        )}

        <KindSection {...parts} />

        <button
          type="button"
          aria-expanded={open}
          aria-controls={fieldId('more')}
          onClick={() => setMore(!open)}
          className="flex min-h-12 w-full items-center justify-between gap-3 rounded-[0.875rem] border border-[color:var(--border-strong)] bg-card px-3 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-sm font-semibold">More choices</span>
            <span
              data-testid="more-words"
              className="text-xs font-medium text-[color:var(--text-secondary)]"
            >
              {moreWords({
                form,
                row,
                derivative: instrument !== null && isDerivative(instrument.exchange),
                channels,
              })}
            </span>
          </span>
          <ChevronDown
            aria-hidden="true"
            className={cn('size-5 shrink-0 text-[color:var(--brand)]', open && 'rotate-180')}
          />
        </button>

        {open && (
          <div id={fieldId('more')} className="flex flex-col gap-4">
            <HowOften {...parts} />

            <Choices
              legend="Ends"
              value={form.ends}
              options={[
                row
                  ? { value: 'keep' as const, label: 'As now' }
                  : {
                      value: 'default' as const,
                      label:
                        instrument && isDerivative(instrument.exchange)
                          ? 'At expiry'
                          : 'In 60 days',
                    },
                { value: 'date' as const, label: 'On a date' },
                { value: 'none' as const, label: 'No end' },
              ]}
              onPick={(ends) => set({ ends }, 'ends')}
              error={form.ends === 'date' ? null : errorOf('ends')}
            />
            {row && form.ends === 'keep' && (
              <p className="-mt-2 text-sm font-medium text-[color:var(--text-secondary)]">
                {endWords(row.ends_at)}
              </p>
            )}
            {form.ends === 'date' && (
              <Field id={inputId('ends')} label="Works through" after={errorOf('ends')}>
                <Input
                  id={inputId('ends')}
                  type="date"
                  min={istToday()}
                  value={form.endDate}
                  onChange={(event) => set({ endDate: event.target.value }, 'ends')}
                  className={BOX}
                  {...invalid('ends')}
                />
              </Field>
            )}

            <fieldset className={FIELD}>
              <legend className={LEGEND}>Send to</legend>
              {channels &&
                (['telegram', 'app'] as const).map((channel) => (
                  <label
                    key={channel}
                    className="flex min-h-12 items-center justify-between gap-3 rounded-[0.875rem] border px-3"
                  >
                    <span className="text-sm font-semibold">
                      {channel === 'telegram' ? 'Telegram' : 'App'}
                    </span>
                    <Switch
                      checked={channels[channel]}
                      disabled={form.channels === null && !settled}
                      onCheckedChange={(on) =>
                        set({ channels: { ...channels, [channel]: on } }, 'channels')
                      }
                    />
                  </label>
                ))}
              {form.channels === null ? (
                <SettingsWords settled={settled} error={settings.error} />
              ) : (
                <button
                  type="button"
                  onClick={() => set({ channels: null }, 'channels')}
                  className="min-h-12 self-start text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2"
                >
                  Follow my alert settings instead
                </button>
              )}
              {errorOf('channels')}
            </fieldset>

            <Field id={inputId('note')} label="Note (optional)" after={errorOf('note')}>
              <Input
                id={inputId('note')}
                maxLength={120}
                value={form.note}
                onChange={(event) => set({ note: event.target.value }, 'note')}
                className={BOX}
                {...invalid('note')}
              />
            </Field>
          </div>
        )}

        {/* Where screener hits are set: after the fields (review L4), not between them. */}
        {!row && (
          <p className="flex items-start gap-1.5 text-xs font-medium text-muted-foreground">
            <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
            {SCREENER_WORDS}
          </p>
        )}

        {/* N16.3: Save and Cancel stay at the sheet's foot, with a refusal that names no field on
            screen above them, so a plain alert saves from wherever the form is scrolled. The foot
            sticks to the sheet's very edge: the scrolling part's own bottom padding is taken back
            (-bottom-4), or a strip of the form showed under it (review L4). */}
        <div
          data-testid="form-foot"
          className="sticky -bottom-4 z-10 -mx-4 -mb-4 flex flex-col gap-2 border-t border-[color:var(--divider)] bg-card px-4 pt-3 pb-4"
        >
          {general && (
            <p
              role="alert"
              className="flex items-start gap-1.5 rounded-[0.625rem] bg-[color:var(--down-tint)] px-3 py-2 text-sm font-semibold text-[color:var(--down)]"
            >
              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              {general}
            </p>
          )}
          <div className="grid grid-cols-2 gap-2">
            <button type="button" onClick={onClose} className={OUTLINED}>
              Cancel
            </button>
            <button
              type="submit"
              disabled={!instrument || saving !== null}
              className={cn(ACTION, 'bg-primary text-primary-foreground hover:bg-primary/90', HELD)}
            >
              {saving === 'sending' && <BusyIcon />}
              {saving === 'sending' ? 'Saving' : 'Save'}
            </button>
          </div>
        </div>
      </form>

      <SymbolSearchDialog
        open={searching}
        onOpenChange={(open) => {
          if (!open) closeSearch()
        }}
        search={search}
        initialQuery={instrument?.symbol ?? ''}
        onPick={pick}
        only={OFFERED}
        title="Instrument"
      />
    </BottomSheet>
  )
}

/**
 * A save made away from the Alerts page (a watchlist symbol, the chart), or one whose answer came
 * after the form closed: "Alert set: NIFTY" ("Alert saved" for an edit), the condition in the
 * server's words, and View to the alert's sheet.
 */
export function toastAlertSet(row: AlertRow, go: (to: string) => void, created = true): void {
  const done = created ? 'Alert set' : 'Alert saved'
  toast.success(`${done}: ${describe(row.symbol, row.exchange).title}`, {
    description: row.words.condition,
    duration: 6_000,
    classNames: { actionButton: 'min-h-12 min-w-12' },
    action: { label: 'View', onClick: () => go(`${ALERTS_PATH}?alert=${row.id}`) },
  })
}

export const NO_ANSWER_SAVE =
  'No answer came, so this alert may or may not be saved. Your alerts are read again; look there before saving it again.'

/** How recent a new alert must be to be this form's, when the alerts before the tap are not known. */
const RECENT_MS = 120_000

/** The same level or move, however it was written: "1,000" is "1000.00". */
function sameParams(a: Params, b: Params): boolean {
  const keys = new Set([...Object.keys(a), ...Object.keys(b)])
  for (const key of keys) {
    const x = (a as unknown as Record<string, unknown>)[key]
    const y = (b as unknown as Record<string, unknown>)[key]
    // What the service adds to a draft's params (an open interest alert's contract, a build-up's
    // own way) is not a difference.
    if (y === undefined && (key === 'contract' || key === 'direction')) continue
    if (key === 'level' || key === 'percent') {
      const number = (value: unknown) => Number(String(value).replace(/,/g, ''))
      if (number(x) !== number(y)) return false
    } else if (x !== y) {
      return false
    }
  }
  return true
}

/**
 * After a save that got no answer, the alert it made or changed, if the alerts read again hold
 * it: a new one on the same instrument, kind and params that was not there before the tap (or,
 * not knowing what was, one made in the last two minutes), or the edited one on a later version
 * with the same kind and params. Null when it is not there or the read fails.
 */
async function savedMeanwhile(
  client: QueryClient,
  draft: AlertDraft,
  row: AlertRow | null,
  version: number,
  before: MarketAlertsState | undefined
): Promise<AlertRow | null> {
  try {
    const fresh = await client.fetchQuery({
      queryKey: STATE_KEY,
      queryFn: marketAlertsApi.state,
      staleTime: 0,
    })
    const held = new Set(before?.alerts.map((each) => each.id) ?? [])
    return (
      fresh.alerts.find((each) => {
        if (each.kind !== draft.kind || !sameParams(each.params, draft.params)) return false
        if (row) return each.id === row.id && each.version > version
        if (each.symbol !== draft.symbol || each.exchange !== draft.exchange) return false
        return before ? !held.has(each.id) : fresh.server_time - each.created_at <= RECENT_MS
      }) ?? null
    )
  } catch {
    return null
  }
}

/** What "Send to" follows when the alert has no channels of its own, and whether it is known yet. */
function SettingsWords({ settled, error }: { settled: boolean; error: AlertsError | null }) {
  if (settled) {
    return <p className="text-xs font-medium text-muted-foreground">As in your alert settings.</p>
  }
  if (error) {
    return (
      <p className="flex items-start gap-1.5 text-xs font-medium text-[color:var(--warning-text)]">
        <AlertTriangle aria-hidden="true" className="mt-px size-3.5 shrink-0" />
        {`${error.message} This alert follows your alert settings.`}
      </p>
    )
  }
  return (
    <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
      <LoaderCircle aria-hidden="true" className="size-3.5 animate-spin" />
      Reading your alert settings
    </p>
  )
}

/** The form's price line, its age moved on every second by itself, not by the whole form. */
/**
 * A time alert's preview before it is saved (M10.2 type 9). Once, it names today while today's
 * time is still ahead, so it moves to the next day as the clock passes it with the form open (L2).
 */
function TimePreview({
  name,
  at,
  days,
  once,
  contract,
}: {
  name: string
  at: string
  days: 'trading' | 'expiry'
  once: boolean
  contract: boolean
}) {
  const now = useNow(30_000)
  return (
    <p className="flex items-start gap-1.5 text-sm font-medium text-[color:var(--info)]">
      <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      {timePreview(name, at, days, once, { contract, ahead: aheadToday(at, now) })}
    </p>
  )
}

function FormPrice(props: Omit<Parameters<typeof PriceLine>[0], 'now'>) {
  const now = useNow()
  return <PriceLine {...props} now={now} />
}

/** OpenAlgo's exchange for each segment's key prefix, as spec.py has them. */
const SEGMENT: Record<AlertExchange, string> = {
  NSE: 'NSE_EQ',
  BSE: 'BSE_EQ',
  NFO: 'NSE_FO',
  BFO: 'BSE_FO',
  NSE_INDEX: 'NSE_INDEX',
  BSE_INDEX: 'BSE_INDEX',
  MCX: 'MCX_FO',
  CDS: 'NCD_FO',
  BCD: 'BCD_FO',
}
