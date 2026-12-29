import { CheckCircle2, Send, XCircle } from 'lucide-react'
import { useMemo, useState } from 'react'
import { type BasketOrderItem, type BasketOrderResult, tradingApi } from '@/api/trading'
import {
  CODE_TAG,
  MICRO_LABEL,
  PHONE_SHEET,
  RULE,
  SEGMENT_TRACK,
  SHEET_BUTTON,
  segmentClass,
  sideChipClass,
} from '@/components/strategy-builder/tags'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { type ExecutableStrategyLeg, isLegExecutable, type StrategyLeg } from '@/lib/strategyMath'
import { cn } from '@/lib/utils'
import { partlyWent, sayWaits } from '@/sudarshan/books/approvalWords'
import { modeChanged, modeOnScreen, stillIn } from '@/sudarshan/books/namedMode'
import { contractOf } from '@/sudarshan/books/sandboxToast'
import {
  answerBody,
  notConfirmed,
  refusalReason,
  thrownOutcome,
  waitsForApproval,
} from '@/sudarshan/books/sendOutcome'
// SUDARSHAN (E35, v0.29.2): a leg's Lots can be emptied, so 1 becomes 25 and not 125.
import { TypedNumberInput, wholeSize } from '@/sudarshan/ticket/typedNumber'
import { showToast } from '@/utils/toast'

/** SUDARSHAN: a basket refused with no sentence of the server's own. */
export const BASKET_NOT_SENT = 'This basket was not sent. Try again.'
/** SUDARSHAN: a basket that may have gone (no answer, or one the server could not confirm). */
export const BASKET_NOT_CONFIRMED =
  'This basket is not confirmed: some of its orders may have gone through. Check Orders before sending it again.'

/**
 * Basket execution dialog for the Strategy Builder.
 *
 * Minimal controls by design — per-leg rows show only Include / side /
 * symbol / qty / price. Product (NRML|MIS) and Pricetype (LIMIT|MKT) are
 * single global controls that stamp every leg. Strategy name is
 * read-only and framed by the parent. Exchange is whatever the parent
 * resolves — NFO, BFO, or any crypto code pass through unchanged.
 *
 * Symbol format and order constants follow docs/prompt/symbols.md and
 * docs/prompt/order-constants.md.
 */

type PriceType = 'LIMIT' | 'MARKET'
type ProductType = 'NRML' | 'MIS'

const PRODUCT_TYPES: ProductType[] = ['NRML', 'MIS']

interface RowState {
  legId: string
  contractKey: string
  include: boolean
  symbol: string
  action: 'BUY' | 'SELL'
  segment: 'OPTION' | 'FUTURE'
  optionType?: 'CE' | 'PE'
  /** Lots the user buys/sells. Contract quantity = lots × lotSize. */
  lots: number
  /** Broker lot size (from the symbol / option-chain service). */
  lotSize: number
  price: number | null
  tickSize: number
}

export interface ExecuteBasketDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  legs: StrategyLeg[]
  /** Exchange attached to every leg (NFO / BFO / crypto code). */
  exchange: string
  /** Read-only strategy name — auto-framed by the parent. */
  strategyName: string
  apiKey: string
}

function toScaledInteger(value: number): { coefficient: bigint; exponent: number } {
  const [significand, exponentText] = value.toString().toLowerCase().split('e')
  const decimalPoint = significand.indexOf('.')
  const fractionDigits = decimalPoint === -1 ? 0 : significand.length - decimalPoint - 1
  return {
    coefficient: BigInt(significand.replace('.', '')),
    exponent: (exponentText ? Number(exponentText) : 0) - fractionDigits,
  }
}

function scaledIntegerToNumber(coefficient: bigint, exponent: number): number {
  return Number(`${coefficient}e${exponent}`)
}

/** Snap `value` to the nearest multiple of `tick` with exact decimal half-up rounding. */
function roundToTick(value: number, tick: number): number | null {
  if (!Number.isFinite(value) || value <= 0) return null
  if (!Number.isFinite(tick) || tick <= 0) return null
  const valueParts = toScaledInteger(value)
  const tickParts = toScaledInteger(tick)
  let numerator = valueParts.coefficient
  let denominator = tickParts.coefficient
  if (valueParts.exponent > tickParts.exponent) {
    numerator *= 10n ** BigInt(valueParts.exponent - tickParts.exponent)
  } else if (tickParts.exponent > valueParts.exponent) {
    denominator *= 10n ** BigInt(tickParts.exponent - valueParts.exponent)
  }

  let multiples = numerator / denominator
  if ((numerator % denominator) * 2n >= denominator) multiples += 1n
  const rounded = scaledIntegerToNumber(multiples * tickParts.coefficient, tickParts.exponent)
  return Number.isFinite(rounded) && rounded > 0 ? rounded : null
}

function contractKey(leg: StrategyLeg): string {
  return [
    leg.id,
    leg.exchange ?? '',
    leg.symbol,
    leg.segment,
    leg.expiry,
    leg.strike ?? '',
    leg.optionType ?? '',
    leg.side,
  ].join('|')
}

function rowFromLeg(leg: StrategyLeg): RowState {
  if (!isLegExecutable(leg)) throw new Error('Rows require executable legs')
  return {
    legId: leg.id,
    contractKey: contractKey(leg),
    include: true,
    symbol: leg.symbol,
    action: leg.side,
    segment: leg.segment,
    optionType: leg.optionType,
    lots: leg.lots,
    lotSize: leg.lotSize,
    price: roundToTick(leg.price, leg.tickSize),
    tickSize: leg.tickSize,
  }
}

/**
 * Rows for an open basket after the market data under it changed: matched to
 * the previous rows by exact contract, so a trader's edits and deselections
 * stay with the contract they were made on.
 */
function reconcileRows(previous: RowState[], legs: ExecutableStrategyLeg[]): RowState[] {
  const previousByContract = new Map(previous.map((row) => [row.contractKey, row]))
  return legs.map((leg) => {
    const existing = previousByContract.get(contractKey(leg))
    if (!existing) return rowFromLeg(leg)
    return {
      ...existing,
      // These are broker-owned metadata, not user choices.
      lotSize: leg.lotSize,
      tickSize: leg.tickSize,
    }
  })
}

/**
 * The basket's rows, reset only for a fresh open. While open, market updates
 * reconcile by the exact contract identity so edits and deselections are never
 * silently lost. Done while rendering, as React allows for state that follows a
 * prop, so a fresh open never shows the previous basket for a frame.
 */
function useBasketRows(open: boolean, legs: ExecutableStrategyLeg[], onFreshOpen: () => void) {
  const [rows, setRows] = useState<RowState[]>([])
  const [synced, setSynced] = useState({ open: false, legs })
  if (synced.open !== open || (open && synced.legs !== legs)) {
    const isFreshOpen = open && !synced.open
    setSynced({ open, legs })
    if (isFreshOpen) {
      onFreshOpen()
      setRows(legs.map(rowFromLeg))
    } else if (open) {
      setRows((previous) => reconcileRows(previous, legs))
    }
  }
  return [rows, setRows] as const
}

export function ExecuteBasketDialog({
  open,
  onOpenChange,
  legs,
  exchange,
  strategyName,
  apiKey,
}: ExecuteBasketDialogProps) {
  const executableLegs = useMemo(() => legs.filter(isLegExecutable), [legs])
  const [product, setProduct] = useState<ProductType>('NRML')
  const [pricetype, setPricetype] = useState<PriceType>('LIMIT')
  const [submitting, setSubmitting] = useState(false)
  const [results, setResults] = useState<BasketOrderResult[] | null>(null)
  const [openedIn, setOpenedIn] = useState(modeOnScreen) // SUDARSHAN D22: the mode it is filled in for
  const [rows, setRows] = useBasketRows(open, executableLegs, () => {
    setOpenedIn(modeOnScreen())
    setResults(null)
    setProduct('NRML')
    setPricetype('LIMIT')
  })

  const updateRow = (legId: string, patch: Partial<RowState>) =>
    setRows((prev) => prev.map((r) => (r.legId === legId ? { ...r, ...patch } : r)))

  const includedRows = rows.filter((r) => r.include)
  const hasInvalidLimitPrice =
    pricetype === 'LIMIT' &&
    includedRows.some((r) => r.price === null || !Number.isFinite(r.price) || r.price <= 0)
  const canSubmit =
    !submitting &&
    includedRows.length > 0 &&
    strategyName.trim().length > 0 &&
    !!apiKey &&
    !hasInvalidLimitPrice &&
    includedRows.every((r) => r.lots >= 1) // SUDARSHAN E35: an emptied box is no size

  const handleExecute = async () => {
    if (!canSubmit) return

    // Build payload per docs/prompt/services_documentation.md (BasketOrder).
    // Contract quantity = lots × lotSize — the broker API expects contracts.
    // Final tick-snap here in case the user hit Execute before blurring
    // a manually-edited price input.
    const normalizedRows = includedRows.map((row) => ({
      row,
      price: pricetype === 'LIMIT' ? roundToTick(row.price ?? 0, row.tickSize) : 0,
    }))
    if (pricetype === 'LIMIT') {
      const bad = normalizedRows.find(
        ({ price }) => price === null || !Number.isFinite(price) || price <= 0
      )
      if (bad) {
        updateRow(bad.row.legId, { price: null })
        // SUDARSHAN v0.25.0: what happened and what to do, the contract as the order ticket names
        // it ("NIFTY 25,000 CE · 28 Aug"); it read "NIFTY28AUG2625000CE: LIMIT needs a valid price".
        showToast.error(
          `Nothing was sent: enter a limit price for ${contractOf({ symbol: bad.row.symbol, exchange })}, or choose MKT.`
        )
        return
      }
    }
    const orders: BasketOrderItem[] = normalizedRows.map(({ row, price }) => ({
      symbol: row.symbol,
      exchange,
      action: row.action,
      quantity: row.lots * row.lotSize,
      pricetype,
      product,
      price: price ?? 0,
      trigger_price: 0,
    }))

    setSubmitting(true)
    try {
      stillIn(openedIn) // SUDARSHAN D22
      const resp = await tradingApi.placeBasketOrder(apiKey, strategyName.trim(), orders)
      if (resp.status !== 'success') {
        showToast.error(resp.message || 'Basket order failed')
        setSubmitting(false)
        return
      }
      // SUDARSHAN v0.28.0: kept for approval; it read "Basket placed: 0/0 orders".
      if (waitsForApproval(resp)) {
        sayWaits('orders')
        onOpenChange(false)
        return
      }
      const resultList = resp.results ?? []
      setResults(resultList)
      const successCount = resultList.filter((r) => r.status === 'success').length
      const failCount = resultList.length - successCount
      if (failCount === 0) {
        showToast.success(`Basket placed: ${successCount}/${resultList.length} orders`)
        setTimeout(() => onOpenChange(false), 800)
      } else {
        // SUDARSHAN v0.28.0: a leg whose answer was lost may have gone, so none is called failed.
        const why = resultList.find((r) => r.status !== 'success')?.message
        showToast.warning(partlyWent(successCount, resultList.length, why))
      }
    } catch (err) {
      // SUDARSHAN: a refusal (the risk guard holds a basket whole) is the server's own sentence
      // with nothing in front of it; it read "Basket order error: Request failed with status code
      // 403". One that may have gone says so, never in the transport's words.
      if (thrownOutcome(err) === 'refused') {
        showToast.error(refusalReason(err) ?? BASKET_NOT_SENT)
        if (modeChanged(err)) onOpenChange(false) // SUDARSHAN D22: filled in for the other mode
      } else {
        const said = notConfirmed(answerBody(err)) ? refusalReason(err) : null
        showToast.warning(said ?? BASKET_NOT_CONFIRMED)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className={cn('max-w-2xl', PHONE_SHEET)}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Send className="size-4 text-text-2" /> Execute Basket Order
          </DialogTitle>
          <DialogDescription className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-text-3">Strategy</span>
            <span
              className="min-w-0 rounded-sm bg-raised px-1.5 font-mono text-xs leading-5 text-foreground [overflow-wrap:anywhere]"
              title={strategyName}
            >
              {strategyName}
            </span>
            <span className="text-text-3">·</span>
            <span className="text-text-3">Exchange</span>
            <span className="rounded-sm bg-raised px-1.5 font-mono text-xs leading-5 text-foreground">
              {exchange}
            </span>
          </DialogDescription>
        </DialogHeader>

        {/* Global controls — compact inline row */}
        <div className="flex min-w-0 max-w-full flex-col gap-3 sm:flex-row sm:items-end sm:gap-4">
          <div className="min-w-0 flex-1 space-y-1">
            <Label className={MICRO_LABEL}>Product Type</Label>
            <fieldset aria-label="Product type" className={SEGMENT_TRACK}>
              {PRODUCT_TYPES.map((p) => (
                <button
                  key={p}
                  type="button"
                  aria-pressed={product === p}
                  onClick={() => setProduct(p)}
                  disabled={submitting || !!results}
                  className={segmentClass(product === p)}
                >
                  {p}
                </button>
              ))}
            </fieldset>
          </div>
          <div className="min-w-0 flex-1 space-y-1">
            <Label className={MICRO_LABEL}>Price Type</Label>
            <fieldset aria-label="Price type" className={SEGMENT_TRACK}>
              <button
                type="button"
                aria-pressed={pricetype === 'LIMIT'}
                onClick={() => setPricetype('LIMIT')}
                disabled={submitting || !!results}
                className={segmentClass(pricetype === 'LIMIT')}
              >
                LIMIT
              </button>
              <button
                type="button"
                aria-pressed={pricetype === 'MARKET'}
                onClick={() => setPricetype('MARKET')}
                disabled={submitting || !!results}
                className={segmentClass(pricetype === 'MARKET')}
              >
                MKT
              </button>
            </fieldset>
          </div>
        </div>

        {/* Leg rows — compact rectangular grid. Symbol + side badges share
            one flex cell so the OpenAlgo symbol has the maximum possible
            width and wraps rather than truncates on narrow viewports. Below
            640 a row is two lines: the symbol, then its lot line beside the
            Lots and Price inputs. */}
        <div className={cn('overflow-hidden border-y', RULE)}>
          {/* Header */}
          <div
            className={cn(
              'grid grid-cols-[32px_1fr_72px_104px] items-center gap-2 border-b px-1 py-2 text-xs leading-4 font-medium tracking-[0.06em] text-text-3 uppercase max-sm:grid-cols-[32px_minmax(0,1fr)_64px_96px]',
              RULE
            )}
          >
            <span className="text-center">Use</span>
            <span>Symbol</span>
            <span className="text-right">Lots</span>
            <span className="text-right">Price</span>
          </div>
          {/* Body */}
          <div className="max-h-[40vh] overflow-y-auto">
            {rows.length === 0 ? (
              <div className="p-6 text-center text-sm text-text-2">
                No active legs in the strategy.
              </div>
            ) : (
              rows.map((r, idx) => {
                const result = results?.find((x) => x.symbol === r.symbol)
                const priceErrorId = `basket-limit-price-error-${idx}`
                // SUDARSHAN v0.26.0: said only while this leg's price is asked for: one sent at the
                // market, or left out, said its price was wrong.
                const needsPrice = pricetype === 'LIMIT' && r.include && r.price === null
                const needsLots = r.include && r.lots < 1
                const lotsErrorId = `basket-lots-error-${idx}`
                return (
                  <div
                    key={r.legId}
                    className={cn(
                      'grid grid-cols-[32px_1fr_72px_104px] items-start gap-2 px-1 py-2 text-sm max-sm:grid-cols-[32px_minmax(0,1fr)_64px_96px]',
                      idx !== rows.length - 1 && cn('border-b', RULE),
                      !r.include && 'opacity-50',
                      result?.status === 'error' && 'bg-loss-soft'
                    )}
                  >
                    {/* Include */}
                    <div className="flex h-8 items-center justify-center max-sm:col-start-1 max-sm:row-start-1 max-sm:h-5">
                      <Checkbox
                        aria-label={`Include ${r.symbol}`}
                        checked={r.include}
                        onCheckedChange={(v) => updateRow(r.legId, { include: v === true })}
                        disabled={submitting || !!results}
                      />
                    </div>

                    {/* Symbol cell — side/type badges inline, full OpenAlgo
                        symbol wraps onto a second line if needed (break-all)
                        instead of truncating. */}
                    <div className="min-w-0 max-sm:contents">
                      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 max-sm:col-span-3 max-sm:col-start-2 max-sm:row-start-1">
                        <span className={cn(sideChipClass(r.action), 'size-5')}>
                          {r.action === 'BUY' ? 'B' : 'S'}
                        </span>
                        {r.segment === 'OPTION' && r.optionType && (
                          <span className={CODE_TAG}>{r.optionType}</span>
                        )}
                        {r.segment === 'FUTURE' && <span className={CODE_TAG}>FUT</span>}
                        <span
                          className="font-mono text-xs leading-4 font-medium break-all"
                          title={r.symbol}
                        >
                          {r.symbol}
                        </span>
                      </div>
                      <div className="min-w-0 max-sm:col-start-2 max-sm:row-start-2 max-sm:self-center">
                        <div className="mt-0.5 font-mono text-xs leading-4 text-text-3">
                          <span className="whitespace-nowrap">Lot size: {r.lotSize}</span> ·{' '}
                          <span className="whitespace-nowrap">Qty: {r.lots * r.lotSize}</span>
                        </div>
                        {result && (
                          <div className="mt-0.5 flex items-center gap-1 text-xs leading-4">
                            {result.status === 'success' ? (
                              <>
                                <CheckCircle2 className="size-3 text-profit" />
                                <span className="min-w-0 font-mono text-profit [overflow-wrap:anywhere]">
                                  #{result.orderid}
                                </span>
                              </>
                            ) : (
                              <>
                                <XCircle className="size-3 text-loss" />
                                <span
                                  className="min-w-0 text-loss [overflow-wrap:anywhere]"
                                  title={result.message}
                                >
                                  {result.message || 'Failed'}
                                </span>
                              </>
                            )}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Lots — user edits lots; contract qty = lots × lotSize
                        is computed at payload build time. */}
                    <TypedNumberInput
                      aria-label={`Lots for ${r.symbol}`}
                      aria-invalid={needsLots}
                      aria-describedby={needsLots ? lotsErrorId : undefined}
                      min={1}
                      step={1}
                      value={r.lots}
                      take={(text) => {
                        const lots = wholeSize(text)
                        updateRow(r.legId, { lots })
                        return lots
                      }}
                      disabled={submitting || !!results || !r.include}
                      className="h-11 text-right font-mono text-sm max-sm:col-start-3 max-sm:row-start-2 md:h-8"
                    />

                    {/* Price (disabled for MARKET) — snapped to the leg's
                        tick size on blur so users never see floating-point
                        drift like 185.85000000000002. */}
                    <Input
                      type="number"
                      aria-label={`Limit price for ${r.symbol}`}
                      aria-invalid={needsPrice}
                      aria-describedby={needsPrice ? priceErrorId : undefined}
                      min={0}
                      step={r.tickSize}
                      value={r.price ?? ''}
                      onChange={(e) => updateRow(r.legId, { price: Number(e.target.value) || 0 })}
                      onBlur={(e) => {
                        const snapped = roundToTick(Number(e.target.value) || 0, r.tickSize)
                        updateRow(r.legId, { price: snapped })
                      }}
                      disabled={submitting || !!results || pricetype !== 'LIMIT' || !r.include}
                      placeholder={pricetype === 'MARKET' ? 'MKT' : '0.00'}
                      className="h-11 text-right font-mono text-sm max-sm:col-start-4 max-sm:row-start-2 md:h-8"
                    />
                    {needsLots && (
                      <span
                        id={lotsErrorId}
                        role="alert"
                        className="col-span-full text-xs leading-4 text-loss"
                      >
                        This leg has no size. Enter its lots, or take its tick away.
                      </span>
                    )}
                    {needsPrice && (
                      <span
                        id={priceErrorId}
                        role="alert"
                        className="col-span-full text-xs leading-4 text-loss"
                      >
                        {/* SUDARSHAN v0.26.0: what to do, across the row ("<code>: price is outside
                            the supported tick range" before, a word a line in the tick box's 32 px).
                            The row itself names the leg. */}
                        This leg has no limit price it can be sent with. Enter one above 0, or
                        choose MKT.
                      </span>
                    )}
                  </div>
                )
              })
            )}
          </div>
        </div>

        <DialogFooter className="sm:items-center sm:justify-between">
          <div className="font-mono text-xs text-text-3 max-sm:text-center">
            {includedRows.length} of {rows.length} legs selected
          </div>
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center">
            <Button
              variant="outline"
              className={SHEET_BUTTON}
              onClick={() => onOpenChange(false)}
              disabled={submitting}
            >
              {results ? 'Close' : 'Cancel'}
            </Button>
            <Button
              className={SHEET_BUTTON}
              onClick={handleExecute}
              disabled={!canSubmit || !!results}
            >
              <Send />
              {submitting ? 'Placing…' : `Execute (${includedRows.length})`}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
