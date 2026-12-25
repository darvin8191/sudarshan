// SUDARSHAN v0.26.0 (M7.36): a share whose ISIN changed in a split. Upstox keeps its purchases
// under the old ISIN and lists the sales under the new one, so the tax lots see two shares until
// the owner says they are one. The service offers a pair only where the split and the account's
// own records explain it; the card gives its sentence, both ISINs, one tap to join the two and one
// to keep them apart. The answer is listed under Confirmed and can be changed there, from its
// version. What opens for a change takes no tap for its first half second
// (`watchlist/openGuard.ts`), so a double tap never presses a choice that appeared under the finger.
import { Link2, PencilLine, Unlink2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'
import { joinShare } from '../api'
import { PRIMARY, ProblemLine, SECONDARY } from '../sheets/TabFields'
import { useSend } from '../sheets/useSend'
import { dayText } from '../tab/format'
import type { CaJoin, CaJoinState } from '../types'

const CARD =
  'flex flex-col gap-2 rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]'

/** The pairs that wait for his answer, and the ones he has answered. */
export const offered = (rows: readonly CaJoin[]) => rows.filter((r) => r.state === 'offered')
export const answered = (rows: readonly CaJoin[]) => rows.filter((r) => r.state !== 'offered')

/** Sends one answer: a first one with a retry key, a changed one from its version. */
function useAnswer(row: CaJoin, onDone: () => void) {
  const send = useSend()
  const requestId = useRef(crypto.randomUUID())
  const say = async (state: CaJoinState) => {
    const done = await send.run(() =>
      joinShare({
        id: row.event_id,
        old_isin: row.old_isin,
        new_isin: row.new_isin,
        state,
        ...(row.version === null ? { request_id: requestId.current } : { version: row.version }),
      })
    )
    if (done) onDone()
  }
  return { say, pending: send.pending, problem: send.problem }
}

/** The share, its split's day and the word that says what this card is about. */
function Head({ row }: { row: CaJoin }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
      <span className="flex max-w-full flex-[1_1_0%] flex-col">
        <span className="text-[0.9375rem] font-bold break-words">{row.name ?? row.new_isin}</span>
        {row.ex_day !== null && (
          <span className="text-xs text-[color:var(--text-tertiary)]">
            Split, ex-date {dayText(row.ex_day)}
          </span>
        )}
      </span>
      <span className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full border border-[color:var(--border-strong)] px-2 py-0.5 text-xs font-semibold">
        <Link2 aria-hidden="true" className="size-3.5" />
        New ISIN
      </span>
    </div>
  )
}

function Isins({ row }: { row: CaJoin }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-sm">
      <dt className="text-[color:var(--text-secondary)]">Old ISIN</dt>
      <dd className="font-semibold break-all">{row.old_isin}</dd>
      <dt className="text-[color:var(--text-secondary)]">New ISIN</dt>
      <dd className="font-semibold break-all">{row.new_isin}</dd>
    </dl>
  )
}

/** One pair waiting under To confirm. */
export function JoinOffer({ row, onDone }: { row: CaJoin; onDone: () => void }) {
  const { say, pending, problem } = useAnswer(row, onDone)
  return (
    <article className={CARD} aria-label={`New ISIN of ${row.name ?? row.new_isin}`}>
      <Head row={row} />
      <p className="text-[0.9375rem]">{row.words}</p>
      <Isins row={row} />
      <ProblemLine problem={problem} />
      <button
        type="button"
        className={PRIMARY}
        disabled={pending}
        onClick={() => void say('joined')}
      >
        <Link2 aria-hidden="true" className="size-4" />
        Yes, join them
      </button>
      <button
        type="button"
        className={SECONDARY}
        disabled={pending}
        onClick={() => void say('left')}
      >
        <Unlink2 aria-hidden="true" className="size-4" />
        No, keep them apart
      </button>
    </article>
  )
}

/** One answer under Confirmed, with the other one behind "Change what I said". */
export function JoinAnswer({ row, onDone }: { row: CaJoin; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const { onPointerDownCapture, onClickCapture, onKeyDownCapture } = useOpenGuard(open).handlers
  const { say, pending, problem } = useAnswer(row, () => {
    setOpen(false)
    onDone()
  })
  const joined = row.state === 'joined'
  return (
    <li className="flex flex-col gap-2 py-2.5">
      <Head row={row} />
      <p className="text-sm">{row.words}</p>
      <Isins row={row} />
      {open ? (
        <div
          className="flex flex-col gap-2"
          onPointerDownCapture={onPointerDownCapture}
          onClickCapture={onClickCapture}
          onKeyDownCapture={onKeyDownCapture}
        >
          <ProblemLine problem={problem} />
          <button
            type="button"
            className={PRIMARY}
            disabled={pending}
            onClick={() => void say(joined ? 'left' : 'joined')}
          >
            {joined ? (
              <Unlink2 aria-hidden="true" className="size-4" />
            ) : (
              <Link2 aria-hidden="true" className="size-4" />
            )}
            {joined ? 'Keep the two apart' : 'Join the two'}
          </button>
          <button type="button" className={SECONDARY} onClick={() => setOpen(false)}>
            Keep it as it is
          </button>
        </div>
      ) : (
        <button type="button" className={SECONDARY} onClick={() => setOpen(true)}>
          <PencilLine aria-hidden="true" className="size-4" />
          Change what I said
        </button>
      )}
    </li>
  )
}
