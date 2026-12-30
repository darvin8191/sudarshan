import { Fragment } from 'react'
import { contractWords } from '@/sudarshan/dashboard/format'
import { contractDay, isDerivative, symbolBreaks } from '@/sudarshan/watchlist/rows'

/**
 * M20.2 (v0.17.0 phone review L5): the order ticket's symbol, which may break only between its
 * parts ("BANKNIFTY30DEC26" over "58500PE"), never inside one: it read "BANKNIFTY30DEC2658500P"
 * over "E" at 320 px with Larger text. A part wider than the whole line still breaks rather than
 * being cut (`break-words`). Copied or read aloud, it is the symbol as written.
 */
export function TicketSymbol({ symbol, exchange }: { symbol: string; exchange: string }) {
  return (
    <>
      {symbolBreaks(symbol, exchange).map((part, index) => (
        <Fragment key={`${index}:${part}`}>
          {index > 0 && <wbr />}
          {part}
        </Fragment>
      ))}
    </>
  )
}

const IST_YEAR = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric' })

/**
 * SUDARSHAN M20.2 N17.4 (design F11): a dated contract in words, its underlying, strike and call
 * or put, then its expiry: "NIFTY 25,900 CE · 8 Dec", "NIFTY FUT · 29 Dec", with the year when it
 * is not this year's (as the Telegram lines say it). Null for a share, an index or anything that
 * is not a dated contract, which keeps its symbol alone.
 */
export function contractInWords(symbol: string, exchange: string, now = Date.now()): string | null {
  const day = isDerivative(exchange) ? contractDay(symbol, exchange) : null
  if (day === null) return null
  const { name, expiry } = contractWords(symbol)
  if (expiry === null) return null
  const year = day.slice(0, 4)
  return `${name} · ${expiry}${year !== IST_YEAR.format(now) ? ` ${year}` : ''}`
}

/**
 * SUDARSHAN M20.2 N17.4: the symbol in the ticket's title. A contract reads in words, with its
 * code small on a line of its own under them, so the strike and expiry are never read out of a
 * code where a wrong one costs money. The code stays the title's last part, whole and as written;
 * on a short phone screen it is read, not shown (`sd-ticket-code`, theme.css; E47).
 */
export function TicketTitleSymbol({ symbol, exchange }: { symbol: string; exchange: string }) {
  const words = contractInWords(symbol, exchange)
  return (
    <>
      {words && (
        <span data-testid="ticket-contract" className="min-w-0 break-words">
          {words}
        </span>
      )}
      <span
        className={
          words
            ? 'sd-ticket-code min-w-0 basis-full text-muted-foreground font-normal text-xs break-words'
            : 'min-w-0 text-muted-foreground font-normal text-sm break-words'
        }
      >
        <TicketSymbol symbol={symbol} exchange={exchange} />
      </span>
    </>
  )
}
