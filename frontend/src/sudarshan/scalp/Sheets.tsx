/**
 * What the quick-order screen opens over itself (D22): the question before a buy and before an
 * exit, the expiries, and its settings. The questions are the books' own (`Confirm`: nothing for
 * half a second after they open, one answer however fast it is tapped), and each names what it
 * sends: the contract, the quantity, the price and the book it goes to.
 */
import { Check } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import type { AppMode } from '@/stores/themeStore'
import { units } from '@/sudarshan/books/cards/format'
import type { PositionCover } from '@/sudarshan/books/cards/PositionActions'
import { coverFor } from '@/sudarshan/books/cards/PositionActions'
import {
  ACTION,
  BUY_FILL,
  Confirm,
  OUTLINED,
  SANDBOX_SENTENCE,
  SELL_FILL,
  StaysLine,
  WarningLine,
} from '@/sudarshan/books/cards/parts'
import { exitStays } from '@/sudarshan/books/cards/stays'
import { contractOf } from '@/sudarshan/books/sandboxToast'
import { formatPrice } from '@/sudarshan/dashboard/format'
import type { Listing } from '@/sudarshan/options/api'
import { expiryDay, expirySpeech } from '@/sudarshan/options/words'
import { PRODUCT_MEANING } from '@/sudarshan/ticket/productPref'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import type { Position } from '@/types/trading'
import { INDICES, type Index, type OrderKind, STEPS } from './rules'
import type { QuickSettings, Reach } from './setting'
import { costOf, type Target } from './target'
import {
  kindWords,
  lotsWords,
  priceWords,
  roundRupees,
  slippageWords,
  strikeName,
  waitingWords,
} from './words'

const goesTo = (sandbox: boolean, orders = 1): string => {
  if (sandbox) return SANDBOX_SENTENCE
  return orders === 1 ? 'This is a real order at Upstox.' : 'These are real orders at Upstox.'
}

/** Before a buy: exactly what goes, and why it is asked when the switch is off. */
export function BuyConfirm({
  target,
  warnings,
  sandbox,
  open,
  why,
  onConfirm,
  onClose,
}: {
  /** The buy as it stands now: the strike pressed, its limit following the ask until the press here. */
  target: Target | null
  warnings: readonly string[]
  sandbox: boolean
  open: boolean
  /** It can no longer go, and why. */
  why: string | null
  onConfirm: () => void
  onClose: () => void
}) {
  const cost = target ? costOf(target) : null
  return (
    <Confirm
      open={open}
      title={target ? `Buy ${contractOf(target)}?` : ''}
      description={
        target && (
          <>
            {warnings.map((text) => (
              <WarningLine key={text} text={text} />
            ))}
            {why && <WarningLine text={why} />}
            <Facts
              rows={[
                ['Quantity', `${units(target.quantity)} (${lotsWords(target.lots)})`],
                ['Price', priceWords(target.kind, target.limit)],
                ['Ask now', target.ask === null ? 'none' : formatPrice(target.ask, 2)],
                ...(target.kind === 'LIMIT'
                  ? ([['Over the ask', slippageWords(target.slippage)]] as const)
                  : []),
                ['Cost', cost === null ? 'not known' : `about ${roundRupees(cost)}`],
                ['Product', `${target.product}, ${PRODUCT_MEANING[target.product].toLowerCase()}`],
              ]}
            />
            <span className="block pt-1">{goesTo(sandbox)}</span>
          </>
        )
      }
      confirmLabel={target ? `Buy ${strikeName(target.strike, target.side)}` : 'Buy'}
      confirmClassName={cn(BUY_FILL, 'px-2')}
      confirmDisabled={why !== null}
      onConfirm={onConfirm}
      onClose={onClose}
    />
  )
}

/** Name and value, one line each. Spans: a dialog's description is one paragraph. */
function Facts({ rows }: { rows: ReadonlyArray<readonly [string, string]> }) {
  return (
    <span className="flex flex-col gap-0.5 text-left text-sm text-foreground">
      {rows.map(([name, value]) => (
        <span key={name} className="flex justify-between gap-3">
          <span className="text-[color:var(--text-secondary)]">{name}</span>{' '}
          <span className="text-right font-semibold tabular-nums">{value}</span>
        </span>
      ))}
    </span>
  )
}

export interface AskedExit {
  position: Position
  /** What is left to sell or buy back: the whole position, or half of it. */
  quantity: number
  half: boolean
}

/** Before an exit, or half of one: what goes, and the stop it leaves working. */
export function ExitConfirm({
  asked,
  warnings,
  cover,
  waiting,
  sandbox,
  onConfirm,
  onClose,
}: {
  asked: AskedExit | null
  warnings: readonly string[]
  cover: PositionCover
  /** Buys on the same contract still waiting to be filled. */
  waiting: number
  sandbox: boolean
  onConfirm: () => void
  onClose: () => void
}) {
  const long = asked === null || Number(asked.position.quantity) > 0
  const stays =
    asked && cover.state === 'ready'
      ? exitStays(coverFor(cover, asked.position), asked.position)
      : null
  return (
    <Confirm
      open={asked !== null}
      title={
        asked
          ? `Exit ${asked.half ? 'half of ' : ''}${contractOf(asked.position)}: ${long ? 'sell' : 'buy'} ${units(asked.quantity)} at market?`
          : ''
      }
      description={
        asked && (
          <>
            {warnings.map((text) => (
              <WarningLine key={text} text={text} />
            ))}
            {asked.half
              ? `${units(Math.abs(Number(asked.position.quantity)) - asked.quantity)} (${asked.position.product}) stay open. `
              : `This closes the position (${asked.position.product}). `}
            {goesTo(sandbox)}
            {stays && <StaysLine text={stays} />}
            {waiting > 0 && <StaysLine text={waitingWords(waiting) ?? ''} />}
          </>
        )
      }
      cancelLabel="Keep it"
      confirmLabel={asked?.half ? 'Exit half' : 'Exit'}
      confirmClassName={long ? SELL_FILL : BUY_FILL}
      onConfirm={onConfirm}
      onClose={onClose}
    />
  )
}

/** Before Exit all: always asked, and each position it closes is named. */
export function ExitAllConfirm({
  open,
  positions,
  others,
  warnings,
  stays,
  waiting,
  sandbox,
  onConfirm,
  onClose,
}: {
  open: boolean
  /** The options it exits: those listed, less any whose exit is on its way. */
  positions: readonly Position[]
  /** Open positions it leaves alone. */
  others: number
  warnings: readonly string[]
  /** A stop or a target works on one of them. */
  stays: boolean
  /** Option buys still waiting to be filled. */
  waiting: number
  sandbox: boolean
  onConfirm: () => void
  onClose: () => void
}) {
  const n = positions.length
  return (
    <Confirm
      open={open}
      title={n === 1 ? 'Exit the option you hold?' : `Exit all ${n} options you hold?`}
      description={
        <>
          {warnings.map((text) => (
            <WarningLine key={text} text={text} />
          ))}
          <span className="block">At market price:</span>
          {positions.map((position) => (
            <span
              key={`${position.exchange}:${position.symbol}:${position.product}`}
              className="block font-semibold text-foreground"
            >
              {Number(position.quantity) > 0 ? 'Sell' : 'Buy'}{' '}
              {units(Math.abs(Number(position.quantity)))} {contractOf(position)} (
              {position.product})
            </span>
          ))}
          <span className="block">
            {others > 0 &&
              `Your ${others} other open position${others === 1 ? ' stays' : 's stay'} as ${others === 1 ? 'it is' : 'they are'}. `}
            {goesTo(sandbox, n)}
          </span>
          {stays && (
            <StaysLine text="Their working stops and targets stay working. Cancel them in Orders after." />
          )}
          {waiting > 0 && <StaysLine text={waitingWords(waiting) ?? ''} />}
        </>
      }
      cancelLabel="Keep them"
      confirmLabel="Exit all"
      confirmDisabled={n === 0}
      onConfirm={onConfirm}
      onClose={onClose}
    />
  )
}

/** The indices whose options this screen buys. */
export function IndexSheet({
  open,
  index,
  onPick,
  onClose,
}: {
  open: boolean
  index: Index
  onPick: (index: Index) => void
  onClose: () => void
}) {
  return (
    <BottomSheet
      open={open}
      onOpenChange={(shown) => !shown && onClose()}
      title="Index"
      description="Another index starts at one lot, on its own ATM"
    >
      <ul className="flex flex-col gap-2">
        {INDICES.map((each) => (
          <li key={each.underlying}>
            <button
              type="button"
              aria-pressed={each === index}
              onClick={() => onPick(each)}
              className={cn(
                OUTLINED,
                'w-full justify-between',
                each === index && 'border-primary font-bold'
              )}
            >
              {each.underlying}
              {each === index && <Check aria-hidden="true" className="size-5 text-primary" />}
            </button>
          </li>
        ))}
      </ul>
    </BottomSheet>
  )
}

/** The expiries still trading, the nearest first. */
export function ExpirySheet({
  open,
  listing,
  expiry,
  now,
  onPick,
  onClose,
}: {
  open: boolean
  listing: Listing | null
  expiry: string | null
  now: number
  onPick: (expiry: string) => void
  onClose: () => void
}) {
  const dates = (listing?.expiries ?? []).filter((each) => each.stops_at > now)
  return (
    <BottomSheet
      open={open}
      onOpenChange={(shown) => !shown && onClose()}
      title="Expiry"
      description={listing ? `${listing.underlying} options` : undefined}
    >
      <ul className="grid grid-cols-2 gap-2">
        {dates.map(({ date }) => (
          <li key={date}>
            <button
              type="button"
              aria-pressed={date === expiry}
              onClick={() => onPick(date)}
              className={cn(OUTLINED, 'w-full', date === expiry && 'border-primary font-bold')}
            >
              {expiryDay(date)}
              <span className="text-xs font-medium text-[color:var(--text-secondary)]">
                {expirySpeech(date, now).split(', ')[1]}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </BottomSheet>
  )
}

function Choice({
  name,
  label,
  detail,
  checked,
  onPick,
}: {
  name: string
  label: string
  detail?: string
  checked: boolean
  onPick: () => void
}) {
  return (
    <label className="flex min-h-12 cursor-pointer items-center gap-3 rounded-[0.75rem] border border-[color:var(--border-subtle)] px-3 py-1.5 has-[:checked]:border-primary has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring">
      <input
        type="radio"
        name={name}
        checked={checked}
        onChange={onPick}
        className="size-5 shrink-0 accent-[color:var(--primary)]"
      />
      <span className="flex flex-col">
        <span className="text-sm font-bold">{label}</span>
        {detail && (
          <span className="text-xs font-medium text-[color:var(--text-secondary)]">{detail}</span>
        )}
      </span>
    </label>
  )
}

function Group({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="pb-1.5 text-[0.9375rem] font-bold">{title}</legend>
      {note && (
        <p className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">{note}</p>
      )}
      {children}
    </fieldset>
  )
}

/** Two choices a row, or one where the larger text leaves no room for two. */
const PAIRS = 'grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-2'

const REACH: ReadonlyArray<{ reach: Reach; label: string; detail: string }> = [
  { reach: 'off', label: 'Off', detail: 'The screen buys nothing and reads no prices.' },
  {
    reach: 'analyze',
    label: 'Analyze mode only',
    detail: 'Buys go to the sandbox, never to Upstox.',
  },
  { reach: 'on', label: 'Analyze and Live', detail: 'In Live, Buy sends a real order to Upstox.' },
]

/** The screen's own settings, kept on this phone. */
export function SettingsSheet({
  open,
  settings,
  mode,
  asks,
  quantity,
  marketOrders,
  onChange,
  onAsks,
  onClose,
}: {
  open: boolean
  settings: QuickSettings
  mode: AppMode
  /** Each order asks first, in this mode, today. */
  asks: boolean
  /** The quantity on the screen, for what a step can cost. */
  quantity: number
  /** A market order is offered on the expiry shown. */
  marketOrders: boolean
  onChange: (change: Partial<QuickSettings>) => void
  onAsks: (asks: boolean) => void
  onClose: () => void
}) {
  const pick = (kind: OrderKind, step = settings.step) => onChange({ kind, step })
  const place = mode === 'live' ? 'Live' : 'Analyze mode'
  return (
    <BottomSheet
      open={open}
      onOpenChange={(shown) => !shown && onClose()}
      title="Quick order settings"
      hiddenDescription="The kind of order, whether each one asks, and where the screen may buy"
    >
      <div className="flex flex-col gap-5">
        <Group
          title="Kind of order"
          note="A limit never pays more than it says. It can also stay unfilled when the price runs away."
        >
          <div className={PAIRS}>
            {STEPS.map((step) => (
              <Choice
                key={step}
                name="quick-kind"
                label={kindWords('LIMIT', step)}
                detail={quantity > 0 ? slippageWords(step * quantity) : undefined}
                checked={settings.kind === 'LIMIT' && settings.step === step}
                onPick={() => pick('LIMIT', step)}
              />
            ))}
          </div>
          <Choice
            name="quick-kind"
            label={kindWords('MARKET', 0)}
            detail={
              marketOrders
                ? 'Fills at the prices offered, which can be well above the ask.'
                : 'Not offered on an expiry this far away: few trade it, and it could fill far from the ask. It goes as a limit.'
            }
            checked={settings.kind === 'MARKET'}
            onPick={() => pick('MARKET')}
          />
        </Group>
        <Group
          title="Ask before each order"
          note="Off lasts for today and for this mode only. A press still asks when the price is not current, when an earlier buy was never confirmed, and when the screen changed just before it."
        >
          <Choice
            name="quick-asks"
            label="Ask first"
            detail="Each buy and each exit shows what it sends, and waits for a second tap."
            checked={asks}
            onPick={() => onAsks(true)}
          />
          <Choice
            name="quick-asks"
            label="One press sends"
            detail={`In ${place}, until midnight. Exit all always asks.`}
            checked={!asks}
            onPick={() => onAsks(false)}
          />
        </Group>
        <Group title="Strikes shown">
          <div className={PAIRS}>
            {([1, 2] as const).map((sides) => (
              <Choice
                key={sides}
                name="quick-sides"
                label={sides === 1 ? 'ATM and 1 either side' : 'ATM and 2 either side'}
                checked={settings.sides === sides}
                onPick={() => onChange({ sides })}
              />
            ))}
          </div>
        </Group>
        <Group title="Where it may buy">
          {REACH.map((each) => (
            <Choice
              key={each.reach}
              name="quick-reach"
              label={each.label}
              detail={each.detail}
              checked={settings.reach === each.reach}
              onPick={() => onChange({ reach: each.reach })}
            />
          ))}
        </Group>
        <button
          type="button"
          onClick={onClose}
          className={cn(ACTION, 'bg-primary text-primary-foreground')}
        >
          Done
        </button>
      </div>
    </BottomSheet>
  )
}
