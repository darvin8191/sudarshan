// SUDARSHAN D27 (M7.1): the mutual funds held at Upstox, read-only, below the shares. Units, cost, value
// at the NAV with its day, and gain, as Upstox gives them. No fund: nothing is drawn. When Upstox did
// not give them the service's own sentence stands here, and the shares above are as they were.

import { Signed } from '../Signed'
import { dayText, priceText, quantityText, rupeesText } from '../tab/format'
import type { UpstoxFund, UpstoxPart } from '../types'
import { fundNow, fundTotals, navWords } from './fundMath'
import { CARD, CHIP, Figure, PartNote, ReadStamp } from './parts'

export const FUNDS_TITLE = 'Mutual funds at Upstox'
const NOT_GIVEN = 'Not given by Upstox'
const QUIET = 'text-sm text-[color:var(--text-secondary)]'

/** "At the NAV of 23 Oct 2026". */
const atTheNav = (rows: readonly UpstoxFund[]) => `At the ${navWords(rows).replace(/^the /, '')}`

function plural(count: number, one: string): string {
  return `${count} ${one}${count === 1 ? '' : 's'}`
}

export function MutualFunds({ part }: { part: UpstoxPart<UpstoxFund[]> | undefined }) {
  const rows = part?.data
  if (!part || (rows && rows.length === 0)) return null
  if (!rows) {
    if (!part.note) return null
    return (
      <section aria-label={FUNDS_TITLE} className={`${CARD} flex flex-col gap-1 px-4 py-3.5`}>
        <h3 className="text-base font-bold">{FUNDS_TITLE}</h3>
        <p className={QUIET} aria-live="polite">
          {part.note}
        </p>
      </section>
    )
  }
  const now = rows.map(fundNow)
  const totals = fundTotals(now)
  return (
    <section aria-label={FUNDS_TITLE} className="flex flex-col gap-2">
      <h3 className="px-1 pt-1 text-base font-bold">{FUNDS_TITLE}</h3>
      <PartNote part={part} />
      <div className={`${CARD} flex flex-col gap-3 px-4 py-3.5`}>
        <dl className="grid grid-cols-2 gap-3">
          <Figure
            label="Value"
            note={
              totals.noNav > 0 && totals.valuePaise !== null
                ? `Without ${plural(totals.noNav, 'fund')} Upstox gives no NAV for`
                : atTheNav(rows)
            }
          >
            {totals.valuePaise === null ? (
              <span className="text-base text-[color:var(--text-secondary)]">Not known</span>
            ) : (
              rupeesText(totals.valuePaise)
            )}
          </Figure>
          <Figure
            label="Gain"
            note={
              totals.costPaise === null
                ? undefined
                : `Cost ${rupeesText(totals.costPaise)}${
                    totals.noCost > 0
                      ? `, without ${plural(totals.noCost, 'fund')} it is not known for`
                      : ''
                  }`
            }
          >
            {totals.gainPaise === null ? (
              <span className="text-base text-[color:var(--text-secondary)]">Not known</span>
            ) : (
              <Signed
                paise={totals.gainPaise}
                pct={totals.gainPct}
                className="flex-col items-start gap-0"
              />
            )}
          </Figure>
        </dl>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-[color:var(--text-tertiary)]">
            A NAV changes once a day, not with ticks.
          </span>
          <ReadStamp at={part.read_at} />
        </div>
      </div>
      <ul className="flex flex-col gap-2">
        {rows.map((row, at) => (
          // Two folios of one fund are two rows with one name, and the list keeps Upstox's order.
          <li key={at} className={`${CARD} flex flex-col gap-2 px-4 py-3`}>
            <div className="flex flex-col gap-0.5">
              <span className="text-base font-bold break-words">{row.name}</span>
              <span className={QUIET}>
                {quantityText(row.qty_u)} units ·{' '}
                {row.avg_price_u ? `avg ${priceText(row.avg_price_u)}` : 'no buying price'}
              </span>
            </div>
            {(row.folio || row.pledged_qty_u) && (
              <span className="flex flex-wrap gap-1.5">
                {row.folio && <span className={CHIP}>Folio {row.folio}</span>}
                {row.pledged_qty_u ? (
                  <span className={CHIP}>Pledged {quantityText(row.pledged_qty_u)}</span>
                ) : null}
              </span>
            )}
            <span className="grid grid-cols-2 gap-2 text-sm">
              <span className="flex flex-col">
                <span className="text-xs font-semibold text-muted-foreground">Value</span>
                <span className="font-semibold">
                  {now[at].valuePaise === null
                    ? NOT_GIVEN
                    : rupeesText(now[at].valuePaise as number)}
                </span>
                {row.last_price_u !== null && (
                  <span className="text-xs text-[color:var(--text-tertiary)]">
                    NAV {priceText(row.last_price_u)}
                    {row.nav_day !== null && ` of ${dayText(row.nav_day)}`}
                  </span>
                )}
              </span>
              <span className="flex flex-col">
                <span className="text-xs font-semibold text-muted-foreground">Gain</span>
                {now[at].gainPaise === null ? (
                  <span className="text-[color:var(--text-secondary)]">Not known</span>
                ) : (
                  <Signed paise={now[at].gainPaise as number} pct={now[at].gainPct} />
                )}
                {now[at].costPaise !== null && (
                  <span className="text-xs text-[color:var(--text-tertiary)]">
                    Cost {rupeesText(now[at].costPaise as number)}
                  </span>
                )}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** The funds' line in the Holdings total, and both together. */
export function FundsInTotal({
  part,
  sharesPaise,
}: {
  part: UpstoxPart<UpstoxFund[]> | undefined
  sharesPaise: number
}) {
  const rows = part?.data ?? []
  const worth = fundTotals(rows.map(fundNow)).valuePaise
  if (worth === null) return null
  const line = 'flex flex-wrap items-baseline justify-between gap-x-3 text-sm'
  return (
    <div
      data-testid="funds-in-total"
      className="flex flex-col gap-1 border-t border-[color:var(--divider)] pt-2.5"
    >
      <p className={line}>
        <span className="min-w-0">
          Mutual funds
          <span className="text-[color:var(--text-secondary)]">, {navWords(rows)}</span>
        </span>
        <span className="ml-auto font-semibold whitespace-nowrap">{rupeesText(worth)}</span>
      </p>
      <p className={`${line} font-semibold`}>
        <span>Shares and mutual funds</span>
        <span className="ml-auto whitespace-nowrap">{rupeesText(sharesPaise + worth)}</span>
      </p>
    </div>
  )
}
