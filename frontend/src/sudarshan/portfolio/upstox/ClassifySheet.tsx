// SUDARSHAN M7.15 (N8.1): the class and sector of one Upstox holding, set from Allocation.
// It saves the owner's own classification (`upstox_classify`): the listed asset the service
// matches the holding to is updated, or made on no tab when there is none. Nothing here places
// or changes an order, and nothing is sent to Upstox.
import { useEffect, useId, useRef, useState } from 'react'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { portfolioCall } from '../api'
import { FIELD, LABEL, PRIMARY, ProblemLine, SECONDARY } from '../sheets/TabFields'
import { useSend } from '../sheets/useSend'
import {
  ASSET_CLASS_LABELS,
  ASSET_CLASSES,
  type AssetClass,
  type UpstoxHolding,
  type UpstoxHoldingClass,
} from '../types'
import { NO_SECTOR } from './allocation'

/** As long as a sector's name may be (the service's own limit for a name). */
const SECTOR_MAX = 80
export const PICK_CLASS = 'Pick a class from the list.'

/** "Saved. Allocation now counts it under Equity, Energy." */
export function savedWords(saved: UpstoxHoldingClass): string {
  const label = saved.asset_class ? ASSET_CLASS_LABELS[saved.asset_class] : ''
  return `Saved. Allocation now counts it under ${label}, ${saved.sector || NO_SECTOR.toLowerCase()}.`
}

export function ClassifySheet({
  row,
  current,
  sectors,
  onSaved,
  onClose,
}: {
  /** The holding being classified; null while the sheet is shut. */
  row: Pick<UpstoxHolding, 'instrument_key' | 'name' | 'symbol'> | null
  /** What it has now, if anything. */
  current: UpstoxHoldingClass | undefined
  /** The sectors already in use, offered as the owner types. */
  sectors: readonly string[]
  onSaved: (saved: UpstoxHoldingClass) => void
  onClose: () => void
}) {
  const [assetClass, setAssetClass] = useState<AssetClass | ''>('')
  const [sector, setSector] = useState('')
  const [unpicked, setUnpicked] = useState(false)
  const send = useSend()
  const requestId = useRef('')
  const listId = useId()
  const key = row?.instrument_key ?? null
  // A sheet opened on a holding starts from what that holding has.
  // biome-ignore lint/correctness/useExhaustiveDependencies: the holding opened is the trigger
  useEffect(() => {
    if (key === null) return
    setAssetClass(current?.asset_class ?? '')
    setSector(current?.sector ?? '')
    setUnpicked(false)
    send.clear()
    requestId.current = crypto.randomUUID()
  }, [key])

  const save = async () => {
    if (!row) return
    if (assetClass === '') return setUnpicked(true)
    const text = sector.trim()
    const sent = await send.run(() =>
      portfolioCall('upstox_classify', {
        request_id: requestId.current,
        instrument_key: row.instrument_key,
        asset_class: assetClass,
        sector: text || null,
      })
    )
    if (sent)
      onSaved({ instrument_key: row.instrument_key, asset_class: assetClass, sector: text || null })
  }

  return (
    <BottomSheet
      open={row !== null}
      onOpenChange={(next) => !next && onClose()}
      // The holding is the title, whole (review M7): "Class and sector of ..." cut its symbol.
      title={row?.symbol ?? row?.name ?? ''}
      description={row?.symbol && row.name ? `Class and sector · ${row.name}` : 'Class and sector'}
      wrap
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          void save()
        }}
      >
        <label className="flex flex-col gap-1.5">
          <span className={LABEL}>Class</span>
          <select
            className={FIELD}
            value={assetClass}
            aria-invalid={unpicked || undefined}
            onChange={(event) => {
              setAssetClass(event.target.value as AssetClass | '')
              setUnpicked(false)
            }}
          >
            <option value="">Pick a class</option>
            {ASSET_CLASSES.map((one) => (
              <option key={one} value={one}>
                {ASSET_CLASS_LABELS[one]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5">
          <span className={LABEL}>Sector (leave empty for none)</span>
          <input
            className={FIELD}
            value={sector}
            maxLength={SECTOR_MAX}
            list={listId}
            autoComplete="off"
            onChange={(event) => setSector(event.target.value)}
          />
          <datalist id={listId}>
            {sectors.map((one) => (
              <option key={one} value={one} />
            ))}
          </datalist>
        </label>
        <p className="text-xs font-medium text-[color:var(--text-tertiary)]">
          This is your own note of what the share is. It changes the Allocation bars and the same
          share in your own portfolios; nothing goes to Upstox.
        </p>
        <ProblemLine problem={unpicked ? { message: PICK_CLASS } : send.problem} />
        <div className="grid grid-cols-2 gap-2">
          <button type="button" className={SECONDARY} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className={PRIMARY} disabled={send.pending}>
            {send.pending ? 'Saving' : 'Save'}
          </button>
        </div>
      </form>
    </BottomSheet>
  )
}
