/**
 * The foot of the quick-order screen, under the thumb (D22): the mode it trades in, the lots, the
 * kind of order, and Buy CE and Buy PE, each naming its strike and its limit. It stands on the
 * bottom menu and never moves: whatever there is to say opens above the buttons, so no message
 * ever pushes a button under a finger.
 */
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Hourglass,
  type Info,
  Minus,
  Plus,
  X,
  XCircle,
} from 'lucide-react'
import { type ReactNode, useId } from 'react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import type { AppMode } from '@/stores/themeStore'
import { ACTION, BUY_FILL, ProductChip, UNAVAILABLE } from '@/sudarshan/books/cards/parts'
import { formatAmount } from '@/sudarshan/dashboard/format'
import { MODE_CHIP, MODE_CHIP_BASE, MODE_DOT } from '@/sudarshan/modeChip'
import { PRODUCT_MEANING, type Product } from '@/sudarshan/ticket/productPref'
import type { Hold } from './buys'
import type { Block } from './gate'
import { sideBlock } from './gate'
import type { PressLock } from './press'
import type { OrderKind, Side } from './rules'
import type { Target } from './target'
import {
  type BuyNews,
  kindWords,
  lotsWords,
  priceWords,
  SIDE_WORD,
  slippageWords,
  strikeName,
} from './words'

const LINK =
  'inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'
const STEP =
  'inline-flex size-12 shrink-0 items-center justify-center rounded-[0.75rem] border border-input bg-card outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-45'

const LOOK: Record<BuyNews['tone'], { icon: typeof Info; className: string }> = {
  wait: { icon: Hourglass, className: 'bg-[color:var(--surface-2)] text-foreground' },
  good: { icon: CheckCircle2, className: 'bg-[color:var(--up-tint)] text-foreground' },
  warn: {
    icon: AlertTriangle,
    className: 'bg-[color:var(--gold-tint)] text-[color:var(--warning-text)]',
  },
  bad: { icon: XCircle, className: 'bg-[color:var(--down-tint)] text-foreground' },
}

function Note({
  tone,
  title,
  wait,
  children,
  actions,
  aside,
  onDismiss,
  testId,
}: {
  tone: BuyNews['tone']
  title?: string
  /** What changes by the second: beside the news, never read out as news. */
  wait?: string
  children: ReactNode
  actions?: ReactNode
  /** The one next step, beside the words: a line of its own would cost the screen 48 px. */
  aside?: ReactNode
  onDismiss?: () => void
  testId: string
}) {
  const { icon: Icon, className } = LOOK[tone]
  return (
    <div
      data-testid={testId}
      data-tone={tone}
      className={cn('flex items-start gap-2 rounded-[0.75rem] px-2.5 py-1.5', className)}
    >
      <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <div className="flex min-w-0 flex-1 flex-col">
        <output className="flex flex-col text-[0.8125rem] leading-snug">
          {title && <span className="text-sm font-bold">{title}</span>}
          <span className="font-medium">{children}</span>
        </output>
        {wait && <span className="text-[0.8125rem] leading-snug font-medium">{wait}</span>}
        {actions && <span className="flex flex-wrap gap-x-4">{actions}</span>}
      </div>
      {aside && <span className="-my-1 shrink-0 self-center">{aside}</span>}
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="-my-1.5 -mr-2.5 inline-flex size-12 shrink-0 items-center justify-center rounded-[0.75rem] outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X aria-hidden="true" className="size-4" />
          <span className="sr-only">Put this away</span>
        </button>
      )}
    </div>
  )
}

export function BuyBar({
  mode,
  products,
  asks,
  targets,
  picks,
  lots,
  lot,
  cap,
  kind,
  step,
  news,
  block,
  warning,
  hold,
  press,
  onLots,
  onKind,
  onBuy,
  onFollow,
  onLook,
  onDismiss,
  onNext,
}: {
  mode: AppMode
  /** What each side's buy goes as: they differ when one of the two is held in another product. */
  products: Record<Side, Product>
  /** Each order asks first. */
  asks: boolean
  targets: Record<Side, Target | null>
  /** The strike picked for each side; null follows the ATM. */
  picks: Record<Side, number | null>
  lots: number
  lot: number | null
  cap: number
  kind: OrderKind
  step: number
  /** What became of the last buy. */
  news: BuyNews | null
  /** What stops every buy. */
  block: Block | null
  /** The prices are not current, in words. */
  warning: string | null
  hold: Hold | null
  press: PressLock
  onLots: (lots: number) => void
  onKind: () => void
  /** A press on Buy: what its button named when the finger went down, and when that was. */
  onBuy: (side: Side, target: Target, pressedAt: number) => void
  /** Both sides back to the ATM. */
  onFollow: () => void
  /** Read the order book now. */
  onLook: () => void
  onDismiss: () => void
  onNext: (block: Block) => void
}) {
  const waits = hold === 'sending' || hold === 'unsure'
  const why = useId()
  const slippage = targets.ce?.slippage ?? targets.pe?.slippage ?? null
  return (
    <section
      aria-label="Buy"
      data-testid="quick-buy-bar"
      className="-mx-4 sticky bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-10 mt-auto flex flex-col gap-1.5 border-t bg-card px-4 pt-1.5 pb-2 shadow-[0_-6px_18px_rgb(16_24_40/0.08)] md:bottom-0"
    >
      {/* Never so tall that it would push Buy off a small screen: it scrolls within itself. */}
      <div id={why} className="flex max-h-[30dvh] flex-col gap-2 overflow-y-auto empty:hidden">
        {news && (
          <Note
            tone={news.tone}
            title={news.title}
            wait={news.wait}
            testId="quick-news"
            onDismiss={news.done ? onDismiss : undefined}
            // While it is not known, the two ways to find out; after that one link beside the words.
            actions={
              news.orders &&
              !news.done && (
                <>
                  <button type="button" onClick={onLook} className={LINK}>
                    Check Orders now
                  </button>
                  <Link to="/orderbook" className={LINK}>
                    Open Orders
                  </Link>
                </>
              )
            }
            aside={
              news.orders &&
              news.done && (
                <Link to="/orderbook" className={LINK}>
                  Open Orders
                </Link>
              )
            }
          >
            {news.detail}
          </Note>
        )}
        {block && !waits && (
          <Note
            tone="warn"
            testId="quick-block"
            aside={
              block.next && (
                <button type="button" onClick={() => onNext(block)} className={LINK}>
                  {block.next.to === 'risk'
                    ? 'Open Risk'
                    : block.next.to === 'settings'
                      ? 'Settings'
                      : 'Next expiry'}
                </button>
              )
            }
          >
            {block.why}
          </Note>
        )}
        {!block && !waits && warning && (
          <Note tone="warn" testId="quick-old">
            {warning}
          </Note>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]">
        <span
          data-testid="quick-mode"
          className={cn(
            'inline-flex h-6 items-center border px-2 text-[0.71875rem]',
            MODE_CHIP_BASE,
            MODE_CHIP[mode]
          )}
        >
          <span aria-hidden="true" className={cn('size-1.5 rounded-full', MODE_DOT[mode])} />
          {mode === 'live' ? 'Live' : 'Analyze'}
        </span>
        {products.ce === products.pe ? (
          <ProductName product={products.ce} />
        ) : (
          (['ce', 'pe'] as const).map((side) => (
            <span key={side} className="inline-flex items-center gap-1">
              {SIDE_WORD[side]} <ProductName product={products[side]} />
            </span>
          ))
        )}
        <span>{asks ? 'Asks first' : 'One press sends'}</span>
        {(picks.ce !== null || picks.pe !== null) && (
          <button type="button" onClick={onFollow} className={cn(LINK, 'ml-auto')}>
            Follow the ATM
          </button>
        )}
      </div>
      {/* Nothing to set while nothing can be bought: its room goes to what is held. */}
      {block === null && hold !== 'unsure' && (
        <div className="flex flex-wrap items-center gap-2">
          <fieldset className="flex items-center gap-0.5">
            <legend className="sr-only">Lots</legend>
            <button
              type="button"
              aria-label="One lot fewer"
              disabled={lots <= 1}
              onClick={() => onLots(lots - 1)}
              className={STEP}
            >
              <Minus aria-hidden="true" className="size-5" />
            </button>
            <output
              data-testid="quick-lots"
              className="flex min-w-13 flex-col items-center text-center leading-tight tabular-nums"
            >
              <span className="text-[0.9375rem] font-bold whitespace-nowrap">
                {lotsWords(lots)}
              </span>
              <span className="text-xs font-medium text-[color:var(--text-secondary)]">
                {lot === null
                  ? 'size not read'
                  : `${formatAmount(lots * lot, 0)}${lots >= cap && cap > 0 ? ' (most)' : ''}`}
              </span>
            </output>
            <button
              type="button"
              aria-label="One lot more"
              disabled={lots >= cap}
              onClick={() => onLots(lots + 1)}
              className={STEP}
            >
              <Plus aria-hidden="true" className="size-5" />
            </button>
          </fieldset>
          <button
            type="button"
            onClick={onKind}
            aria-haspopup="dialog"
            className="flex min-h-12 min-w-32 flex-1 flex-col justify-center rounded-[0.75rem] border border-input bg-card px-2 py-0.5 text-left leading-tight outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="flex items-center justify-between gap-0.5">
              <span className="text-[0.84375rem] font-bold">{kindWords(kind, step)}</span>
              <ChevronDown aria-hidden="true" className="size-4 shrink-0" />
            </span>
            <span className="text-xs font-medium text-[color:var(--text-secondary)]">
              {kind === 'MARKET' ? 'whatever is offered' : slippageWords(slippage)}
            </span>
            <span className="sr-only">Change the kind of order</span>
          </button>
        </div>
      )}
      <div className="grid grid-cols-2 gap-2">
        {(['ce', 'pe'] as const).map((side) => (
          <BuyButton
            key={side}
            side={side}
            target={targets[side]}
            follows={picks[side] === null}
            off={block !== null || hold !== null}
            why={why}
            press={press}
            onBuy={onBuy}
          />
        ))}
      </div>
    </section>
  )
}

function ProductName({ product }: { product: Product }) {
  return (
    <>
      <ProductChip product={product} />
      <span className="sr-only">{PRODUCT_MEANING[product]}</span>
    </>
  )
}

function BuyButton({
  side,
  target,
  follows,
  off,
  why,
  press,
  onBuy,
}: {
  side: Side
  target: Target | null
  follows: boolean
  /** Nothing can be bought just now: the bar says why above the buttons. */
  off: boolean
  /** Where the bar says it. */
  why: string
  press: PressLock
  onBuy: (side: Side, target: Target, pressedAt: number) => void
}) {
  const none = target === null ? 'No contract' : sideBlock(target.price, target.quantity)
  const shut = off || none !== null || target === null
  const what = target === null ? SIDE_WORD[side] : strikeName(target.strike, side)
  const at = none ?? (target === null ? '' : priceWords(target.kind, target.limit))
  return (
    <button
      type="button"
      data-buy={side}
      data-strike={target?.strike}
      aria-disabled={shut || undefined}
      aria-describedby={off ? why : undefined}
      onPointerDown={(event) => press.land(`buy:${side}`, target, event)}
      onClick={() => {
        const pressed = press.take(`buy:${side}`, target)
        if (!shut && pressed.value !== null) onBuy(side, pressed.value, pressed.at)
      }}
      className={cn(
        shut ? UNAVAILABLE : cn(ACTION, BUY_FILL),
        'min-h-14 flex-col gap-0 px-1 text-center leading-tight'
      )}
    >
      <span className="text-base font-bold">Buy {what}</span>
      <span className="text-[0.8125rem] font-semibold tabular-nums">
        {at}
        {follows && target !== null && ' · ATM'}
      </span>
    </button>
  )
}
