/**
 * What an alert form holds and how it becomes a draft (M10.3), free of React: the fields of every
 * kind, a new alert's defaults, an edit's own settings, the params and the draft that are sent, what
 * is refused before anything is sent, and the form's settings in one line. Both forms use it: one
 * symbol's (AlertForm.tsx) and a list's (ListAlertForm.tsx).
 */
import type {
  AlertDraft,
  AlertExchange,
  AlertKind,
  AlertRow,
  BreakParams,
  Candle,
  FigureParams,
  Frequency,
  MoveParams,
  OiParams,
  Params,
  Prefs,
  PriceOp,
  PriceParams,
  PriceSource,
  TimeParams,
  VolumeParams,
  VolumeWindow,
  VwapParams,
} from '@/api/marketAlerts'
import { CANDLES, FREQUENCIES, waitWords } from './fields'
import { deltaInRange, FIGURE_NOT_PLAIN, snap, startPercent } from './figures'
import { blankOwn, isOwnKind, OWN_KINDS, type OwnFields, type OwnKind, partOf } from './kinds'
import { POSITION } from './position'
import { floorOf, timesInRange, VOLUME_NOT_PLAIN, type VolumeWay, volumeParams } from './volume'
import { isCovered, KIND_DEFAULTS, NOT_PLAIN, plainNumber, tickOf } from './words'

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
  /** The position the alert is on, for the kind `position`: its product (its contract is above). */
  product?: string
}

export interface Picked {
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
  /** What the kinds with a module of their own hold (kinds.ts). */
  own: OwnFields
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
    own: blankOwn(),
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
      own: prefill.product
        ? { ...blank.own, position: { ...POSITION.blank, product: prefill.product } }
        : blank.own,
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
  const part = partOf(row.kind)
  return {
    ...blank,
    own: part ? { ...blank.own, [row.kind]: part.from(params) } : blank.own,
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
  const part = partOf(form.kind)
  if (part) return part.params(form.own[form.kind])
  return { direction: form.vwap }
}

/** The whole draft, every field sent: an edit keeps what it does not change only by sending it. */
export function draftOf(form: Form, instrument: Picked, price: number | null): AlertDraft {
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
  if (hasCandle(form)) draft.candle = onceADay(form) ? 'day' : form.candle
  if (form.ends === 'date') draft.ends = form.endDate
  if (form.ends === 'none') draft.ends = null
  if (price !== null) draft.price = price
  return draft
}

export const KINDS: Array<{ value: AlertKind; label: string }> = [
  { value: 'price', label: 'Price' },
  { value: 'move', label: '% move' },
  { value: 'day_break', label: 'Day high/low' },
  { value: 'vwap', label: 'VWAP' },
  { value: 'time', label: 'Time' },
  { value: 'oi', label: 'Open interest' },
  { value: 'iv', label: 'IV' },
  { value: 'greek', label: 'Delta' },
  { value: 'volume', label: 'Volume' },
  ...OWN_KINDS.map((kind) => ({ value: kind, label: partOf(kind).label })),
]

/** Whether the alert has a candle: by how often it fires, or because its kind is judged on one. */
export function hasCandle(form: Pick<Form, 'kind' | 'frequency'>): boolean {
  return (
    form.frequency === 'per_candle' ||
    form.frequency === 'at_close' ||
    partOf(form.kind)?.candles !== undefined
  )
}

/** A time alert, the day's volume against its average, a position: once on a day, or once. */
export function onceADay(form: Form): boolean {
  return (
    form.kind === 'time' ||
    (form.kind === 'volume' && form.volWay === 'day') ||
    partOf(form.kind)?.onceADay === true
  )
}
/** A time alert is sent once on each day it is due, or once (spec.py). */
export const TIME_FREQUENCIES: Array<{ value: Frequency; label: string }> = [
  { value: 'per_candle', label: 'Once a day' },
  { value: 'once', label: 'Once' },
]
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
        : hasCandle(form) && !timed && candle
          ? `Once, at a ${candle} candle’s close`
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

/** A kind as it starts: its own frequency, candle and wait (contract 1.3). */
export function kindDefaults(kind: AlertKind): Partial<Form> {
  const start = isOwnKind(kind) ? partOf(kind).start : KIND_DEFAULTS[kind]
  return { kind, frequency: start.frequency, candle: start.candle, cooldown: start.cooldown }
}

/** Typed text the service would refuse, before anything is sent: the field and the sentence. */
export function formProblem(form: Form): { field: string; text: string } | null {
  const typed = form.kind === 'price' ? 'level' : form.kind === 'move' ? 'percent' : null
  if (typed && !plainNumber(form[typed])) return { field: typed, text: NOT_PLAIN[typed] }
  const part = partOf(form.kind)
  if (part) return part.problem(form.own[form.kind])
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
export function shownFields(form: Form): Set<string> {
  const builtIn: Record<Exclude<AlertKind, OwnKind>, string[]> = {
    price: ['op', 'level', 'source'],
    move: ['direction', 'percent', 'base'],
    day_break: ['side', 'after'],
    vwap: ['direction'],
    time: ['at', 'days'],
    oi: ['what', 'direction', 'percent'],
    iv: ['op', 'level'],
    greek: ['op', 'level'],
    volume: ['way', 'window', 'times', 'floor'],
  }
  const kind = isOwnKind(form.kind)
    ? partOf(form.kind).shown(form.own[form.kind])
    : builtIn[form.kind]
  const timed = onceADay(form)
  const candle = !timed && hasCandle(form) ? ['candle'] : []
  const common = ['kind', 'frequency', 'ends', 'note']
  if (!timed) common.push('cooldown_s')
  return new Set([...common, ...kind, ...candle])
}

/** The form with the current kind's own fields changed (kinds.ts). */
export function withOwn(form: Form, patch: object): Form {
  const own = { ...(form.own[form.kind] as object), ...patch }
  return { ...form, own: { ...form.own, [form.kind]: own } }
}
