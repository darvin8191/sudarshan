/**
 * "Alert on profit or loss" on an open position's own sheet (M10.2 type 4): the way to the alert's
 * form on the Alerts page, with this position picked. A link: nothing is read or sent here.
 */
import { BellPlus } from 'lucide-react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import { OUTLINED } from '@/sudarshan/books/cards/parts'
import type { Position } from '@/types/trading'
import { canWatch } from './position'
import { positionAlertAddress } from './useAlertOverlay'

export function PositionAlertLink({ position }: { position: Position }) {
  if (!canWatch(position)) return null
  return (
    <Link to={positionAlertAddress(position)} className={cn(OUTLINED, 'w-full')}>
      <BellPlus aria-hidden="true" className="size-5" />
      Alert on profit or loss
    </Link>
  )
}
