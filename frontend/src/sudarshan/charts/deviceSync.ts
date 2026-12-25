/**
 * SUDARSHAN M4.18: OpenAlgo's chart sync, only while a device can sign in to read it.
 *
 * OpenAlgo 2.0.4 saves /trading's chart setup and every drawing on it to the server, for its phone
 * and TV apps (`hooks/useChartSync.ts`). While device sign-in is off, as it ships, no app can read
 * that copy, so nothing is sent then: the page asks the server once when it opens, and no answer
 * counts as off. The server refuses a save too while it is off (`blueprints/chart_sync.py`), for a
 * page that was open when it was turned off.
 *
 * SUDARSHAN's own chart documents (`docSync.ts`) are another thing, with a switch of their own.
 */
import { useEffect, useState } from 'react'
import { getChartSyncSummary } from '@/api/chartSync'
import { ChartSyncStore } from '@/lib/trading/chartSyncStore'

/**
 * What changed on the charts while it is off is not listed anywhere. A browser that saved here
 * before keeps a note that anything may have changed, so the first page that finds device sign-in
 * on again compares every part with what it last sent, and sends what differs.
 */
export function compareEverythingNextTime(account: string): void {
  const store = new ChartSyncStore(account, { indexedDB: null })
  const ack = store.ack()
  if (ack) store.setPending({ store_id: ack.store_id, revision: ack.revision, keys: 'all' })
  store.close()
}

/** The account whose charts are kept for devices: null until the server says one can sign in. */
export function useDeviceSyncAccount(account: string | null): string | null {
  const [asked, setAsked] = useState<{ account: string; on: boolean } | null>(null)
  useEffect(() => {
    if (!account) return
    let shown = true
    void getChartSyncSummary().then((summary) => {
      if (!shown || !summary.ok) return
      const on = summary.data.device_sign_in === true
      if (!on) compareEverythingNextTime(account)
      setAsked({ account, on })
    })
    return () => {
      shown = false
    }
  }, [account])
  return asked?.on && asked.account === account ? account : null
}
