import { Clock, Eye, TriangleAlert } from 'lucide-react'
import { cn } from '@/lib/utils'
import { price, useSandbox } from '@/sudarshan/books/cards/parts'
import { covers, useWatchStage } from './stage'
import type { Watch, WatchedPosition } from './types'
import { useWatches, watchOf } from './useWatches'

/** On the list the state is read less often than on an open sheet. */
const LIST_EVERY_MS = 10_000
/** Not a fault: the market is closed, or nothing has traded yet. */
const WAITING = new Set([
  'closed',
  'first_price',
  'next_price',
  'checking',
  'exiting',
  'unconfirmed',
])
/** Not a fault, and not judging a price yet either: the levels are not shown as if kept. */
const NOT_YET: Record<string, string> = {
  first_price: 'Server watch: waiting for the first price today.',
  next_price: 'Server watch: waiting for the next price.',
  checking: 'Server watch: checking your position.',
}

type Words = { text: string; fault: boolean; waiting?: boolean }

/** "Server watch: stop ₹90.00 · target ₹140.00", or that the server is not watching. */
function wordsOf(watch: Watch, unread: boolean, old: boolean): Words {
  const code = watch.status?.code ?? ''
  if (old && !unread) return { text: 'Server watch: asking the server again.', fault: false }
  if (unread || (!watch.status?.ok && !WAITING.has(code))) {
    return { text: 'Server watch: NOT watching. Open for what to do.', fault: true }
  }
  if (code in NOT_YET) return { text: NOT_YET[code], fault: false, waiting: true }
  if (code === 'exiting') return { text: 'Server watch: exit sent. Check Orders.', fault: false }
  if (code === 'unconfirmed') {
    return { text: 'Server watch: exit not confirmed. Check Orders.', fault: true }
  }
  const rupee = (value: number) => `₹${price(value, watch.exchange)}`
  const said = [
    watch.stop_now !== null &&
      `${watch.trailing ? 'trailing stop' : 'stop'} ${rupee(watch.stop_now)}`,
    watch.target !== null && `target ${rupee(watch.target)}`,
    watch.trail &&
      !watch.trailing &&
      watch.starts_at !== null &&
      `trails from ${rupee(watch.starts_at)}`,
  ].filter(Boolean)
  return { text: `Server watch: ${said.join(' · ')}`, fault: false }
}

function Line(position: WatchedPosition & { sandbox: boolean }) {
  const { state, problem, old } = useWatches(true, LIST_EVERY_MS)
  const { open } = watchOf(state, position, position.sandbox)
  if (!open) return null
  const { text, fault, waiting } = wordsOf(open, problem !== null, old)
  const Icon = fault ? TriangleAlert : waiting ? Clock : Eye
  return (
    <span
      data-server-watch={fault ? 'fault' : waiting ? 'waiting' : 'ok'}
      className={cn(
        'flex items-start gap-1.5 text-xs leading-snug',
        fault
          ? 'font-semibold text-[color:var(--warning-text)]'
          : 'font-medium text-[color:var(--text-secondary)]'
      )}
    >
      <Icon aria-hidden="true" className="mt-px size-3.5 shrink-0" />
      <span className="min-w-0">{text}</span>
    </span>
  )
}

/** The server watch on a position's card in the list (M5.20). Nothing, and no read, while off. */
export function WatchLine(position: WatchedPosition) {
  const sandbox = useSandbox()
  const stage = useWatchStage()
  return covers(stage, sandbox) ? <Line {...position} sandbox={sandbox} /> : null
}
