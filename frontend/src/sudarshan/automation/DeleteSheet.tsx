// SUDARSHAN M12.1 (C6): delete one strategy, after a question that says what goes and what stays.
// The server decides whether it may go (control.delete): a position its book still shows, or an
// order that can still fill, keeps it here. The button sends once however it is tapped.
import { useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Loader2, Trash2, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { showToast } from '@/utils/toast'
import { automationApi, LIST_KEY } from './api'
import type { ListAnswer, Strategy } from './types'
import { contractName } from './words'

export function DeleteSheet({
  open,
  onClose,
  strategy,
}: {
  open: boolean
  onClose: () => void
  strategy: Strategy | null
}) {
  const queryClient = useQueryClient()
  const [sending, setSending] = useState(false)
  const [refusal, setRefusal] = useState<string | null>(null)
  const busy = useRef(false)
  useEffect(() => {
    if (open) setRefusal(null)
  }, [open])
  if (!strategy) return null
  const { id, version, name } = strategy
  // A position closed by hand stays on the strategy's note until its next alert: its book says
  // whether it is open.
  const held =
    strategy.held_symbol && strategy.held_book?.quantity !== 0
      ? contractName(strategy.held_symbol)
      : null

  const send = async () => {
    if (busy.current) return
    busy.current = true
    setSending(true)
    setRefusal(null)
    const answer = await automationApi.remove(id, version)
    busy.current = false
    setSending(false)
    // Read again either way: a refusal may mean another screen changed it first.
    void queryClient.invalidateQueries({ queryKey: LIST_KEY })
    if (!answer.ok) return setRefusal(answer.message)
    showToast.success(answer.message)
    onClose()
    queryClient.setQueryData<ListAnswer>(LIST_KEY, (old) =>
      old ? { ...old, strategies: old.strategies.filter((each) => each.id !== id) } : old
    )
  }

  return (
    <BottomSheet
      open={open}
      onOpenChange={(next) => !next && !sending && onClose()}
      title="Delete this strategy?"
      description={name}
      wrap
    >
      <div className="flex flex-col gap-4">
        {held ? (
          <>
            <p className="text-[0.9375rem] leading-snug">
              {name} holds {held}. With {name} gone no alert would close it, so close the position
              first.
            </p>
            <Button asChild variant="outline" className="h-12">
              <Link to="/positions">
                Open Positions
                <ChevronRight aria-hidden="true" className="size-5" />
              </Link>
            </Button>
          </>
        ) : (
          <>
            <p className="text-[0.9375rem] font-medium">{strategy.trades}</p>
            <ul className="flex list-disc flex-col gap-1.5 pl-5 text-[0.9375rem] leading-snug">
              <li>Its alert link stops working at once. Remove its alert in TradingView too.</li>
              <li>It leaves this page for good, and its name can be used again from tomorrow.</li>
              <li>
                Its log is kept, under Deleted strategies, and its trades stay in the journal.
              </li>
            </ul>
            <div className="grid grid-cols-2 gap-3">
              <Button variant="outline" className="h-12" disabled={sending} onClick={onClose}>
                Keep it
              </Button>
              <Button
                variant="destructive"
                className="h-12"
                disabled={sending}
                onClick={() => void send()}
              >
                {sending ? (
                  <Loader2 aria-hidden="true" className="size-5 animate-spin" />
                ) : (
                  <Trash2 aria-hidden="true" className="size-5" />
                )}
                Delete it
              </Button>
            </div>
          </>
        )}
        {refusal && (
          <p role="alert" className="sd-risk-note">
            <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
            {refusal}
          </p>
        )}
      </div>
    </BottomSheet>
  )
}
