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
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'

interface LogoutConfirmDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onConfirm: () => void
}

export function LogoutConfirmDialog({ open, onOpenChange, onConfirm }: LogoutConfirmDialogProps) {
  // SUDARSHAN (v0.21.0 phone review L5): it takes no tap for 500 ms after it opens, so the second
  // tap of a double tap on Sign out never lands on an answer (rules file).
  const guard = useOpenGuard(open)
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent {...guard.handlers} data-settling={guard.settling ? '' : undefined}>
        <AlertDialogHeader>
          <AlertDialogTitle>Confirm Logout</AlertDialogTitle>
          <AlertDialogDescription asChild>
            <div className="space-y-3">
              <p>Are you sure you want to logout? Once logged out:</p>
              <ul className="list-disc pl-5 space-y-1">
                <li>All automated orders and running strategies will stop working.</li>
                <li>
                  External signals from TradingView, ChartInk, or any other source will not be
                  processed.
                </li>
                <li>Open positions will remain as-is but will not be managed automatically.</li>
                <li className="font-medium text-destructive">
                  All devices connected to this account will be logged out immediately.
                </li>
              </ul>
            </div>
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
<<<<<<< ours
          {/* SUDARSHAN: both answers are 48 dp touch targets (rules file). */}
          <AlertDialogCancel className="min-h-12">Cancel</AlertDialogCancel>
||||||| base
          <AlertDialogCancel>Cancel</AlertDialogCancel>
=======
          <AlertDialogCancel className="max-md:h-11">Cancel</AlertDialogCancel>
>>>>>>> theirs
          <AlertDialogAction
            onClick={onConfirm}
<<<<<<< ours
            className="min-h-12 bg-destructive text-destructive-foreground hover:bg-destructive/90"
||||||| base
            className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
=======
            className="bg-destructive text-destructive-foreground hover:bg-destructive/90 max-md:h-11"
>>>>>>> theirs
          >
            Yes, Logout
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
