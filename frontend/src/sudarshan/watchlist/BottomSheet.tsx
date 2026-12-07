import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { useOpenGuard } from './openGuard'

/**
 * A sheet that rises from the bottom of a phone screen: a modal dialog (focus
 * held inside; the close button, Escape or a tap outside closes it) with a
 * white card, an 18px top radius and a 48dp close button. On a wider screen it
 * sits centred at the bottom. It fades in over 160 ms and does not slide
 * (minimal motion); with reduced motion it simply appears.
 *
 * For half a second after it opens, a tap on it or around it does nothing,
 * and its controls look it (`useOpenGuard`): the second tap of a double tap on
 * whatever opened it lands on the sheet, on its Chart, its Add or its Cancel,
 * and must neither set off what sits there nor close the sheet.
 */
export function BottomSheet({
  open,
  onOpenChange,
  title,
  description,
  hiddenDescription,
  aside,
  children,
  className,
  step,
  wrap,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: ReactNode
  description?: ReactNode
  /** Read to a screen reader when there is no visible description, in place of the default. */
  hiddenDescription?: string
  /** Beside the title, before the close button: a figure, a badge. */
  aside?: ReactNode
  children: ReactNode
  className?: string
  /** What the sheet shows, when it swaps one step for another in place: a new step takes the half second again. */
  step?: string
  /**
   * The title and the line under it take two lines each where one would cut them: a contract's
   * strike and CE or PE, a holding's symbol (v0.22.0 phone review M2, M7). Left out: one line.
   */
  wrap?: boolean
}) {
  const guard = useOpenGuard(open, step)
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 animate-[sd-fade-in_160ms_ease-out] bg-black/40" />
        <Dialog.Content
          {...guard.handlers}
          data-settling={guard.settling || undefined}
          className={cn(
            'fixed inset-x-0 bottom-0 z-50 flex max-h-[92dvh] animate-[sd-fade-in_160ms_ease-out] flex-col rounded-t-[1.125rem] border-t bg-card pb-[env(safe-area-inset-bottom)] shadow-[0_-8px_30px_rgb(16_24_40/0.12)] outline-none',
            'md:inset-x-auto md:left-1/2 md:w-[30rem] md:-translate-x-1/2 md:border-x',
            className
          )}
        >
          <span
            aria-hidden="true"
            className="mx-auto mt-2 h-1 w-10 shrink-0 rounded-full bg-[color:var(--border-subtle)]"
          />
          <div className="flex shrink-0 items-start gap-2 pt-1 pr-1 pl-4">
            <div className="flex min-w-0 flex-1 flex-col gap-0.5 pt-2.5">
              <Dialog.Title
                className={cn(
                  'text-lg leading-tight font-bold',
                  wrap ? 'line-clamp-2 [overflow-wrap:anywhere]' : 'truncate'
                )}
              >
                {title}
              </Dialog.Title>
              {description ? (
                <Dialog.Description
                  className={cn(
                    'text-[0.8125rem] font-medium text-[color:var(--text-tertiary)]',
                    wrap ? 'line-clamp-2 [overflow-wrap:anywhere]' : 'truncate'
                  )}
                >
                  {description}
                </Dialog.Description>
              ) : (
                <Dialog.Description className="sr-only">
                  {hiddenDescription ?? 'Details and actions'}
                </Dialog.Description>
              )}
            </div>
            {aside}
            <Dialog.Close className="flex size-12 shrink-0 items-center justify-center rounded-xl text-[color:var(--text-secondary)] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
              <X aria-hidden="true" className="size-6" />
              <span className="sr-only">Close</span>
            </Dialog.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-4 pt-2 pb-4">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
