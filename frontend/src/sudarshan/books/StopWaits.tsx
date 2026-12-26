import { Clock } from 'lucide-react'
import { Notice } from '@/components/ui/alert'
import { type ClosesWait, STOP_WAITS } from './approvalWords'

/**
 * Beside the scalping terminal's stops, targets and trails (M6.9): that the close of one that is hit
 * waits for the owner's approval. Nothing at all while such a close goes at once.
 */
export function StopWaits({ why, className }: { why: ClosesWait | null; className?: string }) {
  if (!why) return null
  return (
    <Notice tone="warning" className={className}>
      <Clock aria-hidden="true" className="size-4" />
      <p className="text-sm leading-5 text-foreground">{STOP_WAITS[why]}</p>
    </Notice>
  )
}
