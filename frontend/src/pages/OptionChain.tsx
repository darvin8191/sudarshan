<<<<<<< ours
import { Check, ChevronsUpDown, RefreshCw, TrendingUp } from 'lucide-react'
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Navigate, useLocation, useSearchParams } from 'react-router' // SUDARSHAN M8.2, M11.1
||||||| base
import { Check, ChevronsUpDown, RefreshCw, TrendingUp, Wifi, WifiOff } from 'lucide-react'
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
=======
import { Check, ChevronDown, CircleAlert, Ellipsis, RefreshCw, Wifi, WifiOff } from 'lucide-react'
import { type CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from 'react'
>>>>>>> theirs
import { oiProfileApi } from '@/api/oi-profile'
import {
  BarSettingsDropdown,
  ColumnConfigDropdown,
  ColumnReorderPanel,
  columnAlignClass,
  formatInLakhs,
  formatPrice,
  OptionChainRow,
  OptionChainSkeletonRow,
  type PlaceOrderParams,
  phoneColumns,
  ViewModeToggle,
  widestChainValue,
} from '@/components/option-chain'
import {
  TOOL_COMBOBOX,
  TOOL_COMBOBOX_VALUE,
  TOOL_PRIMARY,
  TOOL_SELECT,
  ToolControlBand,
} from '@/components/options-a/ToolControls'
import { ToolFigure, ToolFigureSkeleton, ToolFigureStrip } from '@/components/options-a/ToolFigures'
import { PlaceOrderDialog } from '@/components/trading'
import { Button } from '@/components/ui/button'
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Segmented } from '@/components/ui/segmented'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from '@/components/ui/sheet'
import { Table, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useOptionChainLive } from '@/hooks/useOptionChainLive'
import { useOptionChainPreferences } from '@/hooks/useOptionChainPreferences'
import { useSupportedExchanges } from '@/hooks/useSupportedExchanges'
import { putCallRatio } from '@/lib/putCallRatio'
import { serverSentence } from '@/lib/serverSentence'
import { formatRatio } from '@/lib/trading/format'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
<<<<<<< ours
// SUDARSHAN: the status line and the legs' tick direction (src/sudarshan/books).
import { useBookFeed } from '@/sudarshan/books/feed'
import { useMarketCalendar } from '@/sudarshan/books/market'
import type { TickDirection } from '@/sudarshan/books/prices'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
// SUDARSHAN M11.1 (v0.25.0): on a phone the phone's chain opens instead of this table.
import { useNoHover } from '@/sudarshan/chart/usePhoneLayout'
import { phoneChainPath, phoneWidthNow, WIDE_ON_PURPOSE } from '@/sudarshan/options/phoneChain'
import { WideStrikeSheet } from '@/sudarshan/options/WideStrikeSheet'
// SUDARSHAN M8.2 (v0.25.0): the one ticket rule, and the positions it reads for what is held.
import { heldTicket } from '@/sudarshan/ticket/held'
import type { Product } from '@/sudarshan/ticket/productPref'
import { useHeldTickets } from '@/sudarshan/ticket/useHeldTickets'
import type { BarDataSource, BarStyle, ColumnKey, OptionStrike } from '@/types/option-chain'
||||||| base
import type { BarDataSource, BarStyle, ColumnKey, OptionStrike } from '@/types/option-chain'
=======
import type { BarDataSource, BarStyle, OptionStrike } from '@/types/option-chain'
>>>>>>> theirs
import { COLUMN_DEFINITIONS } from '@/types/option-chain'
import { showToast } from '@/utils/toast'

// FNO_EXCHANGES and DEFAULT_UNDERLYINGS are now provided by useSupportedExchanges() hook

// SUDARSHAN M8.2: the underlying a link names (/optionchain?exchange=NFO&underlying=NIFTY).
// v0.25.0 (phone review 2, L1): or the exchange alone, on its default underlying (the phone
// chain's "MCX options" link: /optionchain?exchange=MCX&wide=1); it opened on NFO NIFTY.
function linkedChain(
  params: URLSearchParams
): { exchange: string; underlying: string | null } | null {
  const exchange = params.get('exchange')?.trim().toUpperCase()
  const underlying = params.get('underlying')?.trim().toUpperCase() || null
  return exchange ? { exchange, underlying } : null
}

/**
 * SUDARSHAN M11.1 (v0.25.0): the least a column of the table takes below 80rem, in rem: room
 * for a four-figure price with its tick arrow ("1234.50"), the widest figure a column shows.
 */
const PHONE_COLUMN_REM = 5

const STRIKE_COUNTS = [
  { value: 5, label: '5 strikes' },
  { value: 10, label: '10 strikes' },
  { value: 15, label: '15 strikes' },
  { value: 20, label: '20 strikes' },
  { value: 25, label: '25 strikes' },
]

<<<<<<< ours
// Format number in lakhs (divide by 100000)
function formatInLakhs(num: number | undefined | null): string {
  if (num === undefined || num === null || num === 0) return '0'
  const lakhs = num / 100000
  if (lakhs >= 100) {
    return `${lakhs.toFixed(0)}L`
  } else if (lakhs >= 10) {
    return `${lakhs.toFixed(1)}L`
  } else if (lakhs >= 1) {
    return `${lakhs.toFixed(2)}L`
  } else {
    // Less than 1 lakh, show in thousands
    const thousands = num / 1000
    if (thousands >= 1) {
      return `${thousands.toFixed(1)}K`
    }
    return num.toLocaleString()
  }
}

function formatPrice(num: number | undefined | null): string {
  if (num === undefined || num === null) return '0.00'
  return num.toFixed(2)
}

/**
 * Format a Greek, rendering a dash when it is not computable for that leg.
 *
 * A missing Greek is genuinely absent (no quote, expired chain, or an
 * unconvergeable price) and must not be shown as 0.00, which a trader would
 * read as a real value.
 */
function formatGreek(num: number | undefined | null, decimals: number): string {
  if (num === undefined || num === null || !Number.isFinite(num)) return '-'
  return num.toFixed(decimals)
}

/** Dim the placeholder dash so absent Greeks recede instead of reading as data. */
function greekMutedClass(num: number | undefined | null): string {
  return num === undefined || num === null || !Number.isFinite(num)
    ? 'text-muted-foreground/50'
    : ''
}

// SUDARSHAN T3a (M1.18): the chain's colours from the D look's tokens. A bid
// is where buyers stand and an ask where sellers do, as the app's depth sheets
// colour them; the column headings name each.
const BID_TEXT = 'text-[color:var(--buy-solid)]'
const ASK_TEXT = 'text-[color:var(--sell-solid)]'
const QUICK_ORDER = 'px-1.5 py-0.5 text-[10px] font-bold rounded text-white hover:opacity-90'
const QUICK_BUY = cn(QUICK_ORDER, 'bg-[color:var(--buy-solid)]')
const QUICK_SELL = cn(QUICK_ORDER, 'bg-[color:var(--sell-solid)]')

type SpreadLook = { className: string; word: string } | null

/** How wide a quoted spread is, in a colour and a word; nothing for a leg with no bid or no ask. */
function spreadLook(quoted: boolean, spread: number): SpreadLook {
  if (!quoted) return null
  if (spread <= 1) return { className: 'text-[color:var(--up)]', word: 'tight' }
  if (spread <= 2) return { className: 'text-[color:var(--warning-text)]', word: 'fair' }
  return { className: 'text-[color:var(--down)]', word: 'wide' }
}

/** A spread, its width told by the word as well as the colour. */
function SpreadCell({
  className,
  spread,
  look,
}: {
  className: string
  spread: number
  look: SpreadLook
}) {
  return (
    <span
      className={cn(className, look?.className)}
      title={look ? `Spread ${look.word}` : undefined}
    >
      {formatPrice(spread)}
      {look && <span className="sr-only"> {look.word}</span>}
    </span>
  )
}

||||||| base
// Format number in lakhs (divide by 100000)
function formatInLakhs(num: number | undefined | null): string {
  if (num === undefined || num === null || num === 0) return '0'
  const lakhs = num / 100000
  if (lakhs >= 100) {
    return `${lakhs.toFixed(0)}L`
  } else if (lakhs >= 10) {
    return `${lakhs.toFixed(1)}L`
  } else if (lakhs >= 1) {
    return `${lakhs.toFixed(2)}L`
  } else {
    // Less than 1 lakh, show in thousands
    const thousands = num / 1000
    if (thousands >= 1) {
      return `${thousands.toFixed(1)}K`
    }
    return num.toLocaleString()
  }
}

function formatPrice(num: number | undefined | null): string {
  if (num === undefined || num === null) return '0.00'
  return num.toFixed(2)
}

/**
 * Format a Greek, rendering a dash when it is not computable for that leg.
 *
 * A missing Greek is genuinely absent (no quote, expired chain, or an
 * unconvergeable price) and must not be shown as 0.00, which a trader would
 * read as a real value.
 */
function formatGreek(num: number | undefined | null, decimals: number): string {
  if (num === undefined || num === null || !Number.isFinite(num)) return '-'
  return num.toFixed(decimals)
}

/** Dim the placeholder dash so absent Greeks recede instead of reading as data. */
function greekMutedClass(num: number | undefined | null): string {
  return num === undefined || num === null || !Number.isFinite(num)
    ? 'text-muted-foreground/50'
    : ''
}

=======
>>>>>>> theirs
function convertExpiryForAPI(expiry: string): string {
  if (!expiry) return ''
  const parts = expiry.split('-')
  if (parts.length === 3) {
    return `${parts[0]}${parts[1].toUpperCase()}${parts[2].slice(-2)}`
  }
  return expiry.replace(/-/g, '').toUpperCase()
}

function calculatePCR(chain: OptionStrike[]): number | null {
  let totalCeOi = 0
  let totalPeOi = 0

  chain.forEach((strike) => {
    if (strike.ce?.oi) totalCeOi += strike.ce.oi
    if (strike.pe?.oi) totalPeOi += strike.pe?.oi ?? 0
  })

  return putCallRatio(totalPeOi, totalCeOi)
}

function calculateTotals(chain: OptionStrike[]): {
  ceVolume: number
  peVolume: number
  ceOi: number
  peOi: number
} {
  let ceVolume = 0
  let peVolume = 0
  let ceOi = 0
  let peOi = 0

  chain.forEach((strike) => {
    if (strike.ce) {
      ceVolume += strike.ce.volume ?? 0
      ceOi += strike.ce.oi ?? 0
    }
    if (strike.pe) {
      peVolume += strike.pe.volume ?? 0
      peOi += strike.pe.oi ?? 0
    }
  })

  return { ceVolume, peVolume, ceOi, peOi }
}

/**
 * The rows drawn while the chain loads: as many strikes either side of the
 * ATM strike as the trader asked for, each placed against it.
 */
function skeletonStrikes(count: number): { offset: number; place: 'below' | 'atm' | 'above' }[] {
  return Array.from({ length: count * 2 + 1 }, (_, i) => {
    const offset = i - count
    return { offset, place: offset < 0 ? 'below' : offset === 0 ? 'atm' : 'above' }
  })
}

function getMaxValue(chain: OptionStrike[], dataSource: BarDataSource): number {
  let maxVal = 0
  chain.forEach((strike) => {
    const ceVal = dataSource === 'oi' ? strike.ce?.oi : strike.ce?.volume
    const peVal = dataSource === 'oi' ? strike.pe?.oi : strike.pe?.volume
    if (ceVal && ceVal > maxVal) maxVal = ceVal
    if (peVal && peVal > maxVal) maxVal = peVal
  })
  return maxVal || 1
}

<<<<<<< ours
interface PlaceOrderParams {
  symbol: string
  exchange: string
  action: 'BUY' | 'SELL'
  lotSize: number
  tickSize: number
}

interface OptionChainRowProps {
  strike: OptionStrike
  previousStrike: OptionStrike | undefined
  maxBarValue: number
  visibleCeColumns: ColumnKey[]
  visiblePeColumns: ColumnKey[]
  barDataSource: BarDataSource
  barStyle: BarStyle
  optionExchange: string
  onPlaceOrder: (params: PlaceOrderParams) => void
  /** SUDARSHAN: which way each leg's last tick moved, and whether the chain's ticks are stale. */
  ceTick?: TickDirection | null
  peTick?: TickDirection | null
  stale?: boolean
  /**
   * SUDARSHAN (v0.25.0 phone review L5): on a screen with no hover, the row's tap opens the
   * strike's sheet (`WideStrikeSheet`) and the hover-only B and S are not drawn.
   */
  onTap?: (strike: number) => void
}

// Memoized row component to prevent unnecessary re-renders
const OptionChainRow = React.memo(function OptionChainRow({
  strike,
  maxBarValue,
  visibleCeColumns,
  visiblePeColumns,
  barDataSource,
  barStyle,
  optionExchange,
  onPlaceOrder,
  ceTick = null,
  peTick = null,
  stale = false,
  onTap,
}: OptionChainRowProps) {
  const ce = strike.ce
  const pe = strike.pe
  const label = ce?.label ?? pe?.label ?? ''
  const isATM = label === 'ATM'

  // For CE: OTM means strike > ATM (label starts with OTM)
  // For PE: OTM means strike < ATM (which is ITM for CE)
  const isCeOTM = label.startsWith('OTM')
  const isPeOTM = label.startsWith('ITM')

  // SUDARSHAN: the LTP shows its last tick's direction in the up and down
  // tokens with a triangle, as a broker app does, instead of a background
  // flash (minimal motion); greyed, triangle kept, when the ticks are stale.
  const ceFlashClass = stale ? 'text-muted-foreground' : ceTick ? TREND_TEXT[ceTick] : ''
  const peFlashClass = stale ? 'text-muted-foreground' : peTick ? TREND_TEXT[peTick] : ''

  const ceQuoted = !!ce && ce.bid > 0 && ce.ask > 0
  const peQuoted = !!pe && pe.bid > 0 && pe.ask > 0
  const ceSpread = ceQuoted && ce ? ce.ask - ce.bid : 0
  const peSpread = peQuoted && pe ? pe.ask - pe.bid : 0
  const ceSpreadLook = spreadLook(ceQuoted, ceSpread)
  const peSpreadLook = spreadLook(peQuoted, peSpread)

  // Bar values based on data source
  const ceBarValue = barDataSource === 'oi' ? ce?.oi : ce?.volume
  const peBarValue = barDataSource === 'oi' ? pe?.oi : pe?.volume
  const ceBarPercent = ceBarValue ? Math.min((ceBarValue / maxBarValue) * 100, 100) : 0
  const peBarPercent = peBarValue ? Math.min((peBarValue / maxBarValue) * 100, 100) : 0

  // Bar styles. SUDARSHAN T3a (M1.18): calls in the up token, puts in the down
  // token; which side a bar is on says which it is.
  const ceBarClass =
    barStyle === 'gradient'
      ? 'bg-gradient-to-r from-[color:var(--up)]/25 to-transparent'
      : 'bg-[color:var(--up)]/20'
  const peBarClass =
    barStyle === 'gradient'
      ? 'bg-gradient-to-l from-[color:var(--down)]/25 to-transparent'
      : 'bg-[color:var(--down)]/20'

  // Use tabular-nums for consistent number widths to prevent layout shifts
  const numClass = 'font-mono tabular-nums text-xs'

  const getCeColumnValue = (key: ColumnKey) => {
    switch (key) {
      case 'ce_oi':
        return <span className={numClass}>{formatInLakhs(ce?.oi)}</span>
      case 'ce_volume':
        return <span className={numClass}>{formatInLakhs(ce?.volume)}</span>
      case 'ce_bid_qty':
        return <span className={numClass}>{ce?.bid_qty ?? 0}</span>
      case 'ce_bid':
        return <span className={cn(numClass, BID_TEXT)}>{formatPrice(ce?.bid)}</span>
      case 'ce_ltp':
        return (
          <span
            className={cn(numClass, 'inline-flex items-center gap-0.5 font-semibold', ceFlashClass)}
            data-tick={ceTick ?? undefined}
          >
            {ceTick && <TrendArrow direction={ceTick} className="size-2" />}
            {formatPrice(ce?.ltp)}
          </span>
        )
      case 'ce_ask':
        return <span className={cn(numClass, ASK_TEXT)}>{formatPrice(ce?.ask)}</span>
      case 'ce_ask_qty':
        return <span className={numClass}>{ce?.ask_qty ?? 0}</span>
      case 'ce_spread':
        return <SpreadCell className={numClass} spread={ceSpread} look={ceSpreadLook} />
      case 'ce_iv':
        return (
          <span className={cn(numClass, 'font-semibold', greekMutedClass(ce?.implied_volatility))}>
            {formatGreek(ce?.implied_volatility, 2)}
          </span>
        )
      case 'ce_delta':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.delta))}>
            {formatGreek(ce?.delta, 4)}
          </span>
        )
      case 'ce_gamma':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.gamma))}>
            {formatGreek(ce?.gamma, 4)}
          </span>
        )
      case 'ce_theta':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.theta))}>
            {formatGreek(ce?.theta, 2)}
          </span>
        )
      case 'ce_vega':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.vega))}>
            {formatGreek(ce?.vega, 2)}
          </span>
        )
      default:
        return null
    }
  }

  const getPeColumnValue = (key: ColumnKey) => {
    switch (key) {
      case 'pe_oi':
        return <span className={numClass}>{formatInLakhs(pe?.oi)}</span>
      case 'pe_volume':
        return <span className={numClass}>{formatInLakhs(pe?.volume)}</span>
      case 'pe_bid_qty':
        return <span className={numClass}>{pe?.bid_qty ?? 0}</span>
      case 'pe_bid':
        return <span className={cn(numClass, BID_TEXT)}>{formatPrice(pe?.bid)}</span>
      case 'pe_ltp':
        return (
          <span
            className={cn(numClass, 'inline-flex items-center gap-0.5 font-semibold', peFlashClass)}
            data-tick={peTick ?? undefined}
          >
            {peTick && <TrendArrow direction={peTick} className="size-2" />}
            {formatPrice(pe?.ltp)}
          </span>
        )
      case 'pe_ask':
        return <span className={cn(numClass, ASK_TEXT)}>{formatPrice(pe?.ask)}</span>
      case 'pe_ask_qty':
        return <span className={numClass}>{pe?.ask_qty ?? 0}</span>
      case 'pe_spread':
        return <SpreadCell className={numClass} spread={peSpread} look={peSpreadLook} />
      case 'pe_iv':
        return (
          <span className={cn(numClass, 'font-semibold', greekMutedClass(pe?.implied_volatility))}>
            {formatGreek(pe?.implied_volatility, 2)}
          </span>
        )
      case 'pe_delta':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.delta))}>
            {formatGreek(pe?.delta, 4)}
          </span>
        )
      case 'pe_gamma':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.gamma))}>
            {formatGreek(pe?.gamma, 4)}
          </span>
        )
      case 'pe_theta':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.theta))}>
            {formatGreek(pe?.theta, 2)}
          </span>
        )
      case 'pe_vega':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.vega))}>
            {formatGreek(pe?.vega, 2)}
          </span>
        )
      default:
        return null
    }
  }

  return (
    <TableRow
      className={cn(
        'hover:bg-muted/50 relative group'
        // No background for ATM and ITM, only OTM gets background
        // CE OTM = strikes above ATM
        // PE OTM = strikes below ATM (which is CE ITM)
      )}
      data-strike={strike.strike}
      data-label={label}
      onClick={onTap ? () => onTap(strike.strike) : undefined}
    >
      {/* CE cells */}
      {visibleCeColumns.length > 0 && (
        <TableCell
          className={cn(
            'p-0 relative',
            // OTM Call options get background (strikes above ATM)
            isCeOTM && !isATM && 'bg-amber-500/5'
          )}
        >
          {/* CE bar - spans the entire CE section */}
          <div
            className={cn(
              'absolute left-0 top-0 bottom-0 pointer-events-none z-0 transition-all duration-300',
              ceBarClass
            )}
            style={{ width: `${ceBarPercent}%` }}
          />
          {/* CE Buy/Sell buttons - appear on hover (positioned near strike) */}
          {ce && !onTap && (
            <div
              className={cn(
                'absolute right-1 top-1/2 -translate-y-1/2 z-20',
                'flex gap-0.5',
                'opacity-0 group-hover:opacity-100 transition-opacity'
              )}
            >
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: ce.symbol,
                    exchange: optionExchange,
                    action: 'BUY',
                    lotSize: ce.lotsize ?? 1,
                    tickSize: ce.tick_size ?? 0.05,
                  })
                }}
                aria-label={`Buy ${ce.symbol}`}
                className={QUICK_BUY}
              >
                B
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: ce.symbol,
                    exchange: optionExchange,
                    action: 'SELL',
                    lotSize: ce.lotsize ?? 1,
                    tickSize: ce.tick_size ?? 0.05,
                  })
                }}
                aria-label={`Sell ${ce.symbol}`}
                className={QUICK_SELL}
              >
                S
              </button>
            </div>
          )}
          <div className="relative z-10 flex">
            {visibleCeColumns.map((key) => {
              const colDef = COLUMN_DEFINITIONS.find((c) => c.key === key)
              return (
                <div
                  key={key}
                  className={cn(
                    'flex-1 px-2 py-1.5 min-w-0',
                    colDef?.align === 'right' && 'text-right',
                    colDef?.align === 'center' && 'text-center',
                    colDef?.align === 'left' && 'text-left'
                  )}
                >
                  {getCeColumnValue(key)}
                </div>
              )
            })}
          </div>
        </TableCell>
      )}

      {/* Strike cell - center column */}
      <TableCell
        className={cn(
          'text-center font-bold px-2 py-1.5 text-sm w-20 min-w-20',
          isATM ? 'bg-primary/15' : 'bg-muted/30'
        )}
      >
        {onTap ? (
          // The row's tap, named for a screen reader and reachable by keyboard: 48 dp tall.
          <button
            type="button"
            aria-label={`Buy or sell at the ${strike.strike} strike`}
            className="min-h-12 w-full font-bold outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {strike.strike}
          </button>
        ) : (
          strike.strike
        )}
      </TableCell>

      {/* PE cells */}
      {visiblePeColumns.length > 0 && (
        <TableCell
          className={cn(
            'p-0 relative',
            // OTM Put options get background (strikes below ATM, which is ITM for CE)
            isPeOTM && !isATM && 'bg-amber-500/5'
          )}
        >
          {/* PE bar - spans the entire PE section from right */}
          <div
            className={cn(
              'absolute right-0 top-0 bottom-0 pointer-events-none z-0 transition-all duration-300',
              peBarClass
            )}
            style={{ width: `${peBarPercent}%` }}
          />
          {/* PE Buy/Sell buttons - appear on hover (positioned near strike) */}
          {pe && !onTap && (
            <div
              className={cn(
                'absolute left-1 top-1/2 -translate-y-1/2 z-20',
                'flex gap-0.5',
                'opacity-0 group-hover:opacity-100 transition-opacity'
              )}
            >
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: pe.symbol,
                    exchange: optionExchange,
                    action: 'BUY',
                    lotSize: pe.lotsize ?? 1,
                    tickSize: pe.tick_size ?? 0.05,
                  })
                }}
                aria-label={`Buy ${pe.symbol}`}
                className={QUICK_BUY}
              >
                B
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: pe.symbol,
                    exchange: optionExchange,
                    action: 'SELL',
                    lotSize: pe.lotsize ?? 1,
                    tickSize: pe.tick_size ?? 0.05,
                  })
                }}
                aria-label={`Sell ${pe.symbol}`}
                className={QUICK_SELL}
              >
                S
              </button>
            </div>
          )}
          <div className="relative z-10 flex">
            {visiblePeColumns.map((key) => {
              const colDef = COLUMN_DEFINITIONS.find((c) => c.key === key)
              return (
                <div
                  key={key}
                  className={cn(
                    'flex-1 px-2 py-1.5 min-w-0',
                    colDef?.align === 'right' && 'text-right',
                    colDef?.align === 'center' && 'text-center',
                    colDef?.align === 'left' && 'text-left'
                  )}
                >
                  {getPeColumnValue(key)}
                </div>
              )
            })}
          </div>
        </TableCell>
      )}
    </TableRow>
  )
})

/**
 * SUDARSHAN M11.1 (v0.25.0, the owner's ask of 15 Dec): on a phone-width screen the phone's chain
 * opens instead (`/options`), on the underlying a link names, unless this table was asked for on
 * purpose (`sudarshan/options/phoneChain.ts`). Decided once, as the page opens: the page takes
 * its link out of the address once read, and that must not send it to the phone chain after all.
 */
||||||| base
interface PlaceOrderParams {
  symbol: string
  exchange: string
  action: 'BUY' | 'SELL'
  lotSize: number
  tickSize: number
}

interface OptionChainRowProps {
  strike: OptionStrike
  previousStrike: OptionStrike | undefined
  maxBarValue: number
  visibleCeColumns: ColumnKey[]
  visiblePeColumns: ColumnKey[]
  barDataSource: BarDataSource
  barStyle: BarStyle
  optionExchange: string
  onPlaceOrder: (params: PlaceOrderParams) => void
}

// Memoized row component to prevent unnecessary re-renders
const OptionChainRow = React.memo(function OptionChainRow({
  strike,
  previousStrike,
  maxBarValue,
  visibleCeColumns,
  visiblePeColumns,
  barDataSource,
  barStyle,
  optionExchange,
  onPlaceOrder,
}: OptionChainRowProps) {
  const ce = strike.ce
  const pe = strike.pe
  const label = ce?.label ?? pe?.label ?? ''
  const isATM = label === 'ATM'

  // For CE: OTM means strike > ATM (label starts with OTM)
  // For PE: OTM means strike < ATM (which is ITM for CE)
  const isCeOTM = label.startsWith('OTM')
  const isPeOTM = label.startsWith('ITM')

  // Flash animation for LTP changes
  const ceLtpChanged = previousStrike?.ce?.ltp !== undefined && previousStrike.ce.ltp !== ce?.ltp
  const peLtpChanged = previousStrike?.pe?.ltp !== undefined && previousStrike.pe.ltp !== pe?.ltp

  const ceFlashClass = ceLtpChanged
    ? ce && previousStrike?.ce && ce.ltp > previousStrike.ce.ltp
      ? 'bg-green-500/30'
      : 'bg-red-500/30'
    : ''
  const peFlashClass = peLtpChanged
    ? pe && previousStrike?.pe && pe.ltp > previousStrike.pe.ltp
      ? 'bg-green-500/30'
      : 'bg-red-500/30'
    : ''

  const ceSpread = ce && ce.bid > 0 && ce.ask > 0 ? ce.ask - ce.bid : 0
  const peSpread = pe && pe.bid > 0 && pe.ask > 0 ? pe.ask - pe.bid : 0

  const ceSpreadClass =
    ceSpread <= 1 ? 'text-green-500' : ceSpread <= 2 ? 'text-yellow-500' : 'text-red-500'
  const peSpreadClass =
    peSpread <= 1 ? 'text-green-500' : peSpread <= 2 ? 'text-yellow-500' : 'text-red-500'

  // Bar values based on data source
  const ceBarValue = barDataSource === 'oi' ? ce?.oi : ce?.volume
  const peBarValue = barDataSource === 'oi' ? pe?.oi : pe?.volume
  const ceBarPercent = ceBarValue ? Math.min((ceBarValue / maxBarValue) * 100, 100) : 0
  const peBarPercent = peBarValue ? Math.min((peBarValue / maxBarValue) * 100, 100) : 0

  // Bar styles
  const ceBarClass =
    barStyle === 'gradient'
      ? 'bg-gradient-to-r from-green-500/25 to-transparent'
      : 'bg-green-500/20'
  const peBarClass =
    barStyle === 'gradient' ? 'bg-gradient-to-l from-red-500/25 to-transparent' : 'bg-red-500/20'

  // Use tabular-nums for consistent number widths to prevent layout shifts
  const numClass = 'font-mono tabular-nums text-xs'

  const getCeColumnValue = (key: ColumnKey) => {
    switch (key) {
      case 'ce_oi':
        return <span className={numClass}>{formatInLakhs(ce?.oi)}</span>
      case 'ce_volume':
        return <span className={numClass}>{formatInLakhs(ce?.volume)}</span>
      case 'ce_bid_qty':
        return <span className={numClass}>{ce?.bid_qty ?? 0}</span>
      case 'ce_bid':
        return <span className={cn(numClass, 'text-red-500')}>{formatPrice(ce?.bid)}</span>
      case 'ce_ltp':
        return (
          <span className={cn(numClass, 'font-semibold', ceFlashClass)}>
            {formatPrice(ce?.ltp)}
          </span>
        )
      case 'ce_ask':
        return <span className={cn(numClass, 'text-green-500')}>{formatPrice(ce?.ask)}</span>
      case 'ce_ask_qty':
        return <span className={numClass}>{ce?.ask_qty ?? 0}</span>
      case 'ce_spread':
        return <span className={cn(numClass, ceSpreadClass)}>{formatPrice(ceSpread)}</span>
      case 'ce_iv':
        return (
          <span className={cn(numClass, 'font-semibold', greekMutedClass(ce?.implied_volatility))}>
            {formatGreek(ce?.implied_volatility, 2)}
          </span>
        )
      case 'ce_delta':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.delta))}>
            {formatGreek(ce?.delta, 4)}
          </span>
        )
      case 'ce_gamma':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.gamma))}>
            {formatGreek(ce?.gamma, 4)}
          </span>
        )
      case 'ce_theta':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.theta))}>
            {formatGreek(ce?.theta, 2)}
          </span>
        )
      case 'ce_vega':
        return (
          <span className={cn(numClass, greekMutedClass(ce?.vega))}>
            {formatGreek(ce?.vega, 2)}
          </span>
        )
      default:
        return null
    }
  }

  const getPeColumnValue = (key: ColumnKey) => {
    switch (key) {
      case 'pe_oi':
        return <span className={numClass}>{formatInLakhs(pe?.oi)}</span>
      case 'pe_volume':
        return <span className={numClass}>{formatInLakhs(pe?.volume)}</span>
      case 'pe_bid_qty':
        return <span className={numClass}>{pe?.bid_qty ?? 0}</span>
      case 'pe_bid':
        return <span className={cn(numClass, 'text-red-500')}>{formatPrice(pe?.bid)}</span>
      case 'pe_ltp':
        return (
          <span className={cn(numClass, 'font-semibold', peFlashClass)}>
            {formatPrice(pe?.ltp)}
          </span>
        )
      case 'pe_ask':
        return <span className={cn(numClass, 'text-green-500')}>{formatPrice(pe?.ask)}</span>
      case 'pe_ask_qty':
        return <span className={numClass}>{pe?.ask_qty ?? 0}</span>
      case 'pe_spread':
        return <span className={cn(numClass, peSpreadClass)}>{formatPrice(peSpread)}</span>
      case 'pe_iv':
        return (
          <span className={cn(numClass, 'font-semibold', greekMutedClass(pe?.implied_volatility))}>
            {formatGreek(pe?.implied_volatility, 2)}
          </span>
        )
      case 'pe_delta':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.delta))}>
            {formatGreek(pe?.delta, 4)}
          </span>
        )
      case 'pe_gamma':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.gamma))}>
            {formatGreek(pe?.gamma, 4)}
          </span>
        )
      case 'pe_theta':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.theta))}>
            {formatGreek(pe?.theta, 2)}
          </span>
        )
      case 'pe_vega':
        return (
          <span className={cn(numClass, greekMutedClass(pe?.vega))}>
            {formatGreek(pe?.vega, 2)}
          </span>
        )
      default:
        return null
    }
  }

  return (
    <TableRow
      className={cn(
        'hover:bg-muted/50 relative group'
        // No background for ATM and ITM, only OTM gets background
        // CE OTM = strikes above ATM
        // PE OTM = strikes below ATM (which is CE ITM)
      )}
      data-strike={strike.strike}
      data-label={label}
    >
      {/* CE cells */}
      {visibleCeColumns.length > 0 && (
        <TableCell
          className={cn(
            'p-0 relative',
            // OTM Call options get background (strikes above ATM)
            isCeOTM && !isATM && 'bg-amber-500/5'
          )}
        >
          {/* CE bar - spans the entire CE section */}
          <div
            className={cn(
              'absolute left-0 top-0 bottom-0 pointer-events-none z-0 transition-all duration-300',
              ceBarClass
            )}
            style={{ width: `${ceBarPercent}%` }}
          />
          {/* CE Buy/Sell buttons - appear on hover (positioned near strike) */}
          {ce && (
            <div
              className={cn(
                'absolute right-1 top-1/2 -translate-y-1/2 z-20',
                'flex gap-0.5',
                'opacity-0 group-hover:opacity-100 transition-opacity'
              )}
            >
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: ce.symbol,
                    exchange: optionExchange,
                    action: 'BUY',
                    lotSize: ce.lotsize ?? 1,
                    tickSize: ce.tick_size ?? 0.05,
                  })
                }}
                className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-green-600 text-white hover:bg-green-700"
              >
                B
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: ce.symbol,
                    exchange: optionExchange,
                    action: 'SELL',
                    lotSize: ce.lotsize ?? 1,
                    tickSize: ce.tick_size ?? 0.05,
                  })
                }}
                className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-amber-600 text-white hover:bg-amber-700"
              >
                S
              </button>
            </div>
          )}
          <div className="relative z-10 flex">
            {visibleCeColumns.map((key) => {
              const colDef = COLUMN_DEFINITIONS.find((c) => c.key === key)
              return (
                <div
                  key={key}
                  className={cn(
                    'flex-1 px-2 py-1.5 min-w-0',
                    colDef?.align === 'right' && 'text-right',
                    colDef?.align === 'center' && 'text-center',
                    colDef?.align === 'left' && 'text-left'
                  )}
                >
                  {getCeColumnValue(key)}
                </div>
              )
            })}
          </div>
        </TableCell>
      )}

      {/* Strike cell - center column */}
      <TableCell
        className={cn(
          'text-center font-bold px-2 py-1.5 text-sm w-20 min-w-20',
          isATM ? 'bg-primary/15' : 'bg-muted/30'
        )}
      >
        {strike.strike}
      </TableCell>

      {/* PE cells */}
      {visiblePeColumns.length > 0 && (
        <TableCell
          className={cn(
            'p-0 relative',
            // OTM Put options get background (strikes below ATM, which is ITM for CE)
            isPeOTM && !isATM && 'bg-amber-500/5'
          )}
        >
          {/* PE bar - spans the entire PE section from right */}
          <div
            className={cn(
              'absolute right-0 top-0 bottom-0 pointer-events-none z-0 transition-all duration-300',
              peBarClass
            )}
            style={{ width: `${peBarPercent}%` }}
          />
          {/* PE Buy/Sell buttons - appear on hover (positioned near strike) */}
          {pe && (
            <div
              className={cn(
                'absolute left-1 top-1/2 -translate-y-1/2 z-20',
                'flex gap-0.5',
                'opacity-0 group-hover:opacity-100 transition-opacity'
              )}
            >
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: pe.symbol,
                    exchange: optionExchange,
                    action: 'BUY',
                    lotSize: pe.lotsize ?? 1,
                    tickSize: pe.tick_size ?? 0.05,
                  })
                }}
                className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-green-600 text-white hover:bg-green-700"
              >
                B
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onPlaceOrder({
                    symbol: pe.symbol,
                    exchange: optionExchange,
                    action: 'SELL',
                    lotSize: pe.lotsize ?? 1,
                    tickSize: pe.tick_size ?? 0.05,
                  })
                }}
                className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-amber-600 text-white hover:bg-amber-700"
              >
                S
              </button>
            </div>
          )}
          <div className="relative z-10 flex">
            {visiblePeColumns.map((key) => {
              const colDef = COLUMN_DEFINITIONS.find((c) => c.key === key)
              return (
                <div
                  key={key}
                  className={cn(
                    'flex-1 px-2 py-1.5 min-w-0',
                    colDef?.align === 'right' && 'text-right',
                    colDef?.align === 'center' && 'text-center',
                    colDef?.align === 'left' && 'text-left'
                  )}
                >
                  {getPeColumnValue(key)}
                </div>
              )
            })}
          </div>
        </TableCell>
      )}
    </TableRow>
  )
})

=======
>>>>>>> theirs
export default function OptionChain() {
  const { search } = useLocation()
  const [to] = useState(() => (phoneWidthNow() ? phoneChainPath(search) : null))
  return to ? <Navigate replace to={to} /> : <WideOptionChain />
}

function WideOptionChain() {
  const { apiKey } = useAuthStore()
  // SUDARSHAN (v0.25.0 phone review L5): no hover (a phone, a tablet): a row's tap opens its sheet.
  const noHover = useNoHover()
  const [tapped, setTapped] = useState<number | null>(null)
  // SUDARSHAN M8.2 (v0.25.0): the positions are read as the phone chain reads them (when the page
  // opens, after an order event, on a reconnect and on return; never on a timer), so a contract
  // held in one product opens its ticket in it and the ticket says so (`ticket/held.ts`).
  const held = useHeldTickets({ apiKey: apiKey || null, enabled: !!apiKey })
  const heldBook = useRef(held.book)
  heldBook.current = held.book
  const {
    toolsFnoExchanges: fnoExchanges,
    defaultToolsFnoExchange: defaultFnoExchange,
    defaultUnderlyings,
  } = useSupportedExchanges()
  const {
    viewMode,
    visibleColumns,
    columnOrder,
    strikeCount,
    selectedUnderlying,
    barDataSource,
    barStyle,
    setViewMode,
    toggleColumn,
    reorderColumns,
    setStrikeCount,
    setSelectedUnderlying,
    setBarDataSource,
    setBarStyle,
    resetToDefaults,
  } = useOptionChainPreferences()

  // SUDARSHAN M8.2: opened on the underlying a link names, until the exchange is
  // changed. The link is read once and leaves the address at once (replaced, so
  // Back is unchanged): a refresh then opens the page as usual.
  const [searchParams, setSearchParams] = useSearchParams()
  const linked = useRef(linkedChain(searchParams))
  const [selectedExchange, setSelectedExchange] = useState(
    linked.current?.exchange ?? defaultFnoExchange
  )
  useEffect(() => {
    if (!searchParams.has('exchange') && !searchParams.has('underlying')) return
    const rest = new URLSearchParams(searchParams)
    rest.delete('exchange')
    rest.delete('underlying')
    // SUDARSHAN M11.1 (v0.25.0): opened on a phone, it stays there: a reload is not sent away.
    if (phoneWidthNow()) rest.set(WIDE_ON_PURPOSE, '1')
    setSearchParams(rest, { replace: true })
  }, [searchParams, setSearchParams])
  const [underlyings, setUnderlyings] = useState<string[]>(
    defaultUnderlyings[defaultFnoExchange] || []
  )
  const [underlyingOpen, setUnderlyingOpen] = useState(false)
  const [selectedExpiry, setSelectedExpiry] = useState('')
  const [expiries, setExpiries] = useState<string[]>([])
  // Use ref for previous data to avoid causing re-renders and enable proper flash animation
  const previousDataRef = useRef<Map<number, OptionStrike>>(new Map())
  const [orderDialog, setOrderDialog] = useState<{
    open: boolean
    symbol: string
    exchange: string
    action: 'BUY' | 'SELL'
    quantity: number
    lotSize: number
    tickSize: number
    // SUDARSHAN M8.2 (v0.25.0): the product it opens in, and what is held of it.
    product?: Product
    note?: string
  } | null>(null)

  // Re-sync exchange when broker capabilities load asynchronously
  useEffect(() => {
    setSelectedExchange((prev) =>
      prev && fnoExchanges.some((ex) => ex.value === prev) ? prev : defaultFnoExchange
    )
  }, [defaultFnoExchange, fnoExchanges])

  const optionExchange = selectedExchange
  // Send NFO/BFO directly — backend resolves correct exchange for index vs stock
  const exchange = selectedExchange

  const {
    data,
    error,
    lastUpdate,
    refetch,
    isLoading,
    streamingSymbols,
    tickDirections,
    feed: chainFeed,
  } = useOptionChainLive(
    apiKey,
    selectedUnderlying,
    exchange,
    optionExchange,
    convertExpiryForAPI(selectedExpiry),
    strikeCount,
    { enabled: !!selectedExpiry, oiRefreshInterval: 30000, pauseWhenHidden: true }
  )
  // SUDARSHAN: where the chain's prices stand ("Real-time" only while ticks arrive).
  const { isOpen: chainMarketOpen } = useMarketCalendar()
  const chainRows = useMemo(
    () => (data ? [{ exchange: data.underlying_exchange }, { exchange: optionExchange }] : []),
    [data, optionExchange]
  )
  const { line: chainLine, now: chainNow } = useBookFeed(chainRows, chainFeed, chainMarketOpen)
  const chainStale =
    (chainLine.kind === 'delayed' || chainLine.kind === 'connecting') && chainLine.stale

  // Fetch underlyings when exchange changes. Keyed on this exchange's own
  // default list, so a list that arrives later refills the picker.
  const exchangeDefaults = defaultUnderlyings[selectedExchange]
  useEffect(() => {
<<<<<<< ours
    const defaults = defaultUnderlyings[selectedExchange] || []
    // SUDARSHAN M8.2: a linked underlying on this exchange comes before the default.
    const wanted = linked.current?.exchange === selectedExchange ? linked.current.underlying : null
||||||| base
    const defaults = defaultUnderlyings[selectedExchange] || []
=======
    const defaults = exchangeDefaults || []
>>>>>>> theirs
    setUnderlyings(defaults)
    setSelectedUnderlying(wanted ?? (defaults[0] || ''))
    setExpiries([])
    setSelectedExpiry('')

    let cancelled = false
    const fetchUnderlyings = async () => {
      try {
        const response = await oiProfileApi.getUnderlyings(selectedExchange)
        if (cancelled) return
        if (response.status === 'success' && response.underlyings.length > 0) {
          setUnderlyings(response.underlyings)
          // SUDARSHAN M8.2: keeps a linked underlying the exchange lists.
          if (!response.underlyings.includes(wanted ?? defaults[0])) {
            setSelectedUnderlying(
              response.underlyings.includes(defaults[0]) ? defaults[0] : response.underlyings[0]
            )
          }
        }
      } catch {
        // Keep defaults
      }
    }
    fetchUnderlyings()
    return () => {
      cancelled = true
    }
  }, [selectedExchange, exchangeDefaults, setSelectedUnderlying])

  // Fetch expiries when underlying changes
  useEffect(() => {
    if (!selectedUnderlying) return
    setExpiries([])
    setSelectedExpiry('')

    let cancelled = false
    const fetchExpiries = async () => {
      try {
        const response = await oiProfileApi.getExpiries(selectedExchange, selectedUnderlying)
        if (cancelled) return
        if (response.status === 'success' && response.expiries.length > 0) {
          setExpiries(response.expiries)
          setSelectedExpiry(response.expiries[0])
        } else {
          setExpiries([])
          setSelectedExpiry('')
        }
      } catch (error) {
        if (cancelled) return
        showToast.error(serverSentence(error, 'Failed to load expiry dates'))
      }
    }
    fetchExpiries()
    return () => {
      cancelled = true
    }
  }, [selectedUnderlying, selectedExchange])

  // Update previous data ref after render (for flash animation)
  // Using useEffect to update AFTER the current data is rendered
  useEffect(() => {
    if (data?.chain) {
      // Schedule the ref update for after render so the current render uses old previous data
      const timeoutId = setTimeout(() => {
        const newMap = new Map<number, OptionStrike>()
        data.chain.forEach((strike) => {
          newMap.set(strike.strike, strike)
        })
        previousDataRef.current = newMap
      }, 100) // Short delay to allow flash animation to show
      return () => clearTimeout(timeoutId)
    }
  }, [data?.chain])

  // Keyboard shortcut: G flips Price <-> Greeks. Ignored while the user is
  // typing, so it does not hijack the underlying search box.
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== 'g' || e.ctrlKey || e.metaKey || e.altKey) return

      const target = e.target as HTMLElement | null
      if (target?.isContentEditable) return
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return

      e.preventDefault()
      setViewMode(viewMode === 'greeks' ? 'price' : 'greeks')
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [viewMode, setViewMode])

  const handleUnderlyingChange = (value: string) => {
    setSelectedUnderlying(value)
    setSelectedExpiry('')
    setExpiries([])
  }

  // Clear underlying / expiry / expiries in the SAME React event as the
  // exchange change, so the next render has expiry='' (which makes the
  // polling hook's enabled flag false) BEFORE useOptionChainPolling's
  // dependency-driven effect fires a fetch with the new exchange and the
  // previous exchange's underlying / expiry.
  const handleExchangeChange = (value: string) => {
    if (value === selectedExchange) return
    linked.current = null // SUDARSHAN M8.2: the link is spent
    setSelectedExchange(value)
    setSelectedUnderlying('')
    setExpiries([])
    setSelectedExpiry('')
  }

  const handleRefresh = () => {
    refetch()
  }

  const handlePlaceOrder = useCallback((params: PlaceOrderParams) => {
    // SUDARSHAN M8.2 (v0.25.0): the ticket rule of every screen, not upstream's NRML: a contract
    // held in one product opens in it; any other with the product last picked for its segment on
    // this device, else MIS. Decided as the ticket opens, never changed under it.
    const opens = heldTicket(heldBook.current, params.symbol, params.exchange)
    setOrderDialog({
      open: true,
      symbol: params.symbol,
      exchange: params.exchange,
      action: params.action,
      quantity: params.lotSize,
      lotSize: params.lotSize,
      tickSize: params.tickSize,
      product: opens.product,
      note: opens.note,
    })
  }, [])

  // Memoized callback for dialog close to prevent re-renders
  const handleOrderDialogClose = useCallback((open: boolean) => {
    if (!open) setOrderDialog(null)
  }, [])

  const pcr = useMemo(() => (data?.chain ? calculatePCR(data.chain) : null), [data?.chain])
  const totals = useMemo(
    () =>
      data?.chain ? calculateTotals(data.chain) : { ceVolume: 0, peVolume: 0, ceOi: 0, peOi: 0 },
    [data?.chain]
  )
  const maxBarValue = useMemo(
    () => (data?.chain ? getMaxValue(data.chain, barDataSource) : 1),
    [data?.chain, barDataSource]
  )

  // Get ordered visible columns for each side
  const visibleCeColumns = useMemo(() => {
    return columnOrder.filter((key) => {
      const col = COLUMN_DEFINITIONS.find((c) => c.key === key)
      return col?.side === 'ce' && visibleColumns.includes(key)
    })
  }, [columnOrder, visibleColumns])

  const visiblePeColumns = useMemo(() => {
    return columnOrder.filter((key) => {
      const col = COLUMN_DEFINITIONS.find((c) => c.key === key)
      return col?.side === 'pe' && visibleColumns.includes(key)
    })
  }, [columnOrder, visibleColumns])

<<<<<<< ours
  if (error) {
    return (
      <div className="flex items-center justify-center py-16">
        <Card className="max-w-md">
          <CardContent className="p-6">
            <div className="text-center text-[color:var(--down)]">
              <h2 className="text-xl font-bold mb-2">The option chain did not load</h2>
              <p>{error}</p>
              <Button onClick={handleRefresh} className="mt-4">
                <RefreshCw className="h-4 w-4 mr-2" />
                Retry
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    )
  }
||||||| base
  if (error) {
    return (
      <div className="flex items-center justify-center py-16">
        <Card className="max-w-md">
          <CardContent className="p-6">
            <div className="text-center text-red-500">
              <h2 className="text-xl font-bold mb-2">Error Loading Option Chain</h2>
              <p>{error}</p>
              <Button onClick={handleRefresh} className="mt-4">
                <RefreshCw className="h-4 w-4 mr-2" />
                Retry
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    )
  }
=======
  // On a phone the chain keeps two columns a side; the rest open under a tapped strike.
  const phoneCeColumns = useMemo(
    () => phoneColumns(visibleCeColumns, viewMode === 'greeks'),
    [visibleCeColumns, viewMode]
  )
  const phonePeColumns = useMemo(
    () => phoneColumns(visiblePeColumns, viewMode === 'greeks'),
    [visiblePeColumns, viewMode]
  )

  // A side's columns share its width evenly, so from the tablet up the table is
  // never narrower than every column needs for the widest value shown (or the
  // longest column word); past that it scrolls sideways in its container.
  const chainWidth = useMemo(() => {
    const perSide = Math.max(visibleCeColumns.length, visiblePeColumns.length)
    const widest = widestChainValue(data?.chain, visibleCeColumns, visiblePeColumns)
    return {
      '--chain-cols':
        visibleCeColumns.length > 0 && visiblePeColumns.length > 0 ? perSide * 2 : perSide,
      // Geist Mono at text-xs advances 0.45rem a character; 0.125rem spare for rounding.
      '--chain-value': `${widest * 0.45 + 0.125}rem`,
    } as CSSProperties
  }, [data?.chain, visibleCeColumns, visiblePeColumns])

  const settingLabel = 'text-text-3 text-xs leading-4 tracking-[0.06em] uppercase'
>>>>>>> theirs

  return (
    <div data-page-flush className="flex flex-col">
      <h1 className="sr-only">Option Chain</h1>
      <ToolControlBand
        selectors={
          <>
            <Select value={selectedExchange} onValueChange={handleExchangeChange}>
              <SelectTrigger className={cn('w-24', TOOL_SELECT)}>
                <SelectValue placeholder="Exchange" />
              </SelectTrigger>
              <SelectContent>
                {fnoExchanges.map((ex) => (
                  <SelectItem key={ex.value} value={ex.value}>
                    {ex.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Popover open={underlyingOpen} onOpenChange={setUnderlyingOpen}>
              <PopoverTrigger asChild>
                <Button
                  variant="outline"
                  role="combobox"
                  aria-expanded={underlyingOpen}
                  className={cn('w-38', TOOL_COMBOBOX)}
                >
                  <span className={TOOL_COMBOBOX_VALUE}>
                    {selectedUnderlying || 'Select Underlying'}
                  </span>
                  <ChevronDown className="text-text-3 size-4 shrink-0" />
                </Button>
              </PopoverTrigger>
              <PopoverContent className="w-48 p-0" align="start">
                <Command>
                  <CommandInput placeholder="Search underlying..." />
                  <CommandList>
                    <CommandEmpty>No underlying found</CommandEmpty>
                    <CommandGroup>
                      {underlyings.map((u) => (
                        <CommandItem
                          key={u}
                          value={u}
                          onSelect={() => {
                            handleUnderlyingChange(u)
                            setUnderlyingOpen(false)
                          }}
                        >
                          <Check
                            className={`mr-2 h-4 w-4 ${selectedUnderlying === u ? 'opacity-100' : 'opacity-0'}`}
                          />
                          {u}
                        </CommandItem>
                      ))}
                    </CommandGroup>
                  </CommandList>
                </Command>
              </PopoverContent>
            </Popover>
            <Select
              value={selectedExpiry}
              onValueChange={setSelectedExpiry}
              disabled={expiries.length === 0}
            >
              <SelectTrigger className={cn('w-36', TOOL_SELECT)}>
                <SelectValue placeholder="Select Expiry" />
              </SelectTrigger>
              <SelectContent>
                {expiries.map((exp) => (
                  <SelectItem key={exp} value={exp}>
                    {exp}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {/* On a phone the strike count moves into the chain settings sheet */}
            <Select value={String(strikeCount)} onValueChange={(v) => setStrikeCount(Number(v))}>
              <SelectTrigger className="w-30 max-md:hidden">
                <SelectValue placeholder="Strike Count" />
              </SelectTrigger>
              <SelectContent>
                {STRIKE_COUNTS.map((sc) => (
                  <SelectItem key={sc.value} value={String(sc.value)}>
                    {sc.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </>
        }
        actions={
          <Button
            onClick={handleRefresh}
            disabled={!selectedExpiry || isLoading}
            className={TOOL_PRIMARY}
          >
            <RefreshCw className={cn('size-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
<<<<<<< ours
        </div>
      </div>

      {data && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">{selectedUnderlying} Spot</div>
                <div className="text-2xl font-bold text-primary">
                  {formatPrice(data.underlying_ltp)}
                </div>
                <div className="text-xs text-muted-foreground">
                  Prev Close: {formatPrice(data.underlying_prev_close)}
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">ATM Strike</div>
                <div className="text-2xl font-bold">{data.atm_strike}</div>
                <div className="text-xs text-muted-foreground">Expiry: {data.expiry_date}</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">PCR</div>
                <div
                  className={cn(
                    'text-2xl font-bold',
                    pcr > 1 ? 'text-[color:var(--up)]' : 'text-[color:var(--warning-text)]'
                  )}
                >
                  {pcr.toFixed(2)}
                </div>
                {/* SUDARSHAN T3a (M1.18): what the colour says, in words. */}
                <div className="text-xs text-muted-foreground">
                  Put/Call Ratio
                  {pcr > 1 ? ' · more put OI' : pcr < 1 ? ' · more call OI' : ''}
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">Total OI</div>
                <div className="text-sm mt-1">
                  <span className="text-xs text-muted-foreground">CE </span>
                  <span className="text-[color:var(--up)] font-mono tabular-nums">
                    {formatInLakhs(totals.ceOi)}
                  </span>
                  <span className="mx-2 text-muted-foreground">|</span>
                  <span className="text-xs text-muted-foreground">PE </span>
                  <span className="text-[color:var(--down)] font-mono tabular-nums">
                    {formatInLakhs(totals.peOi)}
                  </span>
||||||| base
        </div>
      </div>

      {data && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">{selectedUnderlying} Spot</div>
                <div className="text-2xl font-bold text-primary">
                  {formatPrice(data.underlying_ltp)}
                </div>
                <div className="text-xs text-muted-foreground">
                  Prev Close: {formatPrice(data.underlying_prev_close)}
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">ATM Strike</div>
                <div className="text-2xl font-bold">{data.atm_strike}</div>
                <div className="text-xs text-muted-foreground">Expiry: {data.expiry_date}</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">PCR</div>
                <div
                  className={`text-2xl font-bold ${pcr > 1 ? 'text-green-500' : 'text-yellow-500'}`}
                >
                  {pcr.toFixed(2)}
                </div>
                <div className="text-xs text-muted-foreground">Put/Call Ratio</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-sm text-muted-foreground">Total OI</div>
                <div className="text-sm mt-1">
                  <span className="text-green-500 font-mono tabular-nums">
                    {formatInLakhs(totals.ceOi)}
                  </span>
                  <span className="mx-2 text-muted-foreground">|</span>
                  <span className="text-red-500 font-mono tabular-nums">
                    {formatInLakhs(totals.peOi)}
                  </span>
=======
        }
      >
        {/* The chain's own switches: at the right beside Refresh from the tablet up */}
        <div className="flex items-center gap-2 md:flex-1 md:justify-end">
          <ViewModeToggle viewMode={viewMode} onViewModeChange={setViewMode} />
          <div className="flex items-center gap-0.5 max-md:hidden">
            <BarSettingsDropdown
              barDataSource={barDataSource}
              barStyle={barStyle}
              onBarDataSourceChange={setBarDataSource}
              onBarStyleChange={setBarStyle}
            />
            <ColumnConfigDropdown
              visibleColumns={visibleColumns}
              onToggleColumn={toggleColumn}
              onResetToDefaults={resetToDefaults}
            />
            <ColumnReorderPanel
              columnOrder={columnOrder}
              visibleColumns={visibleColumns}
              onReorderColumns={reorderColumns}
            />
          </div>
          {/* Phone: the strike count, bars and columns in one sheet */}
          <Sheet>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" className="text-text-2 size-11 md:hidden">
                <Ellipsis className="size-5" />
                <span className="sr-only">Chain settings</span>
              </Button>
            </SheetTrigger>
            <SheetContent
              side="bottom"
              aria-describedby={undefined}
              className="gap-0 pb-[env(safe-area-inset-bottom)]"
            >
              <SheetHeader className="sr-only">
                <SheetTitle>Chain settings</SheetTitle>
              </SheetHeader>
              <div className="flex flex-col gap-4 px-4 pt-6 pb-4">
                <div className="flex flex-col gap-2">
                  <span className={settingLabel}>Strike Count</span>
                  <Select
                    value={String(strikeCount)}
                    onValueChange={(v) => setStrikeCount(Number(v))}
                  >
                    <SelectTrigger
                      aria-label="Strike Count"
                      className="w-full data-[size=default]:h-11 text-sm"
                    >
                      <SelectValue placeholder="Strike Count" />
                    </SelectTrigger>
                    <SelectContent>
                      {STRIKE_COUNTS.map((sc) => (
                        <SelectItem key={sc.value} value={String(sc.value)}>
                          {sc.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
>>>>>>> theirs
                </div>
<<<<<<< ours
                <div className="h-2 bg-muted rounded-full overflow-hidden mt-2">
                  <div
                    className="h-full bg-gradient-to-r from-[color:var(--up)] to-primary transition-all duration-500"
                    style={{
                      width:
                        totals.ceOi + totals.peOi > 0
                          ? `${(totals.ceOi / (totals.ceOi + totals.peOi)) * 100}%`
                          : '0%',
                    }}
||||||| base
                <div className="h-2 bg-muted rounded-full overflow-hidden mt-2">
                  <div
                    className="h-full bg-gradient-to-r from-green-500 to-primary transition-all duration-500"
                    style={{
                      width:
                        totals.ceOi + totals.peOi > 0
                          ? `${(totals.ceOi / (totals.ceOi + totals.peOi)) * 100}%`
                          : '0%',
                    }}
=======
                <div className="flex flex-col gap-2">
                  <span className={settingLabel}>Bar Data</span>
                  <Segmented
                    aria-label="Bar Data"
                    value={barDataSource}
                    onValueChange={(v) => setBarDataSource(v as BarDataSource)}
                    options={[
                      { value: 'oi', label: 'Open Interest' },
                      { value: 'volume', label: 'Volume' },
                    ]}
                    className="h-11 w-full [&>button]:flex-1 [&>button]:text-sm"
>>>>>>> theirs
                  />
                </div>
                <div className="flex flex-col gap-2">
                  <span className={settingLabel}>Bar Style</span>
                  <Segmented
                    aria-label="Bar Style"
                    value={barStyle}
                    onValueChange={(v) => setBarStyle(v as BarStyle)}
                    options={[
                      { value: 'gradient', label: 'Gradient' },
                      { value: 'solid', label: 'Solid' },
                    ]}
                    className="h-11 w-full [&>button]:flex-1 [&>button]:text-sm"
                  />
                </div>
              </div>
              <div className="border-line flex flex-col border-t py-2 [--tw-border-style:var(--rule-style)]">
                <ColumnConfigDropdown
                  trigger="row"
                  visibleColumns={visibleColumns}
                  onToggleColumn={toggleColumn}
                  onResetToDefaults={resetToDefaults}
                />
                <ColumnReorderPanel
                  trigger="row"
                  columnOrder={columnOrder}
                  visibleColumns={visibleColumns}
                  onReorderColumns={reorderColumns}
                />
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </ToolControlBand>

      {error ? (
        // The error takes the chain's place under the band, so the trader can
        // still change the underlying or expiry, or retry.
        <div className="flex flex-col items-center justify-center px-4 py-16 text-center md:py-24">
          <CircleAlert className="text-loss size-5" aria-hidden="true" />
          <h2 className="text-foreground mt-3 text-sm leading-5 font-semibold">
            Error Loading Option Chain
          </h2>
          <p className="text-text-2 mt-1 text-xs leading-4 [overflow-wrap:anywhere]">{error}</p>
          <Button variant="outline" onClick={handleRefresh} className="mt-4 max-md:h-11">
            <RefreshCw className="size-4" />
            Retry
          </Button>
        </div>
      ) : (
        <>
          {/* Until the first chain arrives its figures and rows are drawn as skeletons */}
          {data ? (
            <ToolFigureStrip>
              <ToolFigure
                size="lg"
                label={`${selectedUnderlying} Spot`}
                value={formatPrice(data.underlying_ltp)}
                caption={`Prev Close: ${formatPrice(data.underlying_prev_close)}`}
              />
              <ToolFigure
                size="lg"
                label="ATM Strike"
                value={data.atm_strike}
                caption={`Expiry: ${data.expiry_date}`}
              />
              <ToolFigure size="lg" label="PCR" value={formatRatio(pcr)} caption="Put/Call Ratio" />
              <ToolFigure
                size="lg"
                label="Total OI"
                value={
                  <>
                    <span className="text-profit">{formatInLakhs(totals.ceOi)}</span>
                    <span className="text-text-3 mx-2">|</span>
                    <span className="text-loss">{formatInLakhs(totals.peOi)}</span>
                  </>
                }
                caption={
                  <div className="flex items-center gap-3">
                    <div className="bg-raised h-1 flex-1 overflow-hidden rounded-full">
                      <div
                        className="bg-profit h-full transition-[width] duration-500 motion-reduce:transition-none"
                        style={{
                          width:
                            totals.ceOi + totals.peOi > 0
                              ? `${(totals.ceOi / (totals.ceOi + totals.peOi)) * 100}%`
                              : '0%',
                        }}
                      />
                    </div>
                    <span>PCR: {formatRatio(pcr)}</span>
                  </div>
                }
              />
            </ToolFigureStrip>
          ) : (
            <ToolFigureStrip>
              <ToolFigureSkeleton size="lg" caption />
              <ToolFigureSkeleton size="lg" caption />
              <ToolFigureSkeleton size="lg" caption />
              <ToolFigureSkeleton size="lg" caption />
            </ToolFigureStrip>
          )}

<<<<<<< ours
          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                {/* SUDARSHAN M11.1 (v0.25.0, the owner's screenshot of 14 Dec): below 80rem each
                    column keeps 5rem and the table scrolls sideways in its own box, instead of
                    drawing its columns over each other: a phone upright or on its side (phone
                    review M4: 620 of 832 cells overflowed at 800 x 360), a tablet. A laptop of
                    1280 px or more draws the table as it was. */}
                <Table
                  className="w-full table-fixed max-xl:min-w-[var(--sd-chain-width)]"
                  style={
                    {
                      '--sd-chain-width': `${(visibleCeColumns.length + visiblePeColumns.length + 1) * PHONE_COLUMN_REM}rem`,
                    } as React.CSSProperties
                  }
                >
                  <TableHeader>
                    {/* Section headers row */}
                    <TableRow className="bg-muted/30 border-b-0">
                      {visibleCeColumns.length > 0 && (
                        <TableHead className="text-center text-[color:var(--up)] font-bold text-sm border-r border-border">
                          CALLS
                        </TableHead>
                      )}
                      <TableHead className="text-center w-20 min-w-20" />
                      {visiblePeColumns.length > 0 && (
                        <TableHead className="text-center text-[color:var(--down)] font-bold text-sm border-l border-border">
                          PUTS
                        </TableHead>
                      )}
                    </TableRow>
                    {/* Column headers row */}
                    <TableRow className="bg-muted/50">
                      {visibleCeColumns.length > 0 && (
                        <TableHead className="p-0 border-r border-border">
                          <div className="flex">
                            {visibleCeColumns.map((key) => {
                              const colDef = COLUMN_DEFINITIONS.find((c) => c.key === key)
                              return (
                                <div
                                  key={key}
                                  className={cn(
                                    'flex-1 px-2 py-2 text-xs font-medium min-w-0',
                                    colDef?.align === 'right' && 'text-right',
                                    colDef?.align === 'center' && 'text-center',
                                    colDef?.align === 'left' && 'text-left'
                                  )}
                                >
                                  {colDef?.label}
                                </div>
                              )
                            })}
||||||| base
          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <Table className="w-full table-fixed">
                  <TableHeader>
                    {/* Section headers row */}
                    <TableRow className="bg-muted/30 border-b-0">
                      {visibleCeColumns.length > 0 && (
                        <TableHead className="text-center text-green-500 font-bold text-sm border-r border-border">
                          CALLS
                        </TableHead>
                      )}
                      <TableHead className="text-center w-20 min-w-20" />
                      {visiblePeColumns.length > 0 && (
                        <TableHead className="text-center text-red-500 font-bold text-sm border-l border-border">
                          PUTS
                        </TableHead>
                      )}
                    </TableRow>
                    {/* Column headers row */}
                    <TableRow className="bg-muted/50">
                      {visibleCeColumns.length > 0 && (
                        <TableHead className="p-0 border-r border-border">
                          <div className="flex">
                            {visibleCeColumns.map((key) => {
                              const colDef = COLUMN_DEFINITIONS.find((c) => c.key === key)
                              return (
                                <div
                                  key={key}
                                  className={cn(
                                    'flex-1 px-2 py-2 text-xs font-medium min-w-0',
                                    colDef?.align === 'right' && 'text-right',
                                    colDef?.align === 'center' && 'text-center',
                                    colDef?.align === 'left' && 'text-left'
                                  )}
                                >
                                  {colDef?.label}
                                </div>
                              )
                            })}
=======
          {/* The chain scrolls under its own header from the tablet up */}
          <div className="md:[&_[data-slot=table-container]]:max-h-[calc(100dvh-var(--frame-h)-10.75rem)]">
            <Table
              className="w-full table-fixed md:min-w-[calc(5rem+var(--chain-cols)*(max(var(--chain-value),2.875rem)+0.5rem))] min-[88rem]:min-w-[calc(5rem+var(--chain-cols)*(max(var(--chain-value),3.25rem)+1rem))]"
              style={chainWidth}
            >
              <TableHeader className="bg-surface sticky top-0 z-30 [&_tr]:border-line">
                {/* Section headers row */}
                <TableRow className="hover:bg-transparent">
                  {visibleCeColumns.length > 0 && (
                    <TableHead className="text-profit border-line h-7 border-r text-center font-semibold first:pl-2 [--tw-border-style:var(--rule-style)]">
                      CALLS
                    </TableHead>
                  )}
                  <TableHead className="bg-raised h-7 w-20 min-w-20 text-center" />
                  {visiblePeColumns.length > 0 && (
                    <TableHead className="text-loss border-line h-7 border-l text-center font-semibold last:pr-2 [--tw-border-style:var(--rule-style)]">
                      PUTS
                    </TableHead>
                  )}
                </TableRow>
                {/* Column headers row */}
                <TableRow className="hover:bg-transparent">
                  {visibleCeColumns.length > 0 && (
                    <TableHead className="border-line border-r p-0 first:pl-0 [--tw-border-style:var(--rule-style)]">
                      <div className="flex">
                        {visibleCeColumns.map((key) => (
                          <div
                            key={key}
                            className={cn(
                              'min-w-0 flex-1 truncate px-2 py-2 md:max-[88rem]:px-1 md:max-[88rem]:tracking-normal',
                              columnAlignClass(key),
                              !phoneCeColumns.includes(key) && 'max-md:hidden'
                            )}
                          >
                            {COLUMN_DEFINITIONS.find((c) => c.key === key)?.label}
>>>>>>> theirs
                          </div>
                        ))}
                      </div>
                    </TableHead>
                  )}
                  <TableHead className="bg-raised w-20 min-w-20 text-center first:pl-2 last:pr-2">
                    Strike
                  </TableHead>
                  {visiblePeColumns.length > 0 && (
                    <TableHead className="border-line border-l p-0 last:pr-0 [--tw-border-style:var(--rule-style)]">
                      <div className="flex">
                        {visiblePeColumns.map((key) => (
                          <div
                            key={key}
                            className={cn(
                              'min-w-0 flex-1 truncate px-2 py-2 md:max-[88rem]:px-1 md:max-[88rem]:tracking-normal',
                              columnAlignClass(key),
                              !phonePeColumns.includes(key) && 'max-md:hidden'
                            )}
                          >
                            {COLUMN_DEFINITIONS.find((c) => c.key === key)?.label}
                          </div>
<<<<<<< ours
                        </TableHead>
                      )}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.chain.map((strike) => (
                      <OptionChainRow
                        key={strike.strike}
                        strike={strike}
                        previousStrike={previousDataRef.current.get(strike.strike)}
                        maxBarValue={maxBarValue}
                        visibleCeColumns={visibleCeColumns}
                        visiblePeColumns={visiblePeColumns}
                        barDataSource={barDataSource}
                        barStyle={barStyle}
                        optionExchange={optionExchange}
                        onPlaceOrder={handlePlaceOrder}
                        ceTick={
                          strike.ce
                            ? tickDirections.get(`${optionExchange}:${strike.ce.symbol}`)
                            : null
                        }
                        peTick={
                          strike.pe
                            ? tickDirections.get(`${optionExchange}:${strike.pe.symbol}`)
                            : null
                        }
                        stale={chainStale}
                        onTap={noHover ? setTapped : undefined}
                      />
                    ))}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>
||||||| base
                        </TableHead>
                      )}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.chain.map((strike) => (
                      <OptionChainRow
                        key={strike.strike}
                        strike={strike}
                        previousStrike={previousDataRef.current.get(strike.strike)}
                        maxBarValue={maxBarValue}
                        visibleCeColumns={visibleCeColumns}
                        visiblePeColumns={visiblePeColumns}
                        barDataSource={barDataSource}
                        barStyle={barStyle}
                        optionExchange={optionExchange}
                        onPlaceOrder={handlePlaceOrder}
                      />
                    ))}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>
=======
                        ))}
                      </div>
                    </TableHead>
                  )}
                </TableRow>
              </TableHeader>
              {data
                ? data.chain.map((strike) => (
                    <OptionChainRow
                      key={strike.strike}
                      strike={strike}
                      previousStrike={previousDataRef.current.get(strike.strike)}
                      maxBarValue={maxBarValue}
                      visibleCeColumns={visibleCeColumns}
                      visiblePeColumns={visiblePeColumns}
                      phoneCeColumns={phoneCeColumns}
                      phonePeColumns={phonePeColumns}
                      barDataSource={barDataSource}
                      barStyle={barStyle}
                      optionExchange={optionExchange}
                      onPlaceOrder={handlePlaceOrder}
                    />
                  ))
                : skeletonStrikes(strikeCount).map(({ offset, place }) => (
                    <OptionChainSkeletonRow
                      key={offset}
                      place={place}
                      visibleCeColumns={visibleCeColumns}
                      visiblePeColumns={visiblePeColumns}
                      phoneCeColumns={phoneCeColumns}
                      phonePeColumns={phonePeColumns}
                    />
                  ))}
            </Table>
          </div>
>>>>>>> theirs

<<<<<<< ours
          <div className="flex justify-between items-center text-sm text-muted-foreground">
            <div className="flex items-center gap-4">
              {/* SUDARSHAN: the status line, as on every live table, instead of a
                  badge that called a REST poll "Polling" beside real ticks. */}
              <div className="flex items-center gap-2">
                <LiveLine line={chainLine} now={chainNow} />
                <span className="text-xs">{streamingSymbols} symbols</span>
||||||| base
          <div className="flex justify-between items-center text-sm text-muted-foreground">
            <div className="flex items-center gap-4">
              <div className="flex items-center gap-2">
                {isStreaming ? (
                  <Wifi className="h-4 w-4 text-green-500" />
                ) : (
                  <WifiOff className="h-4 w-4 text-muted-foreground" />
                )}
                <Badge
                  variant={isStreaming ? 'default' : isConnected ? 'secondary' : 'destructive'}
                >
                  {isPaused
                    ? 'Paused'
                    : isStreaming
                      ? `Streaming ${streamingSymbols} symbols`
                      : isConnected
                        ? 'Polling'
                        : 'Disconnected'}
                </Badge>
=======
          {data && (
            <div className="border-line text-text-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t px-3 py-2 text-xs leading-4 [--tw-border-style:var(--rule-style)] xl:px-4">
              <div className="flex items-center gap-3">
                <div className="flex items-center gap-2">
                  {isStreaming ? (
                    <Wifi className="text-text-2 size-4" />
                  ) : (
                    <WifiOff className="text-text-2 size-4" />
                  )}
                  <Badge
                    variant={
                      isPaused
                        ? 'status-off'
                        : isStreaming
                          ? 'status-done'
                          : isConnected
                            ? 'status-working'
                            : 'status-failed'
                    }
                    className="bg-raised rounded-full px-2 py-0.5"
                  >
                    {isPaused
                      ? 'Paused'
                      : isStreaming
                        ? `Streaming ${streamingSymbols} symbols`
                        : isConnected
                          ? 'Polling'
                          : 'Disconnected'}
                  </Badge>
                </div>
                <div className="text-text-3">
                  Bar: {barDataSource === 'oi' ? 'OI' : 'Volume'} ({barStyle})
                </div>
>>>>>>> theirs
              </div>
              <div className="text-text-3 font-mono max-md:w-full">
                Last Update: {lastUpdate ? lastUpdate.toLocaleTimeString() : '-'}
              </div>
            </div>
          )}

          {/* Place Order Dialog */}
          <PlaceOrderDialog
            open={orderDialog?.open ?? false}
            onOpenChange={handleOrderDialogClose}
            symbol={orderDialog?.symbol}
            exchange={orderDialog?.exchange}
            action={orderDialog?.action}
            quantity={orderDialog?.quantity}
            lotSize={orderDialog?.lotSize}
            tickSize={orderDialog?.tickSize}
            strategy="OptionChain"
          />
        </>
      )}
<<<<<<< ours

      {/* SUDARSHAN (v0.25.0 phone review L5): the tapped strike's Buy and Sell, at 48 dp. */}
      <WideStrikeSheet
        strike={
          tapped === null ? null : (data?.chain.find((each) => each.strike === tapped) ?? null)
        }
        exchange={optionExchange}
        onClose={() => setTapped(null)}
        onOrder={(leg, action) => {
          setTapped(null)
          handlePlaceOrder({
            symbol: leg.symbol,
            exchange: optionExchange,
            action,
            lotSize: leg.lotsize ?? 1,
            tickSize: leg.tick_size ?? 0.05,
          })
        }}
      />

      {/* Place Order Dialog */}
      <PlaceOrderDialog
        open={orderDialog?.open ?? false}
        onOpenChange={handleOrderDialogClose}
        symbol={orderDialog?.symbol}
        exchange={orderDialog?.exchange}
        action={orderDialog?.action}
        quantity={orderDialog?.quantity}
        lotSize={orderDialog?.lotSize}
        tickSize={orderDialog?.tickSize}
        // SUDARSHAN M8.2 (v0.25.0): the ticket rule's product and line; a Place is read back.
        product={orderDialog?.product}
        heldNote={orderDialog?.note}
        {...held.ticket}
        strategy="OptionChain"
      />
||||||| base

      {/* Place Order Dialog */}
      <PlaceOrderDialog
        open={orderDialog?.open ?? false}
        onOpenChange={handleOrderDialogClose}
        symbol={orderDialog?.symbol}
        exchange={orderDialog?.exchange}
        action={orderDialog?.action}
        quantity={orderDialog?.quantity}
        lotSize={orderDialog?.lotSize}
        tickSize={orderDialog?.tickSize}
        strategy="OptionChain"
      />
=======
>>>>>>> theirs
    </div>
  )
}
