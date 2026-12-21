/**
 * The wide option chain on a phone (v0.25.0, the owner's ask of 15 Dec: "can Options on the phone
 * be automatic?"). On a phone (the app's phone layout, `PHONE_QUERY`, or a phone on its side,
 * `SIDEWAYS_QUERY`) the wide chain's address, `/optionchain`, opens the phone's chain instead
 * (`/options`), on the underlying the address names. The laptop keeps the wide table.
 *
 * The wide table stays one tap away at the phone chain's foot. That link asks for it on purpose
 * (`?wide=1`), and an address that asks for it on purpose is never sent back to the phone chain,
 * a reload included. An exchange the phone chain has no chain for (MCX) stays on the wide table.
 */
import { PHONE_QUERY, SIDEWAYS_QUERY } from '@/sudarshan/chart/usePhoneLayout'
import { foExchange, optionsPath } from './words'

/** The query word that asks for the wide table on purpose. */
export const WIDE_ON_PURPOSE = 'wide'

const UNDERLYING = /^[A-Z0-9&_-]{1,40}$/

/**
 * Whether the screen is a phone now: phone-width, or a phone held on its side (`SIDEWAYS_QUERY`,
 * the chart's own test: wider than 48rem but too short for the wide table, v0.25.0 phone review
 * M4). A browser that cannot say gets the wide layout.
 */
export function phoneWidthNow(): boolean {
  try {
    if (typeof window.matchMedia !== 'function') return false
    return window.matchMedia(PHONE_QUERY).matches || window.matchMedia(SIDEWAYS_QUERY).matches
  } catch {
    return false
  }
}

/**
 * Where `/optionchain` with this query goes on a phone-width screen: the phone chain on the
 * underlying named (`/options/NFO/NIFTY`), a bare `/options` (the chain last used) when none is,
 * or null to stay on the wide table (asked for on purpose, or an exchange with no phone chain).
 */
export function phoneChainPath(search: string): string | null {
  const params = new URLSearchParams(search)
  if (params.get(WIDE_ON_PURPOSE) === '1') return null
  const asked = params.get('exchange')?.trim()
  const exchange = asked ? foExchange(asked) : null
  if (asked && exchange !== 'NFO' && exchange !== 'BFO') return null
  const underlying = params.get('underlying')?.trim().toUpperCase() ?? ''
  return exchange && UNDERLYING.test(underlying) ? optionsPath(exchange, underlying) : '/options'
}

/**
 * The wide table, asked for on purpose from the phone chain, on the same underlying when known;
 * on an exchange alone when that is all there is to say (MCX, which the phone chain has no chain
 * for: v0.25.0 phone review 2, L1).
 */
export function wideChainPath(exchange: string | null, underlying: string | null): string {
  const query = new URLSearchParams()
  if (exchange) query.set('exchange', exchange)
  if (exchange && underlying) query.set('underlying', underlying)
  query.set(WIDE_ON_PURPOSE, '1')
  return `/optionchain?${query}`
}
