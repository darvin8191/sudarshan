import { useQueryClient } from '@tanstack/react-query'
import { Clock, Eye, Hourglass, Pencil, TriangleAlert, X } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { cn } from '@/lib/utils'
import { units } from '@/sudarshan/books/cards/format'
import { coverFor, type PositionCover } from '@/sudarshan/books/cards/PositionActions'
import { ActionWords, Confirm, Money, OUTLINED, price } from '@/sudarshan/books/cards/parts'
import { rowCovered } from '@/sudarshan/books/coverBooks'
import type { Position } from '@/types/trading'
import { removeWatch, type WatchProblem } from './api'
import { gttName, useClosingGtts } from './gtts'
import { resultAt } from './levels'
import { covers, useWatchStage } from './stage'
import type { Watch, WatchStatus } from './types'
import { useWatches, WATCHES_KEY, watchOf } from './useWatches'
import { WatchSheet } from './WatchSheet'
import { clock, KIND, SAFER, SAFER_IN_SANDBOX, TITLE } from './words'

interface Props {
  position: Position
  /** The last price the sheet shows; null when there is none. */
  ltp: number | null
  apiKey: string | null
  /** Analyze mode: the watch is of the sandbox's position. */
  sandbox: boolean
  /** What rests at Upstox beside it, so the sheet can say when both are set. */
  cover: PositionCover
}

/**
 * The server watch on a position's sheet (M5.20; sudarshan/bracket/README.md): a stop, a target
 * and a trailing stop the server keeps. Nothing at all while `SUDARSHAN_BRACKET` is off, and
 * nothing on a Live position at its sandbox stage. The status line is the server's own and is
 * never remembered: when the state cannot be read, the sheet says so and not "watching".
 */
export function ServerWatch(props: Props) {
  const stage = useWatchStage()
  const { exchange, product, quantity } = props.position
  if (!covers(stage, props.sandbox) || !Number(quantity) || !watchable(exchange, product)) {
    return null
  }
  return <Panel {...props} />
}

/** Shares held for the day or bought for delivery, and futures and options, of NSE and BSE. */
const watchable = (exchange: string, product: string): boolean =>
  exchange === 'NSE' || exchange === 'BSE'
    ? product === 'MIS' || product === 'CNC'
    : (exchange === 'NFO' || exchange === 'BFO') && (product === 'MIS' || product === 'NRML')

const NOTE = 'text-[0.8125rem] leading-snug font-medium text-[color:var(--text-secondary)]'

/** Codes that are neither watching nor a fault: there is nothing to do but wait. */
const QUIET = new Set(['closed', 'first_price', 'next_price', 'checking', 'exiting'])

/** How it is doing, with an icon and in words, never by colour alone. */
function StatusLine({ status }: { status: Pick<WatchStatus, 'code' | 'ok' | 'text' | 'do'> }) {
  const quiet = QUIET.has(status.code)
  const Icon = status.ok
    ? Eye
    : status.code === 'exiting'
      ? Hourglass
      : quiet
        ? Clock
        : TriangleAlert
  return (
    <output
      data-watch={status.code}
      className={cn(
        'flex items-start gap-2 text-[0.9375rem] leading-snug font-semibold',
        status.ok
          ? 'text-[color:var(--info)]'
          : quiet
            ? 'text-foreground'
            : 'text-[color:var(--warning-text)]'
      )}
    >
      <Icon aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
      <span className="min-w-0">
        {status.text}
        {status.do && <span className="block font-medium">{status.do}</span>}
      </span>
    </output>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3">
      <dt className="text-[0.84375rem] font-medium text-[color:var(--text-secondary)]">{label}</dt>
      <dd className="flex flex-wrap items-baseline justify-end gap-x-2 text-[0.9375rem] font-bold">
        {children}
      </dd>
    </div>
  )
}

/** The levels in force, each with what the position would book there. */
function Levels({ watch }: { watch: Watch }) {
  const rupee = (value: number) => `₹${price(value, watch.exchange)}`
  const at = (level: number) => (
    <>
      {rupee(level)}
      <Money
        value={resultAt(watch.side, watch.average_now ?? watch.average, watch.quantity, level)}
        className="text-[0.8125rem]"
      />
    </>
  )
  return (
    <dl className="flex flex-col gap-1.5">
      {watch.stop_now !== null && (
        <Row label={watch.trailing ? 'Trailing stop' : 'Stop'}>{at(watch.stop_now)}</Row>
      )}
      {watch.trail && !watch.trailing && (
        <Row label="Trail">
          {rupee(watch.trail.gap)} behind
          {watch.starts_at !== null && `, from ${rupee(watch.starts_at)}`}
        </Row>
      )}
      {watch.trail && watch.trailing && watch.best !== null && (
        <Row label="Best price">
          {rupee(watch.best)} · {rupee(watch.trail.gap)} behind
        </Row>
      )}
      {watch.target !== null && <Row label="Target">{at(watch.target)}</Row>}
      <Row label="Covers">{units(watch.quantity)}, all you hold</Row>
    </dl>
  )
}

type Beside = Pick<Props, 'position' | 'sandbox' | 'cover' | 'apiKey'>

/** The owner's own orders and GTTs that rest beside it: each can close the position too. */
function Beside({ position, sandbox, cover, apiKey }: Beside) {
  const { gtts, failed } = useClosingGtts(position, apiKey, sandbox)
  const entry = coverFor(cover, position)
  const resting =
    entry?.answer.checked === true &&
    rowCovered(entry, position.product, 'stop') + rowCovered(entry, position.product, 'target') > 0
  const held = Math.abs(Number(position.quantity))
  const his = gtts.filter((gtt) => gtt.quantity <= held)
  const larger = gtts.filter((gtt) => gtt.quantity > held)
  const where = sandbox ? 'in the sandbox' : 'at Upstox'
  const one = resting ? 'your order' : 'your GTT'
  return (
    <>
      {(resting || his.length > 0) && (
        <p className={NOTE}>
          {resting && `Your own closing order also rests ${where}. `}
          {his.map((gtt) => `${gttName(gtt, position.exchange)} also waits ${where}. `)}
          If it is reached first it closes the position and the server sends nothing. If the
          server's level is reached first, the server cancels {one} and then closes the position,
          and Telegram says so. If {one} cannot be cancelled, the server sends nothing beside it and
          tells you to cancel it in Orders.
        </p>
      )}
      {larger.map((gtt) => (
        <p key={gtt.id} className={NOTE}>
          {gttName(gtt, position.exchange)} is for more than you hold, so the server does not cancel
          it. Cancel or change it in Orders: left there it can open a new position.
        </p>
      ))}
      {failed && (
        <p className={NOTE}>
          Your GTTs could not be read just now. If you have one on this contract, look at it in
          Orders.
        </p>
      )}
    </>
  )
}

/** Before the first answer after the page was away: nothing is claimed about now. */
const ASKING = { code: 'checking', ok: false, text: 'Asking the server again.', do: '' }

function Open({
  watch,
  problem,
  old,
  onChange,
  ...beside
}: {
  watch: Watch
  problem: string | null
  old: boolean
  onChange: () => void
} & Beside) {
  const client = useQueryClient()
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [refused, setRefused] = useState<string | null>(null)
  const history = [...watch.happened].reverse()

  const remove = async () => {
    setBusy(true)
    setRefused(null)
    try {
      await removeWatch(watch)
    } catch (error) {
      setRefused((error as WatchProblem).message)
    } finally {
      setBusy(false)
      void client.invalidateQueries({ queryKey: WATCHES_KEY })
    }
  }

  return (
    <>
      {problem !== null ? (
        <StatusLine status={{ code: 'unread', ok: false, text: problem, do: '' }} />
      ) : (
        watch.status && <StatusLine status={old ? ASKING : watch.status} />
      )}
      {problem === null && watch.note && (
        <p className="text-[0.84375rem] font-medium text-[color:var(--warning-text)]">
          {watch.note}
        </p>
      )}
      <Levels watch={watch} />
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          aria-haspopup="dialog"
          disabled={busy || watch.state === 'exiting'}
          onClick={onChange}
          className={OUTLINED}
        >
          <Pencil aria-hidden="true" className="size-4" />
          Change
        </button>
        <button
          type="button"
          aria-haspopup="dialog"
          disabled={busy}
          onClick={() => setAsking(true)}
          className={OUTLINED}
        >
          <X aria-hidden="true" className="size-4" />
          Remove
        </button>
      </div>
      {refused !== null && (
        <p role="alert" className="text-sm font-semibold text-[color:var(--warning-text)]">
          {refused}
        </p>
      )}
      <Beside {...beside} />
      <p className={NOTE}>{KIND}</p>
      {history.length > 0 && (
        <details>
          <summary className="flex min-h-12 cursor-pointer items-center text-[0.84375rem] font-semibold text-[color:var(--brand)] underline underline-offset-2">
            What happened
          </summary>
          <ul className={cn(NOTE, 'flex flex-col gap-1')}>
            {history.map((line) => (
              <li key={`${line.at_ms} ${line.text}`}>
                {clock(line.at_ms)} {line.text}
              </li>
            ))}
          </ul>
        </details>
      )}
      <Confirm
        open={asking}
        title="Stop the server watch?"
        description="The server stops watching this position and sends nothing. The position itself stays open."
        cancelLabel="Keep it"
        confirmLabel="Remove"
        onConfirm={() => void remove()}
        onClose={() => setAsking(false)}
      />
    </>
  )
}

function Panel({ position, ltp, apiKey, sandbox, cover }: Props) {
  const { state, problem, old } = useWatches(true)
  const [sheet, setSheet] = useState<null | 'new' | Watch>(null)
  const { open, ended } = watchOf(state, position, sandbox)
  return (
    <section
      aria-label={TITLE}
      className="flex flex-col gap-2.5 rounded-[0.875rem] border px-3 py-3"
    >
      <h3 className="text-[0.9375rem] leading-tight font-bold">{TITLE}</h3>
      {open ? (
        <Open
          watch={open}
          problem={problem}
          old={old}
          onChange={() => setSheet(open)}
          position={position}
          sandbox={sandbox}
          cover={cover}
          apiKey={apiKey}
        />
      ) : (
        <>
          {problem !== null && (
            <StatusLine status={{ code: 'unread', ok: false, text: problem, do: '' }} />
          )}
          {ended?.ended && (
            <p className={NOTE}>
              {clock(ended.ended.at_ms)} {ended.ended.text}
            </p>
          )}
          <button
            type="button"
            aria-haspopup="dialog"
            disabled={state === null || problem !== null || old}
            onClick={() => setSheet('new')}
            className={cn(OUTLINED, 'w-full')}
          >
            <Eye aria-hidden="true" className="size-5" />
            <ActionWords sandbox={sandbox}>Set stop, target or trail</ActionWords>
          </button>
          <Beside position={position} sandbox={sandbox} cover={cover} apiKey={apiKey} />
          <p className={NOTE}>{sandbox ? SAFER_IN_SANDBOX : SAFER}</p>
        </>
      )}
      {sheet !== null && (
        <WatchSheet
          position={position}
          ltp={ltp}
          apiKey={apiKey}
          sandbox={sandbox}
          editing={sheet === 'new' ? null : sheet}
          onClose={() => setSheet(null)}
        />
      )}
    </section>
  )
}
