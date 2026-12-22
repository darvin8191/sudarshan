import { useQueryClient } from '@tanstack/react-query'
import { CircleCheck, Loader2, TriangleAlert } from 'lucide-react'
import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
import {
  type RiskPipe,
  type RiskSettings,
  type RiskStage,
  type RiskStatus,
  riskApi,
  type SettingsChange,
} from '@/api/risk'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { groupedNumber } from '@/sudarshan/dashboard/format'
import { PhraseInput } from './PhraseInput'
import { RISK_AUDIT_KEY, RISK_STATUS_KEY } from './parts'
import { PHRASE_FORGOTTEN, PHRASE_HINT } from './phrase'

/**
 * The owner's own limits on Settings > Risk (M20.7, M5.14): the daily loss limit, the price
 * band, the order size limit, the burst brake and the confirm phrase. Every guard ships off
 * (R4); the fields hold what turning one on would start from.
 *
 * The first three have a second set for Live orders (v0.26.0, `live_...`), since the money is
 * another: empty until the owner fills it in, so each card says "Live: not set yet" under the
 * sandbox's own (`LiveLimit`) and opens the same form for it. The rest is one for both.
 *
 * The page decides nothing: it sends what changed, and the server says whether it loosens a
 * limit. When it does, the server asks for the confirm phrase and the page shows the field
 * (settings_rules.py); the phrase is never read back.
 */

const NOT_SAVED = 'The risk settings could not be saved. Try again in a few seconds.'
/** Limits review L5: what the phrase is asked for, never the phrase itself. */
export const PHRASE_FOR_LOOSENING = 'This lets more risk through, so it needs your confirm phrase.'
export const PHRASE_FOR_CHANGE = 'Changing the phrase needs the one it replaces.'
/** What the price band and the order size do, above the sandbox's numbers and Live's. */
export const BAND_NOTE =
  'A new order priced too far from the market is refused before it is sent. Exits and market orders are never held to it.'
export const SIZE_NOTE =
  'A new order bigger than this is refused before it is sent; a basket or a split is held to it whole. Exits are never limited.'
/** What the burst brake counts (M5.14), as the gate counts it. */
export const BRAKE_COUNTS =
  'It counts new orders that add risk; a basket, a split or a multi-leg order counts as one. Changes to an order and exits are never counted or paused.'
/** Upstox's own limit on orders a second: a pace above 9 is warned about. */
const UPSTOX_PER_SECOND = 10

/** The pace this server sends orders to Upstox at, in words (a warning at 10 or more). */
export function paceWords(perSecond: number | null): { said: string; warn: boolean } {
  if (perSecond === null) {
    return { said: 'Orders go to Upstox at the pace this server sets.', warn: false }
  }
  if (perSecond < UPSTOX_PER_SECOND) {
    return {
      said: `Orders go to Upstox at most ${perSecond} a second, below the ${UPSTOX_PER_SECOND} Upstox allows. This is set on the server.`,
      warn: false,
    }
  }
  return {
    said: `Orders go to Upstox at up to ${perSecond} a second, and Upstox allows ${UPSTOX_PER_SECOND}: in a burst Upstox refuses the orders past its limit. Set the pace to 9 or less on the server.`,
    warn: true,
  }
}

const wholeRupees = groupedNumber({
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
})

interface Said {
  ok: boolean
  message: string
}

/**
 * Saving one card's changes. A change the server says loosens a limit is kept as it was asked,
 * and confirmed with the phrase as that same change: never the card's fields as they are by
 * then, so a "turn off" confirmed is a turn off. One save at a time, however it is tapped.
 * `onSettled` hears each change once its save has its last answer: saved, refused or not
 * answered, never the server asking for the phrase (the change still waits then).
 */
export function useSaveSettings(onSettled?: (changes: SettingsChange) => void) {
  const queryClient = useQueryClient()
  const sending = useRef(false)
  const [busy, setBusy] = useState(false)
  const [said, setSaid] = useState<Said | null>(null)
  const [pending, setPending] = useState<SettingsChange | null>(null)
  const [phrase, setPhrase] = useState('')

  const send = async (changes: SettingsChange, withPhrase?: string): Promise<boolean> => {
    if (sending.current) return false
    sending.current = true
    setBusy(true)
    try {
      const answer = await riskApi.saveSettings(changes, withPhrase)
      setSaid({ ok: answer.ok, message: answer.message })
      // History is read again after every answer, as the kill switch's sheets read it: a wrong
      // phrase is a line there (what was asked, never what was typed), and so is a saved change.
      void queryClient.invalidateQueries({ queryKey: RISK_AUDIT_KEY })
      if (answer.needsPhrase) {
        if (withPhrase !== undefined) setPhrase('') // a wrong phrase is typed again, not kept
        setPending(changes)
        return false
      }
      setPending(null)
      setPhrase('')
      if (answer.ok || answer.code === 409) {
        void queryClient.invalidateQueries({ queryKey: RISK_STATUS_KEY })
      }
      onSettled?.(changes)
      return answer.ok
    } catch {
      setSaid({ ok: false, message: NOT_SAVED })
      onSettled?.(changes)
      return false
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  return {
    save: (changes: SettingsChange) => send(changes),
    /** The change the server asked the phrase for, sent again with it. */
    confirm: () => (pending ? send(pending, phrase) : Promise.resolve(false)),
    busy,
    said,
    phraseNeeded: pending !== null,
    phrase,
    setPhrase,
  }
}

type Saver = ReturnType<typeof useSaveSettings>

/** The save button, the phrase when the server asked for it, and the server's sentence. */
function SaveRow({
  saver,
  label,
  onSave,
  disabled,
  phraseHint = PHRASE_FOR_LOOSENING,
}: {
  saver: Saver
  label: string
  onSave: () => void
  disabled?: boolean
  phraseHint?: string
}) {
  const id = useId()
  return (
    <div className="flex flex-col gap-2.5">
      <Button className="h-12 text-base" onClick={onSave} disabled={disabled || saver.busy}>
        {saver.busy && <Loader2 aria-hidden="true" className="size-5 animate-spin" />}
        {label}
      </Button>
      {saver.phraseNeeded && (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-phrase`} className="text-[0.875rem] font-semibold">
            Confirm phrase
          </Label>
          <p
            id={`${id}-hint`}
            className="text-[0.8125rem] text-[color:var(--text-secondary)]"
            data-testid="phrase-hint"
          >
            <span>{phraseHint}</span> <span>{PHRASE_HINT}</span>
          </p>
          <PhraseInput
            id={`${id}-phrase`}
            describedBy={`${id}-hint`}
            value={saver.phrase}
            onChange={saver.setPhrase}
          />
          <Button
            variant="outline"
            className="h-12 text-base"
            onClick={() => void saver.confirm()}
            disabled={saver.busy || !saver.phrase.trim()}
          >
            Confirm with your phrase
          </Button>
        </div>
      )}
      {saver.said && (
        <output className="flex items-start gap-2 text-[0.875rem] leading-snug">
          {saver.said.ok ? (
            <CircleCheck
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0 text-[color:var(--live-ink)]"
            />
          ) : (
            <TriangleAlert
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0 text-[color:var(--warning-text)]"
            />
          )}
          <span>{saver.said.message}</span>
        </output>
      )}
    </div>
  )
}

/** An on or off row: the whole row is the touch target, and the state is said in a word. */
function OnOff({
  label,
  checked,
  onChange,
}: {
  label: string
  checked: boolean
  onChange: (next: boolean) => void
}) {
  const id = useId()
  return (
    <div className="flex min-h-12 items-center justify-between gap-3">
      <Label htmlFor={id} className="flex-1 cursor-pointer text-[0.9375rem] font-semibold">
        {label}
      </Label>
      <span className="text-[0.8125rem] font-bold uppercase tracking-[0.06em] text-[color:var(--text-secondary)]">
        {checked ? 'On' : 'Off'}
      </span>
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
    </div>
  )
}

/** A number field: typed as text so a phone shows its number pad, sent as a number. */
function NumberField({
  label,
  unit,
  value,
  onChange,
  whole,
}: {
  label: string
  unit: ReactNode
  value: string
  onChange: (next: string) => void
  whole?: boolean
}) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1">
      <Label
        htmlFor={id}
        className="text-[0.875rem] font-semibold text-[color:var(--text-secondary)]"
      >
        {label}
      </Label>
      <div className="flex items-center gap-2">
        <Input
          id={id}
          className="h-12 text-base"
          inputMode={whole ? 'numeric' : 'decimal'}
          autoComplete="off"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <span className="shrink-0 text-[0.875rem] text-[color:var(--text-secondary)]">{unit}</span>
      </div>
    </div>
  )
}

/** A field's text as the number the server takes; NaN when it is not one (the server says so). */
function numberOf(text: string): number {
  const cleaned = text.replace(/[,\s₹%]/g, '')
  return cleaned === '' ? Number.NaN : Number(cleaned)
}

/**
 * The fields as the settings were saved, again whenever they are saved anew, except while a
 * change waits for the confirm phrase (``holding``): the card then keeps showing the change
 * the phrase will confirm, never a version saved meanwhile from another card or screen, and
 * is refilled once that change is answered (limits review L5).
 */
function useFields<T extends Record<string, string | boolean>>(
  settings: RiskSettings,
  from: (settings: RiskSettings) => T,
  holding: boolean
): [T, (patch: Partial<T>) => void] {
  const [fields, setFields] = useState<T>(() => from(settings))
  // biome-ignore lint/correctness/useExhaustiveDependencies: refilled per saved version only
  useEffect(() => {
    if (!holding) setFields(from(settings))
  }, [settings.updated_at, holding])
  return [fields, (patch) => setFields((current) => ({ ...current, ...patch }))]
}

/** A limit's value in the set it belongs to: the sandbox's own, or Live's (null: not set). */
function valueIn(settings: RiskSettings, name: string, live: boolean) {
  return settings[(live ? `live_${name}` : name) as keyof RiskSettings] ?? null
}

/** A number as its field shows it: empty while it is not set. */
function textIn(settings: RiskSettings, name: string, live: boolean): string {
  const value = valueIn(settings, name, live)
  return value === null ? '' : String(value)
}

/**
 * A switch as its form opens with it. Live's opens on while it was never set: the owner opened
 * it to set the limit, and the server asks for the numbers it needs.
 */
function flagIn(settings: RiskSettings, name: string, live: boolean, unset = false): boolean {
  const value = valueIn(settings, name, live)
  return value === null ? unset : value === true
}

/** What changed, as the server takes it: numbers as numbers, switches as true or false. */
function changed<T extends Record<string, string | boolean>>(
  settings: RiskSettings,
  fields: T,
  live = false
): SettingsChange {
  const out: Record<string, unknown> = {}
  for (const [name, value] of Object.entries(fields)) {
    const before = valueIn(settings, name, live)
    if (value === '' && before === null) continue // still not filled in
    const typed = typeof value === 'boolean' ? value : numberOf(value)
    // Not a number: sent as typed, so the server's sentence says what the field takes.
    const next = typeof typed === 'number' && Number.isNaN(typed) ? value : typed
    if (next !== before) out[live ? `live_${name}` : name] = next
  }
  return out as SettingsChange
}

// -- the cards' bodies ---------------------------------------------------------------------------

/**
 * Today's loss in the pipe's book, which its limit would lock at the next new order: in session,
 * not locked yet (outside the session no order looks at the figure). Null when there is none.
 */
export function lossToday(days: RiskStatus['daily'], pipe: RiskPipe): number | null {
  const day = days?.[pipe]
  if (!day || day.lock || !day.in_session || day.figure === null || day.figure >= 0) return null
  return -day.figure
}

/** Limits review M4: a limit at or below today's loss locks the day at the next new order. */
export function locksTodayWords(loss: number): string {
  return `Today's loss is already ${wholeRupees.format(loss)}: saving locks new orders until tomorrow.`
}

/** A daily loss limit: set, change or turn off (the card above shows today's figure). */
export function DailyLimitEditor({
  settings,
  days,
  live = false,
}: {
  settings: RiskSettings
  days?: RiskStatus['daily']
  live?: boolean
}) {
  const name = live ? 'live_daily_loss_limit' : 'daily_loss_limit'
  const the = live ? 'the Live' : 'the'
  const current = settings[name] ?? null
  const [text, setText] = useState(current === null ? '' : String(current))
  // The limit the lock warning was confirmed for: a second tap on the same figure saves it.
  const [confirmed, setConfirmed] = useState<number | null>(null)
  // The limit whose save has its answer, saved or refused: the warning is about a save still to
  // make, so it goes with that answer, not when the status is next read (which can take a while,
  // or fail), and an edit or the first tap of a new try brings it back.
  const [answered, setAnswered] = useState<unknown>(undefined)
  const saver = useSaveSettings((changes) => {
    setAnswered(changes[name])
    setConfirmed(null)
  })
  // biome-ignore lint/correctness/useExhaustiveDependencies: refilled per saved version only
  useEffect(() => {
    if (saver.phraseNeeded) return // the change waiting for the phrase stays on the card
    setText(current === null ? '' : String(current))
    setConfirmed(null)
    setAnswered(undefined)
  }, [settings.updated_at, saver.phraseNeeded])
  const typed = numberOf(text)
  const loss = lossToday(days, live ? 'live' : 'sandbox')
  // Only while the typed limit is not the saved one: once saved, the day card says the rest.
  const locks =
    !Number.isNaN(typed) && typed > 0 && typed !== current && loss !== null && typed <= loss
  const warns = locks && answered !== typed
  const asking = warns && confirmed === typed
  const edit = (next: string) => {
    setText(next)
    setAnswered(undefined)
  }
  const save = () => {
    if (locks && !asking) {
      setAnswered(undefined)
      setConfirmed(typed) // the first tap: the card says what saving does, the second saves
      return
    }
    void saver.save({ [name]: typed })
  }
  let label = current === null ? `Turn ${the} daily limit on` : `Save ${the} daily limit`
  if (asking) label = 'Save, and lock new orders until tomorrow'
  return (
    <div className="flex flex-col gap-3">
      <NumberField
        label={current === null ? 'Set a limit for the day' : 'Limit for the day'}
        unit="₹ of loss"
        value={text}
        onChange={edit}
        whole
      />
      {warns && loss !== null && (
        <p role="alert" className="sd-risk-note sd-risk-note--day" data-testid="daily-locks-today">
          <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          {locksTodayWords(loss)}
        </p>
      )}
      <SaveRow
        saver={saver}
        label={label}
        onSave={save}
        disabled={Number.isNaN(typed) || typed === current}
      />
      {current !== null && (
        <Button
          variant="outline"
          className="h-12 text-base"
          onClick={() => void saver.save({ [name]: null })}
          disabled={saver.busy}
        >
          {`Turn ${the} daily limit off (${wholeRupees.format(current)})`}
        </Button>
      )}
    </div>
  )
}

/** The price band (design section 6): the sandbox's, or Live's own. */
export function BandCard({ settings, live = false }: { settings: RiskSettings; live?: boolean }) {
  const saver = useSaveSettings()
  const [fields, set] = useFields(
    settings,
    (s) => ({
      band_on: flagIn(s, 'band_on', live, live),
      band_opt_pct: textIn(s, 'band_opt_pct', live),
      band_opt_min_rs: textIn(s, 'band_opt_min_rs', live),
      band_fut_pct: textIn(s, 'band_fut_pct', live),
      band_cash_pct: textIn(s, 'band_cash_pct', live),
      band_both_sides: flagIn(s, 'band_both_sides', live),
    }),
    saver.phraseNeeded
  )
  const changes = changed(settings, fields, live)
  return (
    <div className="flex flex-col gap-3" data-testid={live ? 'live-band-card' : 'band-card'}>
      <OnOff
        label="Check prices against the market"
        checked={fields.band_on}
        onChange={(band_on) => set({ band_on })}
      />
      <div className="grid grid-cols-2 gap-3">
        <NumberField
          label="Options"
          unit="%"
          value={fields.band_opt_pct}
          onChange={(band_opt_pct) => set({ band_opt_pct })}
        />
        <NumberField
          label="Options, at least"
          unit="₹"
          value={fields.band_opt_min_rs}
          onChange={(band_opt_min_rs) => set({ band_opt_min_rs })}
        />
        <NumberField
          label="Futures"
          unit="%"
          value={fields.band_fut_pct}
          onChange={(band_fut_pct) => set({ band_fut_pct })}
        />
        <NumberField
          label="Cash"
          unit="%"
          value={fields.band_cash_pct}
          onChange={(band_cash_pct) => set({ band_cash_pct })}
        />
      </div>
      <OnOff
        label="Also a price far on the passive side"
        checked={fields.band_both_sides}
        onChange={(band_both_sides) => set({ band_both_sides })}
      />
      <SaveRow
        saver={saver}
        label={live ? 'Save the Live price band' : 'Save the price band'}
        onSave={() => void saver.save(changes)}
        disabled={Object.keys(changes).length === 0}
      />
    </div>
  )
}

/** The order size limit: the sandbox's, or Live's own. */
export function SizeCard({ settings, live = false }: { settings: RiskSettings; live?: boolean }) {
  const saver = useSaveSettings()
  const [fields, set] = useFields(
    settings,
    (s) => ({
      size_on: flagIn(s, 'size_on', live, live),
      max_lots_fo: textIn(s, 'max_lots_fo', live),
      max_qty_cash: textIn(s, 'max_qty_cash', live),
    }),
    saver.phraseNeeded
  )
  const changes = changed(settings, fields, live)
  return (
    <div className="flex flex-col gap-3" data-testid={live ? 'live-size-card' : 'size-card'}>
      <OnOff
        label="Limit the size of a new order"
        checked={fields.size_on}
        onChange={(size_on) => set({ size_on })}
      />
      <div className="grid grid-cols-2 gap-3">
        <NumberField
          label="F&O order"
          unit="lots"
          value={fields.max_lots_fo}
          onChange={(max_lots_fo) => set({ max_lots_fo })}
          whole
        />
        <NumberField
          label="Cash order"
          unit="shares"
          value={fields.max_qty_cash}
          onChange={(max_qty_cash) => set({ max_qty_cash })}
          whole
        />
      </div>
      <SaveRow
        saver={saver}
        label={live ? 'Save the Live size limit' : 'Save the size limit'}
        onSave={() => void saver.save(changes)}
        disabled={Object.keys(changes).length === 0}
      />
    </div>
  )
}

// -- Live's own limits ---------------------------------------------------------------------------

export type LiveLimitKind = 'daily' | 'band' | 'size'

const plain = groupedNumber({ maximumFractionDigits: 2 })

/** Live's own limit in words (v0.26.0): "not set yet", "off", or its numbers. */
export function liveLimitWords(settings: RiskSettings, kind: LiveLimitKind): string {
  if (kind === 'daily') {
    const limit = settings.live_daily_loss_limit ?? null
    return limit === null ? 'not set yet' : `${wholeRupees.format(limit)} of loss a day`
  }
  const on = (kind === 'band' ? settings.live_band_on : settings.live_size_on) ?? null
  if (on === null) return 'not set yet'
  if (!on) return 'off'
  const said = (name: string) => plain.format(Number(valueIn(settings, name, true) ?? 0))
  if (kind === 'size') {
    return `${said('max_lots_fo')} ${settings.live_max_lots_fo === 1 ? 'lot' : 'lots'} an F&O order, ${said('max_qty_cash')} shares a cash order`
  }
  const least = `at least ₹${said('band_opt_min_rs')}`
  const sides = settings.live_band_both_sides ? ', on both sides' : ''
  return `options ${said('band_opt_pct')}% (${least}), futures ${said('band_fut_pct')}%, cash ${said('band_cash_pct')}%${sides}`
}

/** What a Live limit does on this server today: it never reads as protection it is not. */
export function liveLimitNote(stage: RiskStage, inForce: boolean): string {
  if (stage !== 'on') {
    return 'This server checks sandbox orders only for now. What you set here is kept for the day it checks Live orders too.'
  }
  return inForce
    ? 'Checked at every new Live order.'
    : 'Live orders are not held to a limit here until you set one.'
}

/**
 * Live's own limit under the sandbox's: what it stands at in words, what it does today, and its
 * form behind a button, so the sandbox's numbers and Live's are never one row of fields.
 */
export function LiveLimit({
  settings,
  kind,
  stage,
  children,
}: {
  settings: RiskSettings
  kind: LiveLimitKind
  stage: RiskStage
  children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const words = liveLimitWords(settings, kind)
  const unset = words === 'not set yet'
  return (
    <section
      aria-label="Live"
      data-testid={`live-${kind}`}
      className="flex flex-col gap-3 border-t border-[color:var(--divider)] pt-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="min-w-0 flex-1 text-[0.9375rem] leading-snug font-bold">{`Live: ${words}`}</h3>
        <Button
          variant="outline"
          className="h-12 shrink-0 text-base"
          aria-expanded={open}
          onClick={() => setOpen((shown) => !shown)}
        >
          {open ? 'Close' : unset ? 'Set for Live' : 'Change for Live'}
        </Button>
      </div>
      <p className="text-[0.8125rem] text-[color:var(--text-secondary)]">
        {liveLimitNote(stage, !unset && words !== 'off')}
      </p>
      {open && children}
    </section>
  )
}

/** The sandbox's own limit in a card that also has Live's. */
export function SandboxLimit({ children }: { children: ReactNode }) {
  return (
    <section
      aria-label="Sandbox"
      className="flex flex-col gap-3 border-t border-[color:var(--divider)] pt-3"
    >
      <h3 className="text-[0.9375rem] font-bold">Sandbox</h3>
      {children}
    </section>
  )
}

/** Orders per second (read only: set on the server) and the burst brake. */
export function PacingCard({
  settings,
  perSecond,
}: {
  settings: RiskSettings
  perSecond: number | null
}) {
  const saver = useSaveSettings()
  const [fields, set] = useFields(
    settings,
    (s) => ({
      burst_on: s.burst_on,
      burst_n: String(s.burst_n),
      burst_window_s: String(s.burst_window_s),
    }),
    saver.phraseNeeded
  )
  const changes = changed(settings, fields)
  const pace = paceWords(perSecond)
  return (
    <div className="flex flex-col gap-3" data-testid="pacing-card">
      {pace.warn ? (
        <p role="alert" className="sd-risk-note sd-risk-note--day" data-testid="pacing">
          <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          {pace.said}
        </p>
      ) : (
        <p className="text-[0.9375rem] leading-snug" data-testid="pacing">
          {pace.said}
        </p>
      )}
      <OnOff
        label="Pause new orders after a burst"
        checked={fields.burst_on}
        onChange={(burst_on) => set({ burst_on })}
      />
      <div className="grid grid-cols-2 gap-3">
        <NumberField
          label="After"
          unit="orders"
          value={fields.burst_n}
          onChange={(burst_n) => set({ burst_n })}
          whole
        />
        <NumberField
          label="Within"
          unit="seconds"
          value={fields.burst_window_s}
          onChange={(burst_window_s) => set({ burst_window_s })}
          whole
        />
      </div>
      <p className="text-[0.8125rem] text-[color:var(--text-secondary)]">{BRAKE_COUNTS}</p>
      <SaveRow
        saver={saver}
        label="Save the burst brake"
        onSave={() => void saver.save(changes)}
        disabled={Object.keys(changes).length === 0}
      />
    </div>
  )
}

/** The confirm phrase: changing it needs the one it replaces. */
export function PhraseCard() {
  const saver = useSaveSettings()
  const [next, setNext] = useState('')
  useEffect(() => {
    if (saver.said?.ok) setNext('') // saved: the new phrase is not left on the screen
  }, [saver.said])
  return (
    <div className="flex flex-col gap-3" data-testid="phrase-card">
      <p className="text-[0.9375rem] leading-snug">
        Typed to turn the kill switch on or off and to loosen any limit here. It is never shown
        again once saved.
      </p>
      <p className="text-[0.8125rem] text-[color:var(--text-secondary)]">{PHRASE_FORGOTTEN}</p>
      <NewPhraseField value={next} onChange={setNext} />
      <SaveRow
        saver={saver}
        label="Change the phrase"
        onSave={() => void saver.save({ confirm_phrase: next.trim() })}
        disabled={next.trim() === ''}
        phraseHint={PHRASE_FOR_CHANGE}
      />
    </div>
  )
}

/** The phrase being set, masked like the one it replaces. */
function NewPhraseField({ value, onChange }: { value: string; onChange: (next: string) => void }) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1">
      <Label
        htmlFor={id}
        className="text-[0.875rem] font-semibold text-[color:var(--text-secondary)]"
      >
        New phrase
      </Label>
      <PhraseInput id={id} value={value} onChange={onChange} what="new phrase" />
    </div>
  )
}
