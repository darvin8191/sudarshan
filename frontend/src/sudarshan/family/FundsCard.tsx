// SUDARSHAN v0.27.0 (M3.1): the account's funds on the member's Dashboard, there only for a member
// the owner shows funds to (the Funds switch on their card; off for everyone by default). What is
// free to trade, how it is made up and the margin in use, with the time of the read. The amounts
// are hidden with the member's profit and loss, as every amount of the account is: the free
// balance moves with it.
import { ServiceWords } from '@/sudarshan/books/cards/readOnlyParts'
import { formatRupees } from '@/sudarshan/dashboard/format'
import { clockOf } from './bits'
import { type Say, useSay } from './lang'
import { useFamilyMeOptional } from './session'
import { useFamilyBook } from './useBook'
import { wordsOf } from './useSend'

/** Upstox's funds as the portfolio reads them: every amount in paise, absent where it is hidden. */
export interface FundsRow {
  available_paise?: number
  groups?: Array<{
    key: string
    total_paise?: number | null
    lines?: Array<{ key: string; paise?: number }>
  }>
}

const CASH = 'cash_available_to_trade'
const PLEDGE = 'pledge_available_to_trade'
const USED = 'margin_used.total'

const amount = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

/** The lines under the free balance: each only where Upstox gave it and the member may see it. */
export function fundLines(row: FundsRow, say: Say): Array<{ label: string; paise: number }> {
  const groups = row.groups ?? []
  const total = (key: string) =>
    amount(groups.find((group) => group.key === key)?.total_paise ?? null)
  const used = groups
    .flatMap((group) => group.lines ?? [])
    .filter((line) => line.key === USED)
    .map((line) => amount(line.paise))
    .filter((paise) => paise !== null)
  return [
    { label: say('fundsCash'), paise: total(CASH) },
    { label: say('fundsPledge'), paise: total(PLEDGE) },
    { label: say('fundsUsed'), paise: used.length ? used.reduce((a, b) => a + b, 0) : null },
  ].filter((line): line is { label: string; paise: number } => line.paise !== null)
}

function Card() {
  const say = useSay()
  const read = useFamilyBook('funds')
  const book = read.data
  const row = book?.rows[0] as FundsRow | undefined
  const free = amount(row?.available_paise)
  let content = null
  if (!row) {
    content = (
      <p className="text-sm font-medium text-[color:var(--text-secondary)]">
        {read.isPending
          ? say('fundsReading')
          : read.error
            ? wordsOf(read.error, say)
            : (book?.words ?? say('fundsUnread'))}
      </p>
    )
  } else if (free === null) {
    content = (
      <p className="text-sm font-medium text-[color:var(--text-secondary)]">{say('fundsNoPnl')}</p>
    )
  } else {
    content = (
      <>
        <p className="flex flex-col">
          <span
            data-testid="funds-free"
            className="sd-display text-[1.5rem] leading-tight font-bold tabular-nums"
          >
            {formatRupees(free / 100)}
          </span>
          <span className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
            {say('fundsFree')}
          </span>
        </p>
        <dl className="flex flex-col gap-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)] tabular-nums">
          {fundLines(row, say).map((line) => (
            <div key={line.label} className="flex items-center justify-between gap-3">
              <dt>{line.label}</dt>
              <dd className="font-semibold">{formatRupees(line.paise / 100)}</dd>
            </div>
          ))}
        </dl>
      </>
    )
  }
  return (
    <section
      aria-labelledby="sd-family-funds"
      data-testid="funds"
      className="flex flex-col gap-2 rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]"
    >
      <h2 id="sd-family-funds" className="text-[0.84375rem] font-semibold text-muted-foreground">
        {say('fundsTitle')}
      </h2>
      {row && book && <ServiceWords state={book.state} words={book.words} />}
      {content}
      {row && book && book.read_at !== null && (
        <p className="text-xs font-medium text-[color:var(--text-tertiary)]">
          {say('fundsRead', { time: clockOf(book.read_at) })}
        </p>
      )}
    </section>
  )
}

/** The card, for a member the owner shows funds to; for anyone else nothing is there or asked. */
export function FundsCard() {
  const me = useFamilyMeOptional()
  if (!me || me.hidden.includes('funds') || !me.privacy.funds) return null
  return <Card />
}
