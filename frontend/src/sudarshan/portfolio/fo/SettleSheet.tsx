// SUDARSHAN M7.20 (v0.26.0): the settlement of an expired future or option. SUDARSHAN never
// assumes one: the owner confirms the price from his contract note, 0 for an option that expired
// worthless. It is the contract's own, so it closes it in every tab, and it can be taken back.
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { PortfolioError, settleFo } from '../api'
import { Box } from '../sheets/EntryFields'
import { parsePrice, priceInput } from '../sheets/parse'
import { CHOICE, OFF, PRIMARY, ProblemLine, SECONDARY } from '../sheets/TabFields'
import { useSend } from '../sheets/useSend'
import { PORTFOLIO_KEY } from '../tab/ActivityTab'
import { dayText, priceText } from '../tab/format'
import type { FoContract } from '../types'

/** Indexes settle in cash; a share's contract settles by delivery. */
const INDEXES = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'NIFTYNXT50', 'SENSEX', 'BANKEX']
export const BY_DELIVERY =
  'A share’s contract settles by delivery. Shares you received or gave are an entry of their own in this tab; ask your CA how the two are counted together.'

export interface SettleTarget {
  contract: FoContract
  /** What it last traded at on its last day, to check the settlement against. */
  suggestedU: number | null
}

export function SettleSheet({
  target,
  onClose,
}: {
  target: SettleTarget | null
  onClose: () => void
}) {
  const [text, setText] = useState('')
  const send = useSend()
  const queries = useQueryClient()
  // biome-ignore lint/correctness/useExhaustiveDependencies: a fresh form on each opening only
  useEffect(() => {
    if (target === null) return
    const kept = target.contract.settle_price_u
    setText(kept === null ? '' : priceInput(kept))
    send.clear()
  }, [target?.contract.id])

  if (target === null) return null
  const { contract, suggestedU } = target
  const option = contract.option_type !== 'FUT'
  const price = parsePrice(text)
  const ready = price !== null && (option || price > 0) && !send.pending

  const keep = async (priceU: number | null) => {
    const ok = await send.run(async () => {
      const result = await settleFo({
        id: contract.id,
        version: contract.version,
        price_u: priceU,
      })
      if (!result.enabled)
        throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
    })
    if (!ok) return
    void queries.invalidateQueries({ queryKey: PORTFOLIO_KEY })
    onClose()
  }

  return (
    <BottomSheet
      open
      onOpenChange={(next) => !next && onClose()}
      title="Enter the settlement"
      description={contract.name}
    >
      <form
        className="flex flex-col gap-4 overflow-y-auto px-4 pb-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (ready && price !== null) void keep(price)
        }}
      >
        <p className="text-sm text-[color:var(--text-secondary)]">
          It expired on {dayText(contract.expiry)}. Take the price of one unit from your contract
          note. It closes this contract in every portfolio of yours that has it.
        </p>
        <Box
          label="Settlement price of one unit (₹)"
          value={text}
          onChange={setText}
          disabled={send.pending}
        />
        <div className="flex flex-wrap gap-2">
          {option && (
            <button type="button" className={cn(CHOICE, OFF)} onClick={() => setText('0')}>
              Expired worthless: 0
            </button>
          )}
          {suggestedU !== null && (
            <button
              type="button"
              className={cn(CHOICE, OFF)}
              onClick={() => setText(priceInput(suggestedU))}
            >
              Last price that day: {priceText(suggestedU)}
            </button>
          )}
        </div>
        {suggestedU !== null && (
          <p className="-mt-2 text-xs text-[color:var(--text-tertiary)]">
            The exchange’s settlement can differ from the last price. Check it on your contract
            note.
          </p>
        )}
        {!INDEXES.includes(contract.underlying) && (
          <p className="text-sm text-[color:var(--text-secondary)]">{BY_DELIVERY}</p>
        )}
        <ProblemLine problem={send.problem} />
        <div className="flex gap-2">
          {contract.settle_price_u !== null ? (
            <button
              type="button"
              className={cn(SECONDARY, 'flex-1')}
              disabled={send.pending}
              onClick={() => void keep(null)}
            >
              Take it back
            </button>
          ) : (
            <button type="button" className={cn(SECONDARY, 'flex-1')} onClick={onClose}>
              Cancel
            </button>
          )}
          <button type="submit" className={cn(PRIMARY, 'flex-1')} disabled={!ready}>
            {send.pending ? 'Saving' : 'Confirm'}
          </button>
        </div>
      </form>
    </BottomSheet>
  )
}
