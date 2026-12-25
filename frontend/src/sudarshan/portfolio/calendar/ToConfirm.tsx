// SUDARSHAN P7 F4 (M7.36): "To confirm" (design p7 6.3; owner decision 10). A bonus or a split
// never changes a lot by itself: each waits here with the service's sentence on the owner's own
// quantity, a button for the other way round, and one tap to apply it or to leave the lots as
// they are. For one of his own tabs the card shows the entry ready to add, with what the entry
// form's dry run says of it, and writes nothing until he adds it; then it confirms. The same
// choices change a decision from the Calendar's row (`Choices` with its `version`).
import { ArrowLeftRight, Check } from 'lucide-react'
import { useRef, useState } from 'react'
import { decideCorporateAction, portfolioCall } from '../api'
import { Box } from '../sheets/EntryFields'
import { PRIMARY, ProblemLine, SECONDARY } from '../sheets/TabFields'
import { useSend } from '../sheets/useSend'
import { dayText } from '../tab/format'
import type { CaDecided, CaEvent, CaExpected, CaJoin, CaKind, TabInfo } from '../types'
import { entriesFor, typedRatio, UPSTOX_SCOPE, wayOf } from './confirm'
import { KINDS } from './format'
import { JoinOffer, offered } from './Joins'

const CARD = 'rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]'

/**
 * One holding's choices on a bonus or a split: the reading on its quantity, the other way round,
 * apply, or leave the lots as they are. With `version` it changes a decision already made
 * (v0.14.0 verification M3), and the choice that is `current` is not offered again.
 */
export function Choices({
  kind: eventKind,
  eventId,
  expected,
  tab,
  version,
  current,
  onDone,
}: {
  kind: CaKind
  eventId: number
  expected: CaExpected
  tab: TabInfo | undefined
  version?: number
  current?: Pick<CaDecided, 'state' | 'ratio_num' | 'ratio_den'>
  onDone: () => void
}) {
  const [other, setOther] = useState(false)
  const [num, setNum] = useState('')
  const [den, setDen] = useState('')
  const [preview, setPreview] = useState<string[] | null>(null)
  const send = useSend()
  const requestId = useRef(crypto.randomUUID())
  const kind = KINDS[eventKind].word.toLowerCase()
  const ofTab = expected.scope !== UPSTOX_SCOPE
  const where = ofTab ? (expected.name ?? 'your tab') : 'Upstox'
  const way = wayOf(expected, other)
  const ratio = way ?? typedRatio(num, den)
  const entries = ofTab ? entriesFor(eventKind, expected, other) : null
  const appliedNow =
    current?.state === 'applied' &&
    ratio !== null &&
    current.ratio_num === ratio.ratio_num &&
    current.ratio_den === ratio.ratio_den
  const flip = () => {
    setOther((was) => !was)
    setPreview(null)
    send.clear()
  }
  const decide = (state: 'applied' | 'dismissed') =>
    decideCorporateAction({
      id: eventId,
      scope: expected.scope,
      state,
      ratio_num: ratio?.ratio_num ?? 1,
      ratio_den: ratio?.ratio_den ?? 1,
      ...(version === undefined ? { request_id: requestId.current } : { version }),
    })
  const run = async (work: () => Promise<unknown>) => {
    if (await send.run(work)) onDone()
  }
  const look = () =>
    send.run(async () => {
      if (!tab || !entries) return
      const said: string[] = []
      for (const entry of entries) {
        const result = await portfolioCall('activity_create', {
          id: tab.id,
          version: tab.version,
          entry,
          dry_run: true,
          request_id: crypto.randomUUID(),
        })
        if (result.enabled) said.push(result.data.effect.words)
      }
      setPreview(said)
    })
  const addAndConfirm = () =>
    run(async () => {
      if (!tab || !entries) return
      let version = tab.version
      for (const [n, entry] of entries.entries()) {
        const result = await portfolioCall('activity_create', {
          id: tab.id,
          version,
          entry,
          request_id: `${requestId.current.slice(0, 33)}${String(n).padStart(3, '0')}`,
        })
        if (result.enabled) version = result.data.tab_version
      }
      await decide('applied')
    })
  return (
    <li className="flex flex-col gap-2 border-t border-[color:var(--divider)] pt-2.5">
      <h4 className="text-sm font-bold">{where}</h4>
      <p className="text-[0.9375rem]">{way?.words ?? expected.words}</p>
      {expected.held_from === 'trades' && (
        <p className="text-xs text-[color:var(--text-tertiary)]">
          Quantity from Upstox’s trade history: no holdings record reaches this date.
        </p>
      )}
      {way?.fraction && (
        <p className="text-sm text-[color:var(--warning-text)]">
          Part of a share is left over. Enter what the company paid for it in the tab.
        </p>
      )}
      {way === null && !ofTab && (
        <div className="grid grid-cols-2 gap-2">
          <Box
            label={eventKind === 'bonus' ? 'New shares' : 'Shares after'}
            value={num}
            onChange={setNum}
            inputMode="numeric"
          />
          <Box
            label={eventKind === 'bonus' ? 'For every held' : 'For every held before'}
            value={den}
            onChange={setDen}
            inputMode="numeric"
          />
        </div>
      )}
      {preview?.map((line) => (
        <p key={line} className="rounded-[0.875rem] bg-[color:var(--brand-tint)] px-3 py-2 text-sm">
          {line}
        </p>
      ))}
      <ProblemLine problem={send.problem} />
      {ofTab && entries === null ? (
        <p className="text-sm text-[color:var(--text-secondary)]">
          Add this {kind} to {where} by hand in the tab, then confirm it here.
        </p>
      ) : ofTab && preview === null ? (
        <button
          type="button"
          className={PRIMARY}
          disabled={send.pending}
          onClick={() => void look()}
        >
          See the entry to add to {where}
        </button>
      ) : ofTab ? (
        <button type="button" className={PRIMARY} disabled={send.pending} onClick={addAndConfirm}>
          <Check aria-hidden="true" className="size-4" />
          Add to {where} and confirm
        </button>
      ) : appliedNow ? (
        <p className="text-sm text-[color:var(--text-secondary)]">
          This is the reading applied now.
        </p>
      ) : (
        <button
          type="button"
          className={PRIMARY}
          disabled={send.pending || ratio === null}
          onClick={() => run(() => decide('applied'))}
        >
          <Check aria-hidden="true" className="size-4" />
          Yes, apply this {kind}
        </button>
      )}
      {expected.other !== null && (
        <button type="button" className={SECONDARY} disabled={send.pending} onClick={flip}>
          <ArrowLeftRight aria-hidden="true" className="size-4" />
          {other ? 'Back to the first reading' : 'The other way round'}
        </button>
      )}
      {current?.state !== 'dismissed' && (
        <button
          type="button"
          className={SECONDARY}
          disabled={send.pending}
          onClick={() => run(() => decide('dismissed'))}
        >
          Leave my lots as they are
        </button>
      )}
    </li>
  )
}

export function ToConfirm({
  events,
  joins = [],
  tabs,
  onDone,
}: {
  events: readonly CaEvent[]
  /** Shares whose ISIN changed in a split; the ones that wait for an answer come first. */
  joins?: readonly CaJoin[]
  tabs: readonly TabInfo[]
  onDone: () => void
}) {
  const waiting = offered(joins)
  if (events.length === 0 && waiting.length === 0) return null
  return (
    <section aria-label="To confirm" className="flex flex-col gap-3">
      <h3 className="text-base font-bold">To confirm</h3>
      {waiting.map((row) => (
        <JoinOffer key={row.old_isin} row={row} onDone={onDone} />
      ))}
      {events.map((event) => {
        const Icon = KINDS[event.kind].icon
        return (
          <article key={event.id} className={`${CARD} flex flex-col gap-2`}>
            <div className="flex items-start justify-between gap-3">
              <span className="flex min-w-0 flex-col">
                <span className="text-[0.9375rem] font-bold break-words">
                  {event.name ?? event.isin}
                </span>
                <span className="text-xs text-[color:var(--text-tertiary)]">
                  Ex-date {dayText(event.ex_day)}
                </span>
              </span>
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-[color:var(--border-strong)] px-2 py-0.5 text-xs font-semibold">
                <Icon aria-hidden="true" className="size-3.5" />
                {KINDS[event.kind].word}
              </span>
            </div>
            <ul className="flex flex-col gap-2.5">
              {(event.expected ?? []).map((expected) => (
                <Choices
                  key={expected.scope}
                  kind={event.kind}
                  eventId={event.id}
                  expected={expected}
                  tab={tabs.find((t) => t.id === expected.tab_id)}
                  onDone={onDone}
                />
              ))}
            </ul>
          </article>
        )
      })}
    </section>
  )
}
