// SUDARSHAN M7.15 (N8.1): the class and sector of one Upstox holding, set from Allocation.
// It saves the owner's own classification (`upstox_classify`): the listed asset the service
// matches the holding to is updated, or made on no tab when there is none. An ETF also has the
// tax paper's choice here, "Equity ETF (taxed like shares)" (v0.26.0, `tax_input_set`), kept
// apart from the class: the bars are not moved by it, and one that is gold, silver, liquid, bond
// or overseas says why it is not offered. Nothing here places or changes an order, and nothing is
// sent to Upstox.
import { useEffect, useId, useRef, useState } from 'react'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { deleteTaxInput, portfolioCall, saveTaxInput } from '../api'
import { FIELD, LABEL, PRIMARY, ProblemLine, SECONDARY } from '../sheets/TabFields'
import { useSend } from '../sheets/useSend'
import {
  ASSET_CLASS_LABELS,
  ASSET_CLASSES,
  type AssetClass,
  EQUITY_ETF_LABEL,
  type TaxEtf,
  type TaxEtfTag,
  type UpstoxHolding,
  type UpstoxHoldingClass,
} from '../types'
import { NO_SECTOR } from './allocation'

/** As long as a sector's name may be (the service's own limit for a name). */
const SECTOR_MAX = 80
export const PICK_CLASS = 'Pick a class from the list.'

export const TAG_NOTE =
  'For the tax paper: its sales then take the share rules. Tick it only if the fund holds Indian shares, and let your CA confirm it.'

/** "Saved. Allocation now counts it under Equity, Energy.", and what the tax paper now does with
 * an ETF whose tag was changed (`was`, the tag before). */
export function savedWords(saved: UpstoxHoldingClass, was?: TaxEtf): string {
  const label = saved.asset_class ? ASSET_CLASS_LABELS[saved.asset_class] : null
  const counts = label
    ? ` Allocation now counts it under ${label}, ${saved.sector || NO_SECTOR.toLowerCase()}.`
    : ''
  const changed = saved.etf && was && (saved.etf.id === null) !== (was.id === null)
  const tax = !changed
    ? ''
    : saved.etf?.id === null
      ? ' The tax paper no longer counts it like shares.'
      : ' The tax paper now counts it as an equity ETF, taxed like shares.'
  return `Saved.${counts}${tax}`
}

/** Put the tag on an ETF or take it off; what stands after it. */
async function setTag(etf: TaxEtf, on: boolean, requestId: string): Promise<TaxEtf> {
  if (!on) {
    if (etf.id !== null && etf.version !== null)
      await deleteTaxInput({ kind: 'equity_etf', id: etf.id, version: etf.version })
    return { ...etf, id: null, version: null }
  }
  const result = await saveTaxInput({
    kind: 'equity_etf',
    row: { isin: etf.isin },
    request_id: requestId,
  })
  const row = result.enabled ? (result.data.row as TaxEtfTag | null) : null
  return row ? { ...etf, id: row.id, version: row.version } : etf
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
  /** `was`: the ETF's tag before the save, when the holding is an ETF. */
  onSaved: (saved: UpstoxHoldingClass, was?: TaxEtf) => void
  onClose: () => void
}) {
  const [assetClass, setAssetClass] = useState<AssetClass | ''>('')
  const [sector, setSector] = useState('')
  // The ETF's tag as it stands on the server, and as the owner has it ticked.
  const [etf, setEtf] = useState<TaxEtf | undefined>(undefined)
  const [tagged, setTagged] = useState(false)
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
    setEtf(current?.etf)
    setTagged(current?.etf?.id != null)
    setUnpicked(false)
    send.clear()
    requestId.current = crypto.randomUUID()
  }, [key])

  const save = async () => {
    if (!row) return
    const retag = etf !== undefined && tagged !== (etf.id !== null)
    if (assetClass === '' && !retag) return setUnpicked(true)
    const text = sector.trim()
    let after = etf
    const sent = await send.run(async () => {
      if (retag && etf) {
        after = await setTag(etf, tagged, `${requestId.current}-etf`)
        setEtf(after) // kept, should the class below fail: Save again then sends only that
      }
      if (assetClass !== '')
        await portfolioCall('upstox_classify', {
          request_id: requestId.current,
          instrument_key: row.instrument_key,
          asset_class: assetClass,
          sector: text || null,
        })
    })
    if (!sent) return
    const saved: UpstoxHoldingClass = {
      instrument_key: row.instrument_key,
      asset_class: assetClass || null,
      sector: assetClass ? text || null : null,
    }
    onSaved(after ? { ...saved, etf: after } : saved, current?.etf)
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
        {etf &&
          (etf.not_equity !== null && etf.id === null ? (
            <p className="rounded-[0.875rem] border border-[color:var(--border-strong)] px-3 py-2 text-sm text-[color:var(--text-secondary)]">
              {etf.words}
            </p>
          ) : (
            <label className="flex min-h-12 items-start gap-3 rounded-[0.875rem] border border-[color:var(--border-strong)] px-3 py-2.5">
              <input
                type="checkbox"
                className="mt-0.5 size-5 shrink-0 accent-[color:var(--brand)]"
                checked={tagged}
                onChange={(event) => setTagged(event.target.checked)}
              />
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-[0.9375rem] font-semibold">{EQUITY_ETF_LABEL}</span>
                <span className="text-xs text-[color:var(--text-secondary)]">
                  {etf.not_equity !== null ? etf.words : TAG_NOTE}
                </span>
              </span>
            </label>
          ))}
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
