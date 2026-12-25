import { Check, Clock } from 'lucide-react'
import { memo, type PointerEvent, useEffect, useRef } from 'react'
import { cn } from '@/lib/utils'
import { directionOf, formatAmount, formatPercent, formatPrice } from '@/sudarshan/dashboard/format'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import { type HeldMark, heldFigure } from '@/sudarshan/ticket/held'
import { formatChange, type TickDirection } from '@/sudarshan/watchlist/rows'
import { BUILD_UP_WORDS, type LegView, type StrikeView } from './model'
import { oiWords, strikeWords } from './words'

export type ChainView = 'price' | 'oi' | 'greeks'

const GREY = 'text-[color:var(--stale)]'
const SMALL = 'text-xs leading-tight font-semibold'
/**
 * Below 360 px with Larger text the day's change runs as one line of words that wraps, its arrow
 * on the first line with the change (v0.24.0 phone review L6): as a row of two parts the arrow
 * stood alone on a line over "+9.30 ·" and "+17.0%", and every row took a line more. Every
 * other size keeps the row of two parts, where the arrow's own line is only as tall as the arrow.
 */
const NARROW_LARGE_FLOW = 'max-[22.5rem]:[:root[data-text=large]_&]:block'
const NARROW_LARGE_ARROW =
  'max-[22.5rem]:[:root[data-text=large]_&]:mr-1 max-[22.5rem]:[:root[data-text=large]_&]:inline'

const dash = (
  <>
    <span aria-hidden="true">&mdash;</span>
    <span className="sr-only">not available</span>
  </>
)

/** Everything a row draws, as one text: the row re-renders only when this changes. */
export function rowSignature(
  row: StrikeView,
  view: ChainView,
  extra: {
    ceTick: TickDirection | null
    peTick: TickDirection | null
    grey: boolean
    maxOi: number
    itm: 'ce' | 'pe' | null
  }
): string {
  const leg = (each: LegView | null) =>
    each === null
      ? '-'
      : [
          each.ltp,
          each.change?.toFixed(2),
          view === 'oi' ? `${each.oi}|${each.oiChange}|${each.buildUp}` : '',
          view === 'greeks'
            ? `${each.greeks?.delta.toFixed(2)}|${each.greeks?.theta.toFixed(2)}`
            : '',
          view !== 'oi' ? each.greeks?.iv?.toFixed(1) : '',
        ].join(',')
  return [
    row.strike,
    row.atm,
    row.live,
    view,
    leg(row.ce),
    leg(row.pe),
    row.pcr?.toFixed(2),
    extra.ceTick,
    extra.peTick,
    extra.grey,
    extra.maxOi,
    extra.itm,
  ].join(';') // prettier-ignore
}

function Second({ leg, view, grey }: { leg: LegView; view: ChainView; grey: boolean }) {
  if (view === 'price') {
    if (leg.change === null || leg.changePct === null) return <span className={SMALL}>{dash}</span>
    const direction = directionOf(leg.change)
    return (
      <span
        className={cn(
          SMALL,
          'inline-flex flex-wrap items-center justify-[inherit] gap-x-1',
          NARROW_LARGE_FLOW,
          grey ? GREY : TREND_TEXT[direction]
        )}
      >
        <TrendArrow direction={direction} className={cn('size-2', NARROW_LARGE_ARROW)} />
        {formatChange(leg.change)} · {formatPercent(leg.changePct, 1)}
      </span>
    )
  }
  if (view === 'oi') {
    const direction = leg.oiChange === null ? 'flat' : directionOf(leg.oiChange, 0)
    return (
      <>
        <span className={cn(SMALL, 'inline-flex items-center gap-1', grey && GREY)}>
          <span className="sr-only">open interest</span>
          {leg.oi === null ? dash : oiWords(leg.oi)}
          {leg.oiChange !== null && (
            <span
              className={cn(
                'inline-flex items-center gap-0.5',
                grey ? GREY : TREND_TEXT[direction]
              )}
            >
              <TrendArrow direction={direction} className="size-2" />
              {direction === 'up' ? '+' : direction === 'down' ? '−' : ''}
              {oiWords(leg.oiChange)}
            </span>
          )}
        </span>
        {leg.buildUp && (
          <span
            className={cn(SMALL, 'font-medium', grey ? GREY : 'text-[color:var(--text-secondary)]')}
          >
            {BUILD_UP_WORDS[leg.buildUp]}
          </span>
        )}
      </>
    )
  }
  const greeks = leg.greeks
  return (
    <span className={cn(SMALL, grey && GREY)}>
      {greeks ? (
        <>
          <span aria-hidden="true">Δ</span>
          <span className="sr-only">delta</span> {greeks.delta.toFixed(2)}{' '}
          <span aria-hidden="true">· Θ</span>
          <span className="sr-only">theta</span> {formatChange(greeks.theta)}
        </>
      ) : (
        dash
      )}
    </span>
  )
}

/** A held leg's quantity as the cell writes it: a sign, a true minus, the app's grouping. */
export { heldFigure }

/**
 * What a screen reader hears of a held leg, last in the side's name, after its figures:
 * ", held long 65" (with the product where a leg is held in two). Last, so no figure follows
 * the quantity and runs into it.
 */
function heldWords(marks: readonly HeldMark[]): string {
  const each = marks.map(
    (mark) =>
      `held ${mark.quantity > 0 ? 'long' : 'short'} ${formatAmount(Math.abs(mark.quantity), 0)}${marks.length > 1 ? ` ${mark.product}` : ''}`
  )
  return `, ${each.join(', ')}`
}

/** What a row's marks say, for its memo: the same marks, the same text. */
export const heldText = (marks: readonly HeldMark[] | undefined): string =>
  (marks ?? []).map((each) => `${each.product}${each.quantity}`).join(',')

/**
 * A held leg (N15.4): "+65 LONG" or "−65 SHORT", the sign and the word in the side's ink (buy
 * or sell), on the card's white so they keep their contrast on a tinted cell; a leg held in two
 * products says each, with its product. Never the colour alone. At 0.75rem, 12 px at normal text
 * (v0.24.0 phone review L5: 11 px was small for a phone outdoors).
 */
function HeldMarks({ marks }: { marks: readonly HeldMark[] }) {
  return (
    // Read once, in the side's own name ("held long 65"): the marks are what the eye reads.
    <span aria-hidden="true" data-held-marks="true" className="relative flex flex-wrap gap-1">
      {marks.map((each) => (
        <span
          key={each.product}
          data-held={heldFigure(each.quantity)}
          className={cn(
            'inline-flex items-center rounded border border-current bg-card px-1 text-[0.75rem] leading-tight font-bold whitespace-nowrap',
            each.quantity > 0 ? 'text-[color:var(--buy-solid)]' : 'text-[color:var(--sell-solid)]'
          )}
        >
          {heldFigure(each.quantity)} {each.quantity > 0 ? 'LONG' : 'SHORT'}
          {marks.length > 1 ? ` · ${each.product}` : ''}
        </span>
      ))}
    </span>
  )
}

/** A press this long on a call or put picks it for a combination chart (M4.13, N1.5); a tap opens its sheet. */
export const PICK_HOLD_MS = 400
/** How far a finger may drift, in CSS pixels, and still be pressing. */
const PICK_SLOP_PX = 8

/** The press that picks a side, or null where nothing is picked here. */
function usePickPress(pick: (() => void) | undefined) {
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const start = useRef<{ x: number; y: number } | null>(null)
  const fired = useRef(false)
  const stop = () => {
    if (timer.current) clearTimeout(timer.current)
    timer.current = null
    start.current = null
  }
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current)
    },
    []
  )
  if (!pick) return null
  return {
    handlers: {
      onPointerDown: (event: PointerEvent) => {
        fired.current = false
        start.current = { x: event.clientX, y: event.clientY }
        timer.current = setTimeout(() => {
          timer.current = null
          fired.current = true
          pick()
        }, PICK_HOLD_MS)
      },
      onPointerMove: (event: PointerEvent) => {
        const at = start.current
        if (at && Math.hypot(event.clientX - at.x, event.clientY - at.y) > PICK_SLOP_PX) stop()
      },
      onPointerUp: stop,
      onPointerCancel: stop,
      onPointerLeave: stop,
      // A held finger on Android also asks for the browser's menu: the press is the pick.
      onContextMenu: (event: { preventDefault(): void }) => event.preventDefault(),
    },
    /** True once after a press that picked: the click ending it is not a tap. */
    swallow: () => {
      const was = fired.current
      fired.current = false
      return was
    },
  }
}

function Side({
  leg,
  side,
  strike,
  view,
  tick,
  grey,
  itm,
  share,
  picked,
  held,
  onOpen,
  onPick,
}: {
  leg: LegView | null
  side: 'ce' | 'pe'
  strike: number
  view: ChainView
  tick: TickDirection | null
  grey: boolean
  itm: boolean
  /** The strike's open interest as a share of the largest shown, 0 to 1; the bar is decoration. */
  share: number
  /** Picked for a combination chart. */
  picked: boolean
  /** The open positions on this leg (N15.4); none, or undefined, for a leg not held. */
  held?: readonly HeldMark[]
  onOpen: (strike: number, side: 'ce' | 'pe') => void
  onPick?: (strike: number, side: 'ce' | 'pe') => void
}) {
  const press = usePickPress(onPick ? () => onPick(strike, side) : undefined)
  const call = side === 'ce'
  const name = `${strikeWords(strike)} ${call ? 'call' : 'put'}`
  if (leg === null) {
    return (
      <span
        className={cn(
          'flex min-h-16 items-center px-2 text-sm',
          call ? 'justify-start' : 'justify-end'
        )}
      >
        <span aria-hidden="true">&mdash;</span>
        <span className="sr-only">{name} is not listed</span>
      </span>
    )
  }
  const cell = (
    <button
      type="button"
      data-leg={side.toUpperCase()}
      data-itm={itm || undefined}
      data-picked={picked || undefined}
      {...press?.handlers}
      onClick={() => {
        if (!press?.swallow()) onOpen(strike, side)
      }}
      className={cn(
        'relative flex h-full min-h-16 w-full flex-col justify-center gap-0.5 overflow-hidden px-2 py-1 outline-none select-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset',
        call ? 'items-start text-left' : 'items-end text-right',
        itm && 'bg-[color:var(--surface-2)]',
        picked && 'ring-2 ring-[color:var(--brand)] ring-inset'
      )}
    >
      {view === 'oi' && share > 0 && (
        <span
          aria-hidden="true"
          data-oi-bar="true"
          className={cn(
            'absolute inset-y-1 bg-[color:var(--primary-tint)]',
            call ? 'right-0 rounded-l-md' : 'left-0 rounded-r-md'
          )}
          style={{ width: `${Math.max(2, Math.round(share * 100))}%` }}
        />
      )}
      {itm && (
        <span
          aria-hidden="true"
          className={cn(
            'absolute top-0 size-0 border-t-[0.5rem] border-t-[color:var(--border-strong)] border-x-transparent',
            call ? 'left-0 border-r-[0.5rem]' : 'right-0 border-l-[0.5rem]'
          )}
        />
      )}
      <span className="sr-only">
        {name}
        {itm ? ', in the money' : ''}
        {picked ? ', picked for a chart' : ''}
      </span>
      {held && held.length > 0 && <HeldMarks marks={held} />}
      {picked && (
        <span
          aria-hidden="true"
          className="relative rounded bg-[color:var(--primary-tint)] px-1 text-[0.6875rem] leading-tight font-bold text-primary"
        >
          Picked
        </span>
      )}
      {/* v0.13.0 review L2: one meaning for an arrow. The premium is the figure itself, in ink;
          the arrow, sign and colour below it are the day's change, which says so with its sign
          and per cent. The last tick's arrow used to sit here, and could point down in red over
          a day's change pointing up in green. `data-tick` still says the last tick's side. */}
      <span
        data-tick={tick ?? undefined}
        className={cn(
          'relative inline-flex items-center gap-1 text-base leading-tight font-bold',
          grey ? GREY : 'text-[color:var(--text-primary)]'
        )}
      >
        {leg.ltp === null ? dash : formatPrice(leg.ltp)}
      </span>
      <span className={cn('relative flex flex-col gap-0.5', call ? 'items-start' : 'items-end')}>
        <Second leg={leg} view={view} grey={grey} />
      </span>
      {held && held.length > 0 && <span className="sr-only">{heldWords(held)}</span>}
    </button>
  )
  if (!onPick) return cell
  // The press that picks needs a finger. A keyboard and a screen reader get a button of their
  // own after the side: not drawn and not in a finger's way until the keyboard reaches it. Then
  // the side makes room under its figures and the button shows there, 48 dp, so the last price
  // and the change stay readable (v0.21.0 phone review L4: it used to lie over them). Pressed
  // says the side is picked, in a word and a tick as well as to a screen reader.
  return (
    <div className="relative min-w-0 has-[[data-pick]:focus-visible]:pb-[3.5rem]">
      {cell}
      <button
        type="button"
        data-pick={side.toUpperCase()}
        aria-pressed={picked}
        onClick={() => onPick(strike, side)}
        className={cn(
          'pointer-events-none absolute bottom-1 z-10 inline-flex min-h-12 min-w-12 items-center justify-center gap-1 rounded-xl border border-[color:var(--border-strong)] bg-card px-3 text-sm font-semibold text-primary opacity-0 outline-none focus-visible:pointer-events-auto focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-ring',
          picked && 'border-[color:var(--brand)] bg-[color:var(--primary-tint)]',
          call ? 'left-1' : 'right-1'
        )}
      >
        {picked && <Check aria-hidden="true" className="size-4" />}
        <span aria-hidden="true">{picked ? 'Picked' : 'Pick'}</span>
        <span className="sr-only">Pick {name} for a chart</span>
      </button>
    </div>
  )
}

export interface ChainRowProps {
  row: StrikeView
  view: ChainView
  ceTick: TickDirection | null
  peTick: TickDirection | null
  /** The figures are not current: the socket is down or stale, or the strike is not followed. */
  grey: boolean
  /** Which side is in the money at the spot; null when the spot is not known. */
  itm: 'ce' | 'pe' | null
  /** The largest open interest among the rows shown. */
  maxOi: number
  onOpen: (strike: number, side: 'ce' | 'pe') => void
  /** Which sides of this strike are picked for a combination chart (N1.5). */
  pickedCe?: boolean
  pickedPe?: boolean
  /** The open positions on each side (N15.4): a held leg says so with a sign and a word. */
  heldCe?: readonly HeldMark[]
  heldPe?: readonly HeldMark[]
  /** A press on a side picks it, or lets it go (N1.5). Absent, a press is a tap. */
  onPick?: (strike: number, side: 'ce' | 'pe') => void
  /** Tapping the strike: its straddle (O8). Absent, the strike is plain text. */
  onStraddle?: (strike: number) => void
  /** Set by the tab: `rowSignature` of everything above. */
  signature: string
}

/**
 * One strike of the Chain tab (M11.1, O5): 64 dp, two lines, three columns. Line 1 is last price,
 * strike, last price; line 2 follows the view. A side is one button that opens the strike sheet,
 * and the strike is one that opens its straddle ("Straddle at 25,900"). Where sides can be picked
 * for a chart, each has a Pick button after it for a keyboard and a screen reader.
 * The at-the-money row carries the word, a side in the money a tint, a corner mark and the words
 * for a screen reader, a move an arrow and a sign, a held leg its signed quantity and LONG or
 * SHORT (N15.4): nothing is told by colour alone, and nothing flashes.
 */
export const ChainRow = memo(
  function ChainRow({
    row,
    view,
    ceTick,
    peTick,
    grey,
    itm,
    maxOi,
    onOpen,
    onStraddle,
    pickedCe = false,
    pickedPe = false,
    heldCe,
    heldPe,
    onPick,
  }: ChainRowProps) {
    const iv = [row.ce?.greeks?.iv, row.pe?.greeks?.iv].filter(
      (each): each is number => !!each && each > 0
    )
    const share = (leg: LegView | null) => (leg?.oi && maxOi > 0 ? leg.oi / maxOi : 0)
    return (
      <li
        data-strike={row.strike}
        data-atm={row.atm || undefined}
        data-wing={!row.live || undefined}
        className={cn(
          'grid grid-cols-[minmax(0,1fr)_5.25rem_minmax(0,1fr)] items-stretch border-b border-[color:var(--divider)] [contain:layout_style]',
          row.atm && 'rounded-md border-2 border-[color:var(--brand)]'
        )}
      >
        <Side
          leg={row.ce}
          side="ce"
          strike={row.strike}
          view={view}
          tick={ceTick}
          grey={grey}
          itm={itm === 'ce'}
          share={share(row.ce)}
          picked={pickedCe}
          held={heldCe}
          onOpen={onOpen}
          onPick={onPick}
        />
        {(() => {
          const centre = (
            <>
              <span className="text-[0.9375rem] leading-tight font-bold">
                {strikeWords(row.strike)}
              </span>
              {row.atm && (
                <span className="rounded bg-[color:var(--primary-tint)] px-1 text-[0.6875rem] leading-tight font-bold text-primary">
                  ATM
                </span>
              )}
              <span className={cn(SMALL, 'text-[color:var(--text-secondary)]')}>
                {view === 'oi' ? (
                  <>PCR {row.pcr === null ? dash : row.pcr.toFixed(2)}</>
                ) : (
                  <>
                    IV {iv.length ? (iv.reduce((a, b) => a + b, 0) / iv.length).toFixed(1) : dash}
                  </>
                )}
              </span>
              {!row.live && (
                <span className={cn(SMALL, 'inline-flex items-center gap-0.5', GREY)}>
                  <Clock aria-hidden="true" className="size-3" />
                  <span className="sr-only">not real-time</span>
                </span>
              )}
            </>
          )
          const box = 'flex flex-col items-center justify-center gap-0.5 px-1 text-center'
          return onStraddle && row.ce && row.pe ? (
            <button
              type="button"
              data-straddle-at={row.strike}
              aria-label={`Straddle at ${strikeWords(row.strike)}${row.atm ? ', at the money' : ''}`}
              onClick={() => onStraddle(row.strike)}
              className={cn(
                box,
                'min-h-16 outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset'
              )}
            >
              {centre}
            </button>
          ) : (
            <span className={box}>{centre}</span>
          )
        })()}
        <Side
          leg={row.pe}
          side="pe"
          strike={row.strike}
          view={view}
          tick={peTick}
          grey={grey}
          itm={itm === 'pe'}
          share={share(row.pe)}
          picked={pickedPe}
          held={heldPe}
          onOpen={onOpen}
          onPick={onPick}
        />
      </li>
    )
  },
  (before, after) =>
    before.signature === after.signature &&
    before.onOpen === after.onOpen &&
    before.onStraddle === after.onStraddle &&
    before.pickedCe === after.pickedCe &&
    before.pickedPe === after.pickedPe &&
    heldText(before.heldCe) === heldText(after.heldCe) &&
    heldText(before.heldPe) === heldText(after.heldPe) &&
    before.onPick === after.onPick
)
