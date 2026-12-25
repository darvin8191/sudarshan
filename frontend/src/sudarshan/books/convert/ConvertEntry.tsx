/**
 * Convert a position (M6.9): Intraday to NRML for a future or an option, Intraday to Delivery for
 * shares that were bought. On the position's own sheet, where the server's setting offers it
 * (`SUDARSHAN_CONVERT_POSITION`, off as shipped).
 *
 * The sheet says what changes, how much of the position (whole, or a part), the margin it needs in
 * the new product beside what it needs now, and which stop or target stays behind, before one tap
 * asks the server once. The server reads the books again, sizes from them and asks Upstox once
 * (sudarshan/books/convert.py); what the sheet then says is what the positions show, never a guess.
 */
import { useQuery } from '@tanstack/react-query'
import { ArrowRightLeft, Minus, Plus, TriangleAlert, Wallet } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { webClient } from '@/api/client'
import { cn } from '@/lib/utils'
import { useOrderFeature } from '@/sudarshan/books/orderFeatures'
import { answerBody } from '@/sudarshan/books/sendOutcome'
import { MARGIN_SETTLE_MS, readAvailable, readMargin } from '@/sudarshan/ticket/MarginLine'
import { contractOf } from '@/sudarshan/watchlist/api'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { describe } from '@/sudarshan/watchlist/rows'
import type { Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import { units } from '../cards/format'
import { closingWords, coverFor, type PositionCover } from '../cards/PositionActions'
import { ACTION, ActionWords, OUTLINED, SANDBOX_SENTENCE } from '../cards/parts'
import {
  type Conversion,
  KEPT_NAME,
  type Kept,
  keptProduct,
  leftWords,
  type MarginFigures,
  marginWords,
  readConversion,
  readQuantity,
  thrownConversion,
} from './convert'

const PATH = '/sudarshan/books/api/convert'
/** The server waits at most 30 s for Upstox and a few more for the positions. */
export const CONVERT_TIMEOUT_MS = 60_000
/** How long after a conversion the positions are read once more. */
export const CONVERTED_REREAD_MS = 2_000

const NOTE = 'text-sm leading-snug font-medium text-[color:var(--text-secondary)]'
const WARN = 'flex items-start gap-1.5 text-sm font-semibold text-[color:var(--warning-text)]'

function requestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function')
    return crypto.randomUUID()
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

/** The margin in both products for this quantity, read when it settles; one read at a time counts. */
function useMargins(
  apiKey: string | null,
  position: Position,
  kept: Kept,
  quantity: number | null
): MarginFigures | 'reading' {
  const [read, setRead] = useState<{ of: number; figures: MarginFigures } | null>(null)
  const { symbol, exchange } = position
  const action = Number(position.quantity) > 0 ? 'BUY' : 'SELL'
  useEffect(() => {
    if (apiKey === null || quantity === null) return
    let current = true
    const timer = setTimeout(async () => {
      const order = {
        symbol,
        exchange,
        action,
        quantity,
        pricetype: 'MARKET',
        price: 0,
        triggerPrice: 0,
      } as const
      const [needed, now, available] = await Promise.all([
        readMargin(apiKey, { ...order, product: kept }),
        readMargin(apiKey, { ...order, product: 'MIS' }),
        readAvailable(apiKey),
      ])
      if (current) setRead({ of: quantity, figures: { needed, now, available } })
    }, MARGIN_SETTLE_MS)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [apiKey, symbol, exchange, action, kept, quantity])
  return read !== null && read.of === quantity ? read.figures : 'reading'
}

function ConvertBody({
  position,
  kept,
  apiKey,
  sandbox,
  cover,
  onDone,
  onClose,
}: {
  position: Position
  kept: Kept
  apiKey: string | null
  sandbox: boolean
  cover: PositionCover
  /** The server has answered, whatever it said: the positions are read again. */
  onDone: (said: Conversion) => void
  onClose: () => void
}) {
  const { symbol, exchange } = position
  const held = Math.abs(Number(position.quantity) || 0)
  const long = Number(position.quantity) > 0
  const contract = useQuery({
    queryKey: ['sudarshan', 'contract', exchange, symbol],
    queryFn: () => contractOf(apiKey ?? '', symbol, exchange),
    enabled: apiKey !== null && kept === 'NRML',
    staleTime: 6 * 60 * 60_000,
    retry: false,
  })
  const lot = kept === 'CNC' ? 1 : (contract.data?.lotSize ?? null)
  const [typed, setTyped] = useState(String(held))
  const quantity = readQuantity(typed, held, lot ?? held)
  const margins = useMargins(apiKey, position, kept, quantity)
  const line = margins === 'reading' ? null : marginWords(kept, margins, sandbox)
  const [sending, setSending] = useState(false)
  const [said, setSaid] = useState<Conversion | null>(null)
  const once = useRef(false)
  const field = useId()

  // The stop and the target the page's own books show working in MIS: they do not follow.
  const entry = coverFor(cover, position)
  const stays = entry
    ? [...entry.answer.stops, ...entry.answer.targets].flatMap((id) => {
        const order = entry.working.get(id)
        return order && String(order.product ?? '').toUpperCase() === 'MIS'
          ? [closingWords(order, entry.remaining.get(id) ?? Number(order.quantity))]
          : []
      })
    : []

  const step = (by: 1 | -1) => {
    const size = lot ?? held
    const from = Math.round((Number(typed.replace(/,/g, '')) || 0) / size)
    setTyped(String(Math.min(held, Math.max(size, (from + by) * size))))
  }
  const send = async () => {
    if (once.current || quantity === null) return // one tap, one conversion, however fast
    once.current = true
    setSending(true)
    let result: Conversion
    try {
      const answer = await webClient.post(
        PATH,
        {
          request: requestId(),
          mode: sandbox ? 'sandbox' : 'live',
          exchange,
          symbol,
          side: long ? 'LONG' : 'SHORT',
          quantity,
        },
        { timeout: CONVERT_TIMEOUT_MS }
      )
      result = readConversion(answer.data)
    } catch (error) {
      result = thrownConversion(error, answerBody(error))
    }
    setSending(false)
    setSaid(result)
    // A refusal changed nothing: the figures can be put right and asked again.
    if (result.outcome === 'refused') once.current = false
    onDone(result)
  }

  const whole = quantity === held
  const button =
    quantity === null
      ? 'Convert'
      : `Convert ${whole && held !== lot ? `all ${units(quantity)}` : units(quantity)}`
  return (
    <div className="flex flex-col gap-3">
      <p className={NOTE}>
        {kept === 'CNC'
          ? 'As Intraday (MIS) Upstox sells these shares before the close. As Delivery they stay yours until you sell them, and their whole value is needed.'
          : 'As Intraday (MIS) Upstox squares it off before the close. As NRML it stays open overnight, until you exit it or it expires.'}
      </p>
      {lot !== null && held > lot ? (
        <div className="flex flex-col gap-1">
          <label
            htmlFor={field}
            className="text-sm font-semibold text-[color:var(--text-secondary)]"
          >
            Quantity to convert, of {units(held)}
            {kept === 'NRML' ? ` (lots of ${units(lot)})` : ''}
          </label>
          <div className="flex gap-2">
            <button
              type="button"
              aria-label={`Lower the quantity by one ${kept === 'NRML' ? 'lot' : 'share'}`}
              disabled={sending}
              onClick={() => step(-1)}
              className={cn(OUTLINED, 'size-12 shrink-0 px-0')}
            >
              <Minus aria-hidden="true" className="size-5" />
            </button>
            <input
              id={field}
              type="text"
              inputMode="numeric"
              enterKeyHint="done"
              autoComplete="off"
              value={typed}
              disabled={sending}
              onChange={(event) => setTyped(event.target.value)}
              className="h-12 min-w-0 flex-1 rounded-[0.875rem] border border-input bg-card px-3 text-center text-base font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
            <button
              type="button"
              aria-label={`Raise the quantity by one ${kept === 'NRML' ? 'lot' : 'share'}`}
              disabled={sending}
              onClick={() => step(1)}
              className={cn(OUTLINED, 'size-12 shrink-0 px-0')}
            >
              <Plus aria-hidden="true" className="size-5" />
            </button>
          </div>
          {quantity === null && (
            <p className={WARN}>
              <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span>
                Enter {kept === 'NRML' ? `whole lots of ${units(lot)}` : 'a whole number of shares'}
                , {units(held)} at most.
              </span>
            </p>
          )}
        </div>
      ) : (
        <p className="text-sm font-semibold">All of it: {units(held)}.</p>
      )}
      <p
        data-convert-margin={line ? 'read' : 'reading'}
        className="flex items-start gap-2 rounded-lg bg-[color:var(--surface-2)] px-3 py-2 text-sm font-medium"
      >
        <Wallet aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
        <span className="min-w-0">
          {line
            ? line.text
            : `Reading the margin it needs as ${kept === 'CNC' ? 'Delivery' : 'NRML'}.`}
        </span>
      </p>
      {line?.short && (
        <p data-convert-short className={WARN}>
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>That is more than is available, so it may be refused.</span>
        </p>
      )}
      {stays.length > 0 && said === null && (
        <div data-convert-stays className={WARN}>
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <p className="min-w-0">
            {stays.length === 1 ? 'This order stays' : 'These orders stay'} in MIS and{' '}
            {stays.length === 1 ? 'does' : 'do'} not follow: {stays.join('; ')}. After converting,
            cancel {stays.length === 1 ? 'it and place a new one' : 'them and place new ones'}.
          </p>
        </div>
      )}
      {said && (
        <p data-convert-said={said.outcome} aria-live="polite" className={WARN}>
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span className="min-w-0">{said.message}</span>
        </p>
      )}
      <p className={NOTE}>
        {sandbox
          ? SANDBOX_SENTENCE
          : `This is asked of Upstox at once. ${kept === 'CNC' ? 'Delivery' : 'NRML'} is not turned back to Intraday from here.`}
      </p>
      <div className="flex gap-2">
        <button type="button" onClick={onClose} className={cn(OUTLINED, 'flex-1')}>
          {said?.outcome === 'unconfirmed' ? 'Close' : 'Keep MIS'}
        </button>
        {said?.outcome !== 'unconfirmed' && (
          <button
            type="button"
            disabled={sending || quantity === null || apiKey === null || lot === null}
            onClick={() => void send()}
            className={cn(
              ACTION,
              'flex-[1.4] bg-primary text-primary-foreground hover:bg-primary/90'
            )}
          >
            <ActionWords sandbox={sandbox}>{sending ? 'Converting' : button}</ActionWords>
          </button>
        )}
      </div>
    </div>
  )
}

export function ConvertEntry({
  position,
  apiKey,
  sandbox,
  cover,
  exitHeld,
  onConverted,
}: {
  position: Position
  apiKey: string | null
  sandbox: boolean
  cover: PositionCover
  /** An exit of the position is on its way: nothing more is offered for it meanwhile. */
  exitHeld: boolean
  /** Reads the page's positions again. */
  onConverted: () => void
}) {
  const offered = useOrderFeature('convert_position', sandbox)
  const [open, setOpen] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const reread = useRef(onConverted)
  reread.current = onConverted
  const kept = keptProduct(position)
  if (!offered || kept === null) return null
  const named = describe(position.symbol, position.exchange)
  const done = (said: Conversion) => {
    if (said.outcome === 'refused') return
    if (said.outcome === 'converted' || said.outcome === 'accepted') {
      // Said where it stays when this sheet goes with its position.
      const next = leftWords(said.left)
      const options = next ? { description: next, duration: 12_000 } : undefined
      if (said.outcome === 'converted') showToast.success(said.message, 'positions', options)
      else showToast.info(said.message, 'positions', options)
      setOpen(false)
    } else showToast.warning(said.message, 'positions')
    reread.current()
    if (timer.current !== null) clearTimeout(timer.current)
    // Not cleared when the sheet goes: a converted position takes its sheet with it.
    timer.current = setTimeout(() => reread.current(), CONVERTED_REREAD_MS)
  }
  return (
    <>
      <button
        type="button"
        aria-haspopup="dialog"
        data-action="Convert"
        disabled={exitHeld}
        onClick={() => setOpen(true)}
        className={cn(OUTLINED, 'w-full')}
      >
        <ArrowRightLeft aria-hidden="true" className="size-4 shrink-0" />
        <ActionWords sandbox={sandbox}>
          Convert to {kept === 'CNC' ? 'Delivery' : 'NRML'}
        </ActionWords>
      </button>
      <BottomSheet
        open={open}
        onOpenChange={setOpen}
        title={`Convert to ${KEPT_NAME[kept]}`}
        description={`${named.title} · ${Number(position.quantity) > 0 ? 'Bought' : 'Sold'} ${units(Math.abs(Number(position.quantity) || 0))}`}
        wrap
      >
        <ConvertBody
          position={position}
          kept={kept}
          apiKey={apiKey}
          sandbox={sandbox}
          cover={cover}
          onDone={done}
          onClose={() => setOpen(false)}
        />
      </BottomSheet>
    </>
  )
}
