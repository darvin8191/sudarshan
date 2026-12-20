/**
 * The legs picked on the Chain tab (M4.13, M11.7, N11.4): each a chip that says its side and lots
 * ("Buy 1 x 25,900 CE"), with "Chart together", "Payoff" and "Clear" beside them. A tap on a chip
 * opens a small sheet: Buy or Sell, one to five lots, Remove. The side is a word on the chip and
 * in the sheet; its colour only repeats it.
 *
 * The bar sticks below the app's header, never under it (v0.23.0 review H3): the chips are where
 * a leg's side and lots are read before Payoff and Trade the legs. It is kept short (review M2):
 * the chips two to a row, their words wrapping inside them, the three actions in one row, and
 * every target 48 px tall whatever the text size.
 *
 * Below 360 px with Larger text it folds to one line (v0.24.0 phone review L6: the bar, the
 * chain's own and the app bar left 3 rows of a 320 x 640 screen): how many legs are picked, and
 * Chart, Payoff and Clear. A tap on the count shows the chips under that line, another folds them
 * away. Every other size draws the bar as before.
 *
 * Nothing here orders anything: the chips only say what the chart and the payoff are drawn for.
 */
import { ChevronDown, ChevronUp, Minus, Plus } from 'lucide-react'
import { useEffect, useId, useRef, useState, useSyncExternalStore } from 'react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import { type ComboLeg, MIN_LEGS } from '@/sudarshan/chart/combination'
import { formatAmount } from '@/sudarshan/dashboard/format'
import { useTextSize } from '@/sudarshan/displaySize'
import { useHeaderHeight } from '@/sudarshan/layout/headerHeight'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { legWords, MAX_LOTS, type Pick, payoffPath } from './payoff'
import { useSheets } from './sheets'

/**
 * The narrow screen theme.css pairs with Larger text: under 360 px, read against the browser's own
 * 16 px, so the text size does not move it.
 */
export const NARROW_QUERY = '(width < 22.5rem)'

function narrowList(): MediaQueryList | null {
  try {
    return typeof window.matchMedia === 'function' ? window.matchMedia(NARROW_QUERY) : null
  } catch {
    return null
  }
}

function onNarrowChange(change: () => void): () => void {
  const list = narrowList()
  list?.addEventListener?.('change', change)
  return () => list?.removeEventListener?.('change', change)
}

/** Below 360 px with Larger text: the bar folds. A browser that cannot say keeps it whole. */
export function useFoldedBar(): boolean {
  const text = useTextSize()
  const narrow = useSyncExternalStore(
    onNarrowChange,
    () => narrowList()?.matches === true,
    () => false
  )
  return narrow && text === 'large'
}

const BUTTON =
  'inline-flex min-h-12 min-w-12 items-center justify-center rounded-[0.875rem] px-3 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring'
/** In the bar: 48 px whatever the text size, and the words may wrap inside. */
const IN_BAR =
  'inline-flex min-h-[48px] min-w-12 items-center justify-center rounded-[0.875rem] px-2 text-center text-sm leading-tight font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring'
const SIDE_INK = { 1: 'text-[color:var(--buy-solid)]', [-1]: 'text-[color:var(--sell-solid)]' }

const keyOf = (pick: Pick) => `${pick.exchange}:${pick.symbol}`

export function PickBar({
  picks,
  lotOf,
  onChange,
  onCombine,
}: {
  picks: readonly Pick[]
  /** A picked contract's lot size, for the sheet's "1 lot = 65"; null when not known. */
  lotOf: (pick: Pick) => number | null
  onChange: (next: Pick[]) => void
  /** The legs on one chart, with their sides and lots as ratios. Absent, no such button. */
  onCombine?: (legs: ComboLeg[]) => void
}) {
  // The sheet is a history entry (Back closes it), and the picks live in the address: what is
  // set in the sheet is held here and written once the sheet has closed, however it closed, so
  // the entry the phone goes back to is the one that takes the change.
  const sheets = useSheets()
  const openKey = sheets.sheet?.sheet === 'pick' ? sheets.sheet.key : null
  const [draft, setDraft] = useState<{ key: string; pick: Pick; remove: boolean } | null>(null)
  const found = picks.find((each) => keyOf(each) === openKey) ?? null
  const open = found === null ? null : draft?.key === openKey ? draft.pick : found
  const edit = (change: Partial<Pick>, remove = false) =>
    open && openKey && setDraft({ key: openKey, pick: { ...open, ...change }, remove })
  const latest = useRef({ picks, onChange, draft })
  latest.current = { picks, onChange, draft }
  const was = useRef<string | null>(null)
  useEffect(() => {
    const before = was.current
    was.current = openKey
    if (before === null || openKey !== null) return
    const { picks: now, onChange: write, draft: set } = latest.current
    setDraft(null)
    if (set === null || set.key !== before) return
    write(
      set.remove
        ? now.filter((each) => keyOf(each) !== before)
        : now.map((each) => (keyOf(each) === before ? set.pick : each))
    )
  }, [openKey])
  const lot = open ? lotOf(open) : null
  const under = useHeaderHeight()
  // L6: folded below 360 px with Larger text, until the count is tapped; a tap folds it again.
  const fold = useFoldedBar()
  const [chipsShown, setChipsShown] = useState(false)
  const folded = fold && !chipsShown
  const chipsId = useId()
  const together = onCombine !== undefined && picks.length >= MIN_LEGS
  const chips = (
    <ul id={chipsId} aria-label="Picked legs" hidden={folded} className="grid grid-cols-2 gap-1">
      {picks.map((each) => (
        <li key={keyOf(each)} className="min-w-0">
          <button
            type="button"
            data-pick-chip={each.symbol}
            aria-haspopup="dialog"
            onClick={() => sheets.open({ sheet: 'pick', key: keyOf(each) })}
            className={cn(
              IN_BAR,
              'w-full flex-wrap gap-x-1 border border-input bg-card font-bold hover:bg-accent'
            )}
          >
            <span className="whitespace-nowrap">
              <span className={SIDE_INK[each.side]}>{each.side === 1 ? 'Buy' : 'Sell'}</span>{' '}
              {legWords(each).split(' ').slice(1, 3).join(' ')}
            </span>{' '}
            <span className="whitespace-nowrap">
              {legWords(each).split(' ').slice(3).join(' ')}
            </span>
            <span className="sr-only">, change side or lots</span>
          </button>
        </li>
      ))}
    </ul>
  )
  const actions = (
    <div className="flex items-stretch gap-1">
      {fold && (
        <button
          type="button"
          aria-expanded={!folded}
          aria-controls={chipsId}
          onClick={() => setChipsShown((shown) => !shown)}
          className={cn(
            IN_BAR,
            'shrink-0 gap-1 border border-input bg-card px-1.5 font-bold whitespace-nowrap hover:bg-accent'
          )}
        >
          {folded ? (
            <ChevronDown aria-hidden="true" className="size-4 shrink-0" />
          ) : (
            <ChevronUp aria-hidden="true" className="size-4 shrink-0" />
          )}
          {picks.length} {picks.length === 1 ? 'leg' : 'legs'}{' '}
          <span className="sr-only">picked</span>
        </button>
      )}
      {together && (
        <button
          type="button"
          onClick={() =>
            onCombine(
              picks.map((each) => ({
                exchange: each.exchange,
                symbol: each.symbol,
                side: each.side,
                ratio: each.lots,
              }))
            )
          }
          className={cn(
            IN_BAR,
            'min-w-0 flex-1 bg-primary text-primary-foreground',
            fold && 'px-1.5'
          )}
        >
          {fold ? (
            <>
              Chart <span className="sr-only">together</span>
            </>
          ) : (
            'Chart together'
          )}
        </button>
      )}
      <Link
        to={payoffPath({ picks })}
        className={cn(
          IN_BAR,
          'flex-1',
          fold && 'px-1.5',
          together
            ? 'border border-input bg-card text-primary hover:bg-accent'
            : 'bg-primary text-primary-foreground'
        )}
      >
        Payoff
      </Link>
      <button
        type="button"
        onClick={() => onChange([])}
        className={cn(IN_BAR, 'text-primary hover:bg-accent', fold && 'px-1.5')}
      >
        Clear
      </button>
    </div>
  )
  return (
    <div
      data-picked-bar="true"
      data-folded={folded || undefined}
      style={{ top: under }}
      className={cn(
        'sticky z-10 flex flex-col gap-1 rounded-[0.875rem] border bg-card px-2 shadow-[var(--shadow-card)]',
        fold ? 'py-0.5' : 'py-1'
      )}
    >
      {/* Folded, the line comes first and the chips under it, so the count stays under the
          finger that tapped it; whole, the chips come first, as they always have. */}
      {fold ? actions : chips}
      {fold ? chips : actions}
      <BottomSheet
        open={open !== null}
        onOpenChange={(shown) => {
          if (!shown) sheets.close()
        }}
        title={open ? legWords(open).split(' x ')[1] : ''}
        description="Picked leg: its side and lots, for the chart and the payoff"
      >
        {open && (
          <div className="flex flex-col gap-3">
            <fieldset className="grid grid-cols-2 gap-1 rounded-[0.875rem] bg-[color:var(--surface-2)] p-1">
              <legend className="sr-only">Side</legend>
              {([1, -1] as const).map((side) => (
                <button
                  key={side}
                  type="button"
                  aria-pressed={open.side === side}
                  onClick={() => edit({ side })}
                  className={cn(
                    BUTTON,
                    open.side === side
                      ? cn(
                          'font-bold text-white underline underline-offset-4',
                          side === 1
                            ? 'bg-[color:var(--buy-solid)]'
                            : 'bg-[color:var(--sell-solid)]'
                        )
                      : 'text-[color:var(--text-secondary)]'
                  )}
                >
                  {side === 1 ? 'Buy' : 'Sell'}
                </button>
              ))}
            </fieldset>
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm font-semibold">
                Lots
                {lot !== null && (
                  <span className="block text-xs font-medium text-[color:var(--text-tertiary)]">
                    1 lot = {formatAmount(lot, 0)}
                  </span>
                )}
              </span>
              <span className="flex items-center gap-1">
                <button
                  type="button"
                  aria-label="One lot fewer"
                  disabled={open.lots <= 1}
                  onClick={() => edit({ lots: open.lots - 1 })}
                  className={cn(BUTTON, 'border border-input disabled:opacity-45')}
                >
                  <Minus aria-hidden="true" className="size-5" />
                </button>
                <output
                  aria-label="Lots"
                  className="min-w-10 text-center text-lg font-bold tabular-nums"
                >
                  {open.lots}
                </output>
                <button
                  type="button"
                  aria-label="One lot more"
                  disabled={open.lots >= MAX_LOTS}
                  onClick={() => edit({ lots: open.lots + 1 })}
                  className={cn(BUTTON, 'border border-input disabled:opacity-45')}
                >
                  <Plus aria-hidden="true" className="size-5" />
                </button>
              </span>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => {
                  edit({}, true)
                  sheets.close()
                }}
                className={cn(BUTTON, 'flex-1 border border-input hover:bg-accent')}
              >
                Remove
              </button>
              <button
                type="button"
                onClick={sheets.close}
                className={cn(BUTTON, 'flex-1 bg-primary text-primary-foreground')}
              >
                Done
              </button>
            </div>
          </div>
        )}
      </BottomSheet>
    </div>
  )
}
