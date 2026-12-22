/**
 * A position converted from Intraday to a product that is kept (M6.9), free of React: which positions
 * it is offered for, what is asked of the server (`POST /sudarshan/books/api/convert`,
 * sudarshan/books/convert.py), and its words. The server reads the books again and decides; nothing
 * here sends anything.
 */
import {
  answeredHeld,
  appAnswered,
  refusalReason,
  thrownOutcome,
} from '@/sudarshan/books/sendOutcome'
import { formatRupees } from '@/sudarshan/dashboard/format'

/** What an Intraday position becomes, by exchange. */
const KEPT: Readonly<Record<string, 'NRML' | 'CNC'>> = {
  NFO: 'NRML',
  BFO: 'NRML',
  NSE: 'CNC',
  BSE: 'CNC',
}
export type Kept = 'NRML' | 'CNC'

/** "NRML (carry forward)", "Delivery (CNC)". */
export const KEPT_NAME: Readonly<Record<Kept, string>> = {
  NRML: 'NRML (carry forward)',
  CNC: 'Delivery (CNC)',
}

/**
 * The product this position can be converted to, or null when it cannot: only an open Intraday
 * position, and of shares only ones that were bought.
 */
export function keptProduct(position: {
  exchange: string
  product: string
  quantity: number | string
}): Kept | null {
  const quantity = Number(position.quantity) || 0
  const kept = KEPT[position.exchange.toUpperCase()]
  if (!kept || position.product.toUpperCase() !== 'MIS' || quantity === 0) return null
  return kept === 'CNC' && quantity < 0 ? null : kept
}

/** The quantity typed, when it can be converted: whole lots, no more than is held. */
export function readQuantity(typed: string, held: number, lot: number): number | null {
  const words = typed.replace(/,/g, '').trim()
  if (!/^\d+$/.test(words)) return null
  const quantity = Number(words)
  return quantity > 0 && quantity <= held && quantity % Math.max(1, lot) === 0 ? quantity : null
}

export interface MarginFigures {
  /** What it needs in the product it becomes; null when it could not be read. */
  needed: number | null
  /** What it needs now, as Intraday. */
  now: number | null
  available: number | null
}

/** The margin line: what the kept product needs beside what is held for it now. */
export function marginWords(
  kept: Kept,
  { needed, now, available }: MarginFigures,
  sandbox: boolean
): { text: string; short: boolean } {
  const name = kept === 'CNC' ? 'Delivery' : 'NRML'
  const funds = `Available${sandbox ? ' in the sandbox' : ''} ${available === null ? 'not read' : formatRupees(available)}.`
  if (needed === null) return { text: `Margin as ${name} not read. ${funds}`, short: false }
  const first = `As ${name} it needs ${formatRupees(needed)}.`
  if (now === null) return { text: `${first} ${funds}`, short: false }
  const more = Math.round((needed - now) * 100) / 100
  const change =
    more > 0
      ? `As MIS it needs ${formatRupees(now)}, so about ${formatRupees(more)} more.`
      : 'That is no more than it needs now.'
  return { text: `${first} ${change} ${funds}`, short: available !== null && more > available }
}

/** A stop or a target that stays in MIS, as the server names it. */
export interface LeftOrder {
  kind: 'stop' | 'target'
  quantity: number
}

/** What the server said became of it. */
export type Conversion =
  | { outcome: 'converted' | 'accepted'; message: string; left: LeftOrder[] }
  | { outcome: 'refused' | 'unconfirmed'; message: string; left: LeftOrder[] }

export const CONVERT_NOT_SENT = 'Nothing was converted. Reload the page and try again.'
export const CONVERT_LOST =
  'No answer came: this conversion may still be going through. Look at Positions in a minute, here and in the Upstox app, before converting it again.'

function leftOf(body: unknown): LeftOrder[] {
  const left = (body as { left?: unknown } | null | undefined)?.left
  if (!Array.isArray(left)) return []
  return left.flatMap((each) => {
    const row = each as { kind?: unknown; quantity?: unknown }
    return (row?.kind === 'stop' || row?.kind === 'target') && typeof row.quantity === 'number'
      ? [{ kind: row.kind, quantity: row.quantity }]
      : []
  })
}

/** The answer, read whole: one that is not the server's own is never read as done or as refused. */
export function readConversion(body: unknown): Conversion {
  const said = appAnswered(body) ? (body as { outcome?: unknown; message?: unknown }) : null
  const message = typeof said?.message === 'string' ? said.message.trim() : ''
  if (message && (said?.outcome === 'converted' || said?.outcome === 'accepted'))
    return { outcome: said.outcome, message, left: leftOf(body) }
  if (message && answeredHeld(body) === null && said?.outcome === 'refused')
    return { outcome: 'refused', message, left: [] }
  return { outcome: 'unconfirmed', message: message || CONVERT_LOST, left: leftOf(body) }
}

/** The same for a send that threw: a refusal is the server's own, before anything was sent. */
export function thrownConversion(error: unknown, body: unknown): Conversion {
  if (thrownOutcome(error) === 'refused')
    return { outcome: 'refused', message: refusalReason(error) ?? CONVERT_NOT_SENT, left: [] }
  const said = readConversion(body)
  return said.outcome === 'unconfirmed'
    ? said
    : { outcome: 'unconfirmed', message: CONVERT_LOST, left: [] }
}

/** What to do about the orders that did not follow; null when there is none. */
export function leftWords(left: readonly LeftOrder[]): string | null {
  if (left.length === 0) return null
  const kinds = [...new Set(left.map((each) => each.kind))].join(' and ')
  return left.length === 1
    ? `Your ${kinds} is still an MIS order. Cancel it in Orders and place a new one.`
    : `Your ${left.length} MIS orders (${kinds}) did not follow. Cancel them in Orders and place new ones.`
}
