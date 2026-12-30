import { Fragment, type ReactNode } from 'react'
import { useThemeStore } from '@/stores/themeStore'

/**
 * E53: a page that shows one book, and only the book of the mode the app is in. Live and the sandbox
 * hold two. When the app turned from one to the other (here, on another device, from Telegram), the
 * page kept the rows of the one before until the new one was read, and for good when it could not
 * be: the sandbox's positions and funds stood under Live as "the last figures". The page starts
 * anew instead, as when it is opened: nothing of the other book, and no question or ticket about it,
 * is left on it.
 */
export function PerMode({ children }: { children: ReactNode }) {
  const mode = useThemeStore((state) => state.appMode)
  return <Fragment key={mode}>{children}</Fragment>
}
