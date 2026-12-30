/**
 * The results of the alert form's instrument search (M10.2, D10), in words: "GOLDM 131000 CE" over
 * "MCX · 5 Feb 2027". Two lines each and nothing cut, where the search's three columns cut a
 * contract's symbol before its expiry on a phone; each is a finger's size.
 */
import type { SearchRow } from '@/lib/trading/terminal'
import { cn } from '@/lib/utils'

export function FoundRows({
  rows,
  says,
  selected,
  onSelect,
  onChoose,
}: {
  rows: SearchRow[]
  says: (row: SearchRow) => { title: string; detail: string }
  /** The row the arrow keys stand on. */
  selected: number
  onSelect: (index: number) => void
  onChoose: (row: SearchRow) => void
}) {
  return rows.map((row, index) => {
    const { title, detail } = says(row)
    return (
      <button
        type="button"
        key={`${row.symbol}:${row.exchange}`}
        data-idx={index}
        onClick={() => onChoose(row)}
        onMouseEnter={() => onSelect(index)}
        className={cn(
          'flex min-h-12 w-full flex-col justify-center px-5 py-1.5 text-left outline-none focus-visible:shadow-[inset_0_0_0_2px_var(--color-brand)]',
          index > 0 && 'border-t border-grid',
          index === selected && 'bg-pressed shadow-[inset_2px_0_0_0_var(--color-brand)]'
        )}
      >
        <span className="text-sm font-semibold break-words text-foreground">{title}</span>
        <span className="text-xs break-words text-text-2">{detail}</span>
      </button>
    )
  })
}
