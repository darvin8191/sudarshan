import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronDown, Info, LoaderCircle, Search } from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import {
  type AlertDraft,
  type AlertExchange,
  type AlertKind,
  type AlertRow,
  type AlertsError,
  type BreakParams,
  type Candle,
  type FigureParams,
  type Frequency,
  type MarketAlertsState,
  type MoveParams,
  marketAlertsApi,
  type OiParams,
  type Params,
  type Prefs,
  type PriceOp,
  type PriceParams,
  type PriceSource,
  problemOf,
  type TimeParams,
  type VolumeParams,
  type VolumeWindow,
  type VwapParams,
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
import {
  contractOf,
  deltaInRange,
  FIGURE_KINDS,
  FIGURE_NOT_FOR,
  FIGURE_NOT_PLAIN,
  SCREENER_WORDS,
  snap,
  startPercent,
} from './figures'
import { BusyIcon, HELD } from './lines'
import { ALERTS_PATH } from './marketAlerts'
import { needsQuote, segmentOpen } from './measure'
import { OptionKinds } from './OptionKinds'
import { dropRow, PREFS_KEY, putRow, STATE_KEY } from './stateCache'
import { VolumeKind } from './VolumeKind'
import {
  floorOf,
  NO_VOLUME,
  timesInRange,
  VOLUME_NOT_PLAIN,
  type VolumeWay,
  volumeParams,
  WAY_DEFAULTS,
} from './volume'
import {
  aheadToday,
  checksAtWords,
  EXPIRY_NOTE,
  isCovered,
  isDerivative,
  KIND_DEFAULTS,
  levelFrom,
  NOT_FOR,
  NOT_PLAIN,
  OP_WORDS,
  plainNumber,
  priceNote,
  tickOf,
  timePreview,
} from './words'

/** A new alert's instrument and price, from a watchlist symbol or the chart. */
export interface AlertPrefill {
  symbol: string
  exchange: string
  /** The tick the master contract gives, for the "Checks at" hint. */
  tick: string | number | null
  /** The live price when the form opened: the level box's hint until the first tick (O12). */
  price: number | null
  /** The kind the form opens on (an option leg's "Alert on OI, IV or delta"); else Price. */
  kind?: AlertKind
}

interface Picked {
  symbol: string
  exchange: AlertExchange
  tick: string | null
}

export interface Form {
  instrument: Picked | null
  kind: AlertKind
  op: PriceOp
  level: string
  source: PriceSource
  move: MoveParams['direction']
  percent: string
  base: 'close' | 'open'
  side: BreakParams['side']
  after: string
  vwap: VwapParams['direction']
  /** A time alert's clock time ('HH:MM') and its days. */
  at: string
  days: TimeParams['days']
  /** Open interest: a change or a build-up state, a change's way, and the percent. */
  oiWhat: OiParams['what']
  oiWay: 'up' | 'down' | 'either'
  oiPercent: string
  /** An option's IV level in percent, and its delta level without the sign. */
  ivLevel: string
  deltaLevel: string
  /** A volume spike: which way, its window, the multiples of each way, and the least volume. */
  volWay: VolumeWay
  volWindow: VolumeWindow
  volTimes: string
  volDayTimes: string
  volFloor: string
  frequency: Frequency
  candle: Candle
  cooldown: number
  /** `keep` (an edit) and `default` (a new one) leave `ends` out. */
  ends: 'default' | 'keep' | 'date' | 'none'
  endDate: string
  channels: Prefs | null
  note: string
}

export function initialForm(row: AlertRow | null, prefill: AlertPrefill | null): Form {
  const blank: Form = {
    instrument: null,
    kind: 'price',
    op: 'crosses_above',
    level: '',
    source: 'ltp',
    move: 'up',
    percent: '',
    base: 'close',
    side: 'high',
    after: '09:30',
    vwap: 'above',
    at: '09:20',
    days: 'trading',
    oiWhat: 'change',
    oiWay: 'up',
    oiPercent: '',
    ivLevel: '',
    deltaLevel: '',
    volWay: 'window',
    volWindow: 5,
    volTimes: '3',
    volDayTimes: '1.5',
    volFloor: '',
    frequency: 'once',
    candle: 'day',
    cooldown: 0,
    ends: 'default',
    endDate: '',
    channels: null,
    note: '',
  }
  if (!row) {
    if (!prefill || !isCovered(prefill.exchange)) return blank
    const exchange = prefill.exchange.toUpperCase() as AlertExchange
    // Decision O12: the level starts empty from a symbol too; its price is the box's hint.
    return {
      ...blank,
      instrument: { symbol: prefill.symbol, exchange, tick: tickOf(exchange, prefill.tick) },
      oiPercent: startPercent(prefill.symbol, exchange),
      ...(prefill.kind ? kindDefaults(prefill.kind) : {}),
    }
  }
  const params = row.params
  const price = row.kind === 'price' ? (params as PriceParams) : null
  const move = row.kind === 'move' ? (params as MoveParams) : null
  const broken = row.kind === 'day_break' ? (params as BreakParams) : null
  const time = row.kind === 'time' ? (params as TimeParams) : null
  const oi = row.kind === 'oi' ? (params as OiParams) : null
  const figure = row.kind === 'iv' || row.kind === 'greek' ? (params as FigureParams) : null
  const spike = row.kind === 'volume' ? (params as VolumeParams) : null
  return {
    ...blank,
    instrument: { symbol: row.symbol, exchange: row.exchange, tick: row.tick_size },
    kind: row.kind,
    op: price?.op ?? figure?.op ?? blank.op,
    oiWhat: oi?.what ?? 'change',
    oiWay: oi?.direction ?? 'up',
    oiPercent: oi?.percent ?? '',
    ivLevel: row.kind === 'iv' ? (figure?.level ?? '') : '',
    deltaLevel: row.kind === 'greek' ? (figure?.level ?? '') : '',
    volWay: spike?.way ?? blank.volWay,
    volWindow: spike?.way === 'window' ? spike.window : blank.volWindow,
    volTimes: spike?.way === 'window' ? spike.times : blank.volTimes,
    volDayTimes: spike?.way === 'day' ? spike.times : blank.volDayTimes,
    volFloor: spike?.way === 'window' && spike.floor ? String(spike.floor) : '',
    level: price?.level ?? '',
    source: price?.source ?? 'ltp',
    move: move?.direction ?? 'up',
    percent: move?.percent ?? '',
    base: move?.base ?? 'close',
    side: broken?.side ?? 'high',
    after: broken?.after ?? '09:30',
    vwap: row.kind === 'vwap' ? (params as VwapParams).direction : 'above',
    at: time?.at ?? blank.at,
    days: time?.days ?? blank.days,
    frequency: row.frequency,
    candle: row.candle_min === null || row.candle_min === 0 ? 'day' : row.candle_min,
    cooldown: row.cooldown_s,
    ends: 'keep',
    channels: row.channels,
    note: row.note,
  }
}

export function paramsOf(form: Form): Params {
  if (form.kind === 'price') return { op: form.op, level: form.level.trim(), source: form.source }
  if (form.kind === 'move') {
    return { base: form.base, direction: form.move, percent: form.percent.trim() }
  }
  if (form.kind === 'day_break') return { side: form.side, after: form.after }
  if (form.kind === 'time') return { at: form.at, days: form.days }
  // A typed figure goes as the service stores it ("18.55" is "18.6"), so a save whose answer was
  // lost is found again by the same params.
  if (form.kind === 'oi') {
    const percent = snap('percent', form.oiPercent) ?? form.oiPercent.trim()
    return form.oiWhat === 'change'
      ? { what: 'change', direction: form.oiWay, percent }
      : { what: form.oiWhat, percent }
  }
  if (form.kind === 'iv') {
    return { op: form.op, level: snap('iv', form.ivLevel) ?? form.ivLevel.trim() }
  }
  if (form.kind === 'greek') {
    const level = snap('delta', form.deltaLevel) ?? form.deltaLevel.trim()
    return { greek: 'delta', op: form.op, level }
  }
  if (form.kind === 'volume') return volumeParams(form)
  return { direction: form.vwap }
}

/** The whole draft, every field sent: an edit keeps what it does not change only by sending it. */
function draftOf(form: Form, instrument: Picked, price: number | null): AlertDraft {
  const draft: AlertDraft = {
    symbol: instrument.symbol,
    exchange: instrument.exchange,
    kind: form.kind,
    params: paramsOf(form),
    frequency: form.frequency,
    cooldown_s: form.cooldown,
    note: form.note.trim(),
    channels: form.channels,
  }
  if (form.frequency === 'per_candle' || form.frequency === 'at_close') {
    draft.candle = onceADay(form) ? 'day' : form.candle
  }
  if (form.ends === 'date') draft.ends = form.endDate
  if (form.ends === 'none') draft.ends = null
  if (price !== null) draft.price = price
  return draft
}

const KINDS: Array<{ value: AlertKind; label: string }> = [
  { value: 'price', label: 'Price' },
  { value: 'move', label: '% move' },
  { value: 'day_break', label: 'Day high/low' },
  { value: 'vwap', label: 'VWAP' },
  { value: 'time', label: 'Time' },
  { value: 'oi', label: 'Open interest' },
  { value: 'iv', label: 'IV' },
  { value: 'greek', label: 'Delta' },
  { value: 'volume', label: 'Volume' },
]

/** A time alert and the day's volume against its average: once on a day, or once. */
function onceADay(form: Form): boolean {
  return form.kind === 'time' || (form.kind === 'volume' && form.volWay === 'day')
}
/** A time alert is sent once on each day it is due, or once (spec.py). */
const TIME_FREQUENCIES: Array<{ value: Frequency; label: string }> = [
  { value: 'per_candle', label: 'Once a day' },
  { value: 'once', label: 'Once' },
]
const OPS = Object.entries(OP_WORDS).map(([value, label]) => ({ value: value as PriceOp, label }))
export const FREQUENCIES: Array<{ value: Frequency; label: string }> = [
  { value: 'once', label: 'Once' },
  { value: 'per_candle', label: 'Once per candle' },
  { value: 'at_close', label: 'At candle close' },
  { value: 'every_time', label: 'Every time' },
]
export const CANDLES: Array<{ value: Candle; label: string }> = [
  { value: 1, label: '1 min' },
  { value: 5, label: '5 min' },
  { value: 15, label: '15 min' },
  { value: 30, label: '30 min' },
  { value: 60, label: '60 min' },
  { value: 'day', label: 'Day' },
]
export const WAITS = [0, 60, 300, 900, 1800, 3600]

export function waitWords(seconds: number): string {
  if (seconds === 0) return 'No wait'
  if (seconds % 3600 === 0) return seconds === 3600 ? '1 hour' : `${seconds / 3600} hours`
  if (seconds % 60 === 0) return `${seconds / 60} min`
  return `${seconds} s`
}

/** The day today in India, YYYY-MM-DD, the earliest end date. */
export function istToday(): string {
  return new Date(Date.now() + 5.5 * 3_600_000).toISOString().slice(0, 10)
}

const DAY_MONTH = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  day: 'numeric',
  month: 'short',
})

/** An edit's end as it is now: the last day it works, or none of its own. */
export function endWords(endsAt: number | null): string {
  // The end is the moment it stops, the midnight after its last day.
  return endsAt === null ? 'No end date' : `Works through ${DAY_MONTH.format(endsAt - 1)}`
}

/** "21 Dec": a date picked as YYYY-MM-DD, as the end line says it. */
function pickedDay(day: string): string {
  const at = Date.parse(`${day}T12:00:00+05:30`)
  return Number.isNaN(at) ? day : DAY_MONTH.format(at)
}

/**
 * N16.3 (decision O12): the less-used choices in one line, as the row that folds them shows it:
 * "Once · ends in 60 days · Telegram and app". Each part says what is set, and where the alert
 * follows the alert settings and they are not read yet, it says that instead of guessing.
 */
export function moreWords({
  form,
  row,
  derivative,
  channels,
}: {
  form: Form
  row: AlertRow | null
  /** The instrument is a dated contract: its default end is its expiry. */
  derivative: boolean
  /** Where it will go: its own channels, else the alert settings once read; null while not known. */
  channels: Prefs | null
}): string {
  const timed = onceADay(form)
  const often =
    (timed ? TIME_FREQUENCIES : FREQUENCIES).find((each) => each.value === form.frequency)?.label ??
    'Once'
  const candle =
    form.candle === 'day' ? 'day' : CANDLES.find((each) => each.value === form.candle)?.label
  const parts = [
    !timed && form.frequency === 'per_candle' && candle
      ? `Once per ${candle} candle`
      : !timed && form.frequency === 'at_close' && candle
        ? `At ${candle} candle close`
        : often,
  ]
  if (!timed && form.cooldown > 0) parts.push(`${waitWords(form.cooldown)} between`)
  if (form.ends === 'default') parts.push(derivative ? 'ends at expiry' : 'ends in 60 days')
  else if (form.ends === 'keep' && row) {
    const now = endWords(row.ends_at)
    parts.push(`${now.charAt(0).toLowerCase()}${now.slice(1)}`)
  } else if (form.ends === 'date')
    parts.push(form.endDate ? `works through ${pickedDay(form.endDate)}` : 'ends on a date')
  else if (form.ends === 'none') parts.push('no end')
  if (channels === null) parts.push('sent as your alert settings say')
  else if (channels.telegram && channels.app) parts.push('Telegram and app')
  else if (channels.telegram) parts.push('Telegram only')
  else if (channels.app) parts.push('app only')
  else parts.push('sent nowhere')
  if (form.note.trim() !== '') parts.push('with a note')
  return parts.join(' · ')
}

/** N16.3: the choices folded under "More choices", which a refusal of one opens. */
const MORE_FIELDS: ReadonlySet<string> = new Set([
  'frequency',
  'candle',
  'cooldown_s',
  'ends',
  'channels',
  'note',
])

export const FIELD = 'flex flex-col gap-1.5'
export const LEGEND = 'pb-1 text-xs font-semibold text-[color:var(--text-secondary)]'
export const BOX = 'h-12 text-base'
export const SELECT =
  'h-12 w-full rounded-md border border-input bg-card px-3 text-base outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50'

/**
 * A narrow form (under 20rem: 320 px, or Larger text) puts a long set of choices in one row that
 * scrolls sideways, as a broker app's chips do, so the fields under it are on the screen as the
 * form opens (v0.24.0 phone review L4: the nine kinds took three or four rows there).
 */
const ONE_ROW = cn(
  '@max-[20rem]:flex-nowrap @max-[20rem]:overflow-x-auto',
  // Its right edge fades, so the choices past it read as there to scroll to.
  '@max-[20rem]:[mask-image:linear-gradient(to_left,transparent,black_1.5rem)]'
)
const ONE_ROW_CHOICE = '@max-[20rem]:shrink-0 @max-[20rem]:grow-0'

/** A row of choices: one pressed; one that cannot be had is off, and says why under the row. */
export function Choices<T extends string | number>({
  legend,
  value,
  options,
  onPick,
  error,
  oneRow = false,
}: {
  legend: string
  value: T
  options: Array<{ value: T; label: string; off?: string }>
  onPick: (value: T) => void
  error?: ReactNode
  /** In one row that scrolls sideways on a narrow form (`ONE_ROW`). */
  oneRow?: boolean
}) {
  const reasons = [...new Set(options.map((option) => option.off).filter(Boolean))]
  return (
    // A fieldset is as wide as its content unless told otherwise: one row would widen the form.
    <fieldset className={cn(FIELD, oneRow && 'min-w-0')}>
      <legend className={LEGEND}>{legend}</legend>
      <div
        className={cn(
          'flex flex-wrap gap-1 rounded-[0.875rem] bg-[color:var(--surface-2)] p-1',
          oneRow && ONE_ROW
        )}
      >
        {options.map((option) => {
          const on = option.value === value
          return (
            <button
              key={String(option.value)}
              type="button"
              aria-pressed={on}
              disabled={option.off !== undefined}
              onClick={() => onPick(option.value)}
              className={cn(
                // At least 48 dp wide too: "IV" alone was 38 px at 320 (v0.22.0 phone review M3).
                'flex min-h-12 min-w-12 grow items-center justify-center rounded-[0.6875rem] px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50',
                oneRow && cn(ONE_ROW_CHOICE, 'whitespace-nowrap'),
                on
                  ? 'border border-primary bg-card font-bold text-primary shadow-[var(--shadow-card)]'
                  : 'font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {option.label}
            </button>
          )
        })}
      </div>
      {reasons.map((reason) => (
        <p
          key={reason}
          className="flex items-start gap-1.5 text-xs font-medium text-muted-foreground"
        >
          <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
          {reason}
        </p>
      ))}
      {error}
    </fieldset>
  )
}

/** A field: its label, for its control alone, then what is said under it. */
export function Field({
  id,
  label,
  children,
  after,
  beside = false,
}: {
  id: string
  label: string
  children: ReactNode
  after?: ReactNode
  /**
   * On a narrow form (under 20rem) the label stands beside its control, not above it, so the
   * price alert's fields are all on the screen as the form opens (v0.24.0 phone review L4).
   */
  beside?: boolean
}) {
  if (!beside) {
    return (
      <div className={FIELD}>
        <label htmlFor={id} className={LEGEND}>
          {label}
        </label>
        {children}
        {after}
      </div>
    )
  }
  return (
    <div className={FIELD}>
      <div className="flex flex-col gap-1.5 @max-[20rem]:flex-row @max-[20rem]:items-center @max-[20rem]:gap-3">
        <label
          htmlFor={id}
          className={cn(LEGEND, '@max-[20rem]:w-20 @max-[20rem]:shrink-0 @max-[20rem]:pb-0')}
        >
          {label}
        </label>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
      {after}
    </div>
  )
}

/** A field's own error from the answer: the server's sentence, with a mark beside it. */
export function FieldError({ id, text }: { id: string; text: string | null }) {
  if (!text) return null
  return (
    <p
      id={id}
      role="alert"
      className="flex items-start gap-1.5 text-sm font-semibold text-[color:var(--down)]"
    >
      <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      {text}
    </p>
  )
}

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
  const state = client.getQueryData<MarketAlertsState>(STATE_KEY)
  const [form, setForm] = useState(() => initialForm(row, prefill))
  // The version the form opened on: an edit made elsewhere meanwhile meets the server's conflict.
  const [version] = useState(() => row?.version ?? 0)
  const [problem, setProblem] = useState<{ field: string | null; text: string } | null>(() =>
    prefill && !isCovered(prefill.exchange) ? { field: 'instrument', text: NOT_FOR.exchange } : null
  )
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
  const levelHint = ltp !== null ? levelFrom(ltp) : undefined

  const set = (patch: Partial<Form>, field?: string) => {
    setForm((now) => ({ ...now, ...patch }))
    if (!field || problem?.field === field || problem?.field === null) setProblem(null)
  }
  // A number typed as anything but plain digits is refused at once, in the form's own words.
  const setText = (field: 'level' | 'percent', text: string) => {
    set(field === 'level' ? { level: text } : { percent: text }, field)
    if (!plainNumber(text)) setProblem({ field, text: NOT_PLAIN[field] })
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
    if (!FIGURE_KINDS.has(kind)) return undefined
    const unit = kind === 'iv' && state?.iv && !state.iv.ready ? state.iv.reason : undefined
    if (!instrument) return unit
    if (kind === 'oi') return contract ? undefined : FIGURE_NOT_FOR.contract
    return contract === 'option' ? unit : FIGURE_NOT_FOR.option
  }
  // A refusal marks its field where the field is on screen, and shows above Save otherwise.
  const shown = shownFields(form)
  const marked = problem?.field && shown.has(problem.field) ? problem.field : null
  // N16.3: How often, Wait, Ends, Send to and Note fold under one row for a new alert (an edit
  // opens with them shown). A refusal of one of them opens the fold, and it stays open.
  const [more, setMore] = useState(row !== null)
  const folded = marked !== null && MORE_FIELDS.has(marked)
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
      ? checksAtWords(instrument.exchange, form.op, form.level, instrument.tick)
      : null
  const hint =
    instrument && form.kind === 'price'
      ? priceNote(name, instrument.exchange, form.op, form.level, watched)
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
  const atClose =
    form.kind === 'day_break'
      ? NOT_FOR.breakAtClose
      : FIGURE_KINDS.has(form.kind) || form.kind === 'volume'
        ? FIGURE_NOT_FOR.close
        : form.kind === 'price' && form.source !== 'ltp'
          ? NOT_FOR.quoteAtClose
          : undefined
  const waits = WAITS.includes(form.cooldown)
    ? WAITS
    : [...WAITS, form.cooldown].sort((a, b) => a - b)

  const pick = (found: SearchRow) => {
    closeSearch()
    const exchange = String(found.exchange ?? '').toUpperCase()
    if (!isCovered(exchange)) {
      setProblem({ field: 'instrument', text: NOT_FOR.exchange })
      return
    }
    const quoted = isIndex(exchange) // no VWAP, no bid or ask
    // A kind the new instrument has no figure for gives way to Price, as VWAP does on an index.
    const now = contractOf(String(found.symbol), exchange)
    const lost =
      (quoted && (form.kind === 'vwap' || form.kind === 'volume')) ||
      (form.kind === 'oi' && now === null) ||
      ((form.kind === 'iv' || form.kind === 'greek') && now !== 'option')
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
    const typed = form.kind === 'price' ? 'level' : form.kind === 'move' ? 'percent' : null
    if (typed && !plainNumber(form[typed])) {
      setProblem({ field: typed, text: NOT_PLAIN[typed] })
      return
    }
    const figure = figureProblem(form)
    if (figure) {
      setProblem(figure)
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
          <AccessNotice access={access} />
          {instrument && ready && (
            <FormPrice
              row={draftRow}
              line={line}
              feed={feed}
              marketOpen={segmentOpen(state?.segments, {
                instrument_key: `${SEGMENT[instrument.exchange]}|`,
              })}
              ivUnit={state?.iv?.unit ?? null}
            />
          )}
          {errorOf('instrument')}
        </section>

        <Choices
          legend="Alert when"
          value={form.kind}
          options={KINDS.map((kind) => ({ ...kind, off: kindOff(kind.value) }))}
          onPick={pickKind}
          error={errorOf('kind')}
          oneRow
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
                onChange={(event) => setText('level', event.target.value)}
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

        {form.kind === 'move' && (
          <>
            <Choices
              legend="Way"
              value={form.move}
              options={[
                { value: 'up' as const, label: 'Up' },
                { value: 'down' as const, label: 'Down' },
                { value: 'either' as const, label: 'Either way' },
              ]}
              onPick={(move) => set({ move }, 'direction')}
              error={errorOf('direction')}
            />
            <Field id={inputId('percent')} label="Move, in %" after={errorOf('percent')}>
              <Input
                id={inputId('percent')}
                inputMode="decimal"
                autoComplete="off"
                value={form.percent}
                onChange={(event) => setText('percent', event.target.value)}
                className={BOX}
                {...invalid('percent')}
              />
            </Field>
            <Choices
              legend="From"
              value={form.base}
              options={[
                { value: 'close' as const, label: 'Previous close' },
                { value: 'open' as const, label: 'Today’s open' },
              ]}
              onPick={(base) => set({ base }, 'base')}
              error={errorOf('base')}
            />
          </>
        )}

        {form.kind === 'day_break' && (
          <>
            <Choices
              legend="Breaks"
              value={form.side}
              options={[
                { value: 'high' as const, label: 'Day high' },
                { value: 'low' as const, label: 'Day low' },
              ]}
              onPick={(side) => set({ side }, 'side')}
              error={errorOf('side')}
            />
            <Field id={inputId('after')} label="From" after={errorOf('after')}>
              <Input
                id={inputId('after')}
                type="time"
                value={form.after}
                onChange={(event) => set({ after: event.target.value }, 'after')}
                className={BOX}
                {...invalid('after')}
              />
            </Field>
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

        {FIGURE_KINDS.has(form.kind) && (
          <OptionKinds
            form={form}
            set={set}
            refuse={(field, text) => setProblem({ field, text })}
            errorOf={errorOf}
            invalid={invalid}
            inputId={inputId}
          />
        )}

        {form.kind === 'volume' && (
          <VolumeKind
            form={form}
            set={set}
            refuse={(field, text) => setProblem({ field, text })}
            errorOf={errorOf}
            invalid={invalid}
            inputId={inputId}
          />
        )}

        {form.kind === 'vwap' && (
          <Choices
            legend="Crosses VWAP"
            value={form.vwap}
            options={[
              { value: 'above' as const, label: 'Above' },
              { value: 'below' as const, label: 'Below' },
              { value: 'either' as const, label: 'Either way' },
            ]}
            onPick={(vwap) => set({ vwap }, 'direction')}
            error={errorOf('direction')}
          />
        )}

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
            <Choices
              legend="How often"
              value={form.frequency}
              options={
                onceADay(form)
                  ? TIME_FREQUENCIES
                  : FREQUENCIES.map((each) => ({
                      ...each,
                      off: each.value === 'at_close' ? atClose : undefined,
                    }))
              }
              onPick={(frequency) => set({ frequency }, 'frequency')}
              error={errorOf('frequency')}
            />
            {!onceADay(form) &&
              (form.frequency === 'per_candle' || form.frequency === 'at_close') && (
                <Choices
                  legend="Candle"
                  value={form.candle}
                  options={CANDLES}
                  onPick={(candle) => set({ candle }, 'candle')}
                  error={errorOf('candle')}
                />
              )}

            {!onceADay(form) && (
              <Field
                id={inputId('cooldown_s')}
                label="Wait between alerts"
                after={errorOf('cooldown_s')}
              >
                <select
                  id={inputId('cooldown_s')}
                  value={form.cooldown}
                  onChange={(event) => set({ cooldown: Number(event.target.value) }, 'cooldown_s')}
                  className={SELECT}
                  {...invalid('cooldown_s')}
                >
                  {waits.map((seconds) => (
                    <option key={seconds} value={seconds}>
                      {waitWords(seconds)}
                    </option>
                  ))}
                </select>
              </Field>
            )}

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

/** A kind as it starts: its own frequency, candle and wait (contract 1.3). */
export function kindDefaults(kind: AlertKind): Partial<Form> {
  const start = KIND_DEFAULTS[kind]
  return { kind, frequency: start.frequency, candle: start.candle, cooldown: start.cooldown }
}

/** A figure kind's typed text that is not a plain number: the field and the form's sentence. */
function figureProblem(form: Form): { field: string; text: string } | null {
  if (form.kind === 'oi' && snap('percent', form.oiPercent) === null) {
    return { field: 'percent', text: FIGURE_NOT_PLAIN.oi_percent }
  }
  if (form.kind === 'iv' && snap('iv', form.ivLevel) === null) {
    return { field: 'level', text: FIGURE_NOT_PLAIN.iv_level }
  }
  if (form.kind === 'greek' && !deltaInRange(form.deltaLevel)) {
    return { field: 'level', text: FIGURE_NOT_PLAIN.delta_level }
  }
  if (form.kind === 'volume') {
    if (!timesInRange(form.volWay === 'day' ? form.volDayTimes : form.volTimes)) {
      return { field: 'times', text: VOLUME_NOT_PLAIN.times }
    }
    if (form.volWay === 'window' && floorOf(form.volFloor) === null) {
      return { field: 'floor', text: VOLUME_NOT_PLAIN.floor }
    }
  }
  return null
}

/** The fields on screen for the form as it stands, which a refusal can mark. */
function shownFields(form: Form): Set<string> {
  const kind = {
    price: ['op', 'level', 'source'],
    move: ['direction', 'percent', 'base'],
    day_break: ['side', 'after'],
    vwap: ['direction'],
    time: ['at', 'days'],
    oi: ['what', 'direction', 'percent'],
    iv: ['op', 'level'],
    greek: ['op', 'level'],
    volume: ['way', 'window', 'times', 'floor'],
  }[form.kind]
  const timed = onceADay(form)
  const candle =
    !timed && (form.frequency === 'per_candle' || form.frequency === 'at_close') ? ['candle'] : []
  const common = ['instrument', 'kind', 'frequency', 'ends', 'channels', 'note']
  if (!timed) common.push('cooldown_s')
  return new Set([...common, ...kind, ...candle])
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
}
