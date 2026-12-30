import { useEffect } from 'react'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { useThemeStore } from '@/stores/themeStore'
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'
import { answerGoLive, drawsGoLive, useGoLive } from './goLive'

/** E50: "Switch to Live?", once for the whole app. */
export function GoLiveQuestion() {
  const asked = useGoLive((state) => state.asked)
  // The second tap of a double tap on the switch never lands on an answer (rules file).
  const guard = useOpenGuard(asked)
  useEffect(drawsGoLive, [])
  // Another device has gone Live meanwhile: there is nothing left to ask, and "Stay in Analyze"
  // would not be true.
  const live = useThemeStore((state) => state.appMode === 'live')
  useEffect(() => {
    if (asked && live) answerGoLive(false)
  }, [asked, live])
  return (
    <AlertDialog
      open={asked}
      onOpenChange={(open) => {
        if (!open) answerGoLive(false)
      }}
    >
      <AlertDialogContent
        {...guard.handlers}
        data-settling={guard.settling ? '' : undefined}
        data-mode-question="" // it does not hold back a turn made elsewhere (turn.ts)
      >
        <AlertDialogHeader>
          <AlertDialogTitle>Switch to Live?</AlertDialogTitle>
          <AlertDialogDescription asChild>
            <div className="space-y-3">
              <p>From then on an order goes to your broker, with real money.</p>
              <ul className="list-disc space-y-1 pl-5">
                <li>Your other phones and computers switch too.</li>
                <li>Orders from TradingView, a script or Flow go to your broker as well.</li>
                <li>What you hold in the sandbox stays there.</li>
              </ul>
            </div>
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="min-h-12">Stay in Analyze</AlertDialogCancel>
          <AlertDialogAction className="min-h-12" onClick={() => answerGoLive(true)}>
            Switch to Live
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
