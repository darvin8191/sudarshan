/**
 * Why the quick-order screen offers no Buy just now (D22), and where to go about it. Pure: the
 * facts come in, one sentence comes out, the most pressing first. Exits are never stopped here:
 * they only ever close, and the server judges each one.
 */
import type { RiskState } from '@/api/risk'
import type { AppMode } from '@/stores/themeStore'
import { hhmm, whenWords } from '@/sudarshan/dashboard/marketPhase'
import {
  actsOn,
  dayLocked,
  dayPaused,
  killSwitchOn,
  killSwitchUnread,
} from '@/sudarshan/risk/killSwitch'
import type { PriceState } from './rules'
import { type QuickSettings, reaches } from './setting'

export interface Block {
  why: string
  /** Where the next step is taken. */
  next?: { to: 'risk' } | { to: 'settings' } | { to: 'expiry' }
}

/** What stops every buy on the screen, whatever its strike; null when nothing does. */
export function screenBlock({
  settings,
  mode,
  risk,
  marketOpen,
  opensAt,
  stoppedAt,
  now,
}: {
  settings: Pick<QuickSettings, 'reach'>
  mode: AppMode
  risk: RiskState | null
  marketOpen: boolean | null
  /** When the market opens next, when that is known. */
  opensAt: number | null
  /** The expiry on the screen has stopped trading, and when. */
  stoppedAt: number | null
  now: number
}): Block | null {
  if (!reaches(settings, mode))
    return {
      why: 'Quick order buys in Analyze mode only for now. To buy in Live from here, change it in its settings.',
      next: { to: 'settings' },
    }
  const sandbox = mode === 'analyzer'
  if (actsOn(risk?.stage, sandbox)) {
    if (killSwitchUnread(risk))
      return {
        why: 'The kill switch cannot be read, so new orders are refused until it can. Exits still go.',
        next: { to: 'risk' },
      }
    if (killSwitchOn(risk))
      return {
        why: 'The kill switch is on, so new orders are refused. Exits still go. Resume it on the Risk page to buy again.',
        next: { to: 'risk' },
      }
    if (dayLocked(risk, sandbox))
      return {
        why: 'The daily loss limit has locked new orders for today. Exits still go.',
        next: { to: 'risk' },
      }
    if (dayPaused(risk, sandbox))
      return {
        why: 'Today’s P&L cannot be read, so new orders are paused. Exits still go.',
        next: { to: 'risk' },
      }
  }
  if (stoppedAt !== null)
    return {
      why: `This expiry stopped trading at ${hhmm(stoppedAt)}. Pick the next one.`,
      next: { to: 'expiry' },
    }
  if (marketOpen === false)
    return {
      why: `The market is closed${opensAt === null ? '' : `, and opens ${whenWords(opensAt, now)}`}. Nothing can be bought here until then.`,
    }
  return null
}

/** What stops one side's button only: nobody offers the strike on it, or it has no ask yet. */
export function sideBlock(price: PriceState, quantity: number): string | null {
  if (price.kind === 'none') return 'No ask now'
  return quantity > 0 ? null : 'No lot size'
}
