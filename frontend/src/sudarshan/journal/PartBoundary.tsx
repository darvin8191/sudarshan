// SUDARSHAN review M6 (v0.11.0): one part of the Journal or Reports page, or one card of the
// Dashboard (v0.29.0, `dashboard/CardGuard.tsx`), that fails to draw (an
// answer missing a field, say, while the service and the page are of different releases for a
// moment during a deploy) shows a sentence and Try again in its place, and the rest of the app
// stays. What failed is reported as the app's own boundary reports it, and never shown.
import type { QueryClient, QueryKey } from '@tanstack/react-query'
import { RefreshCw, RotateCw, TriangleAlert } from 'lucide-react'
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { reportClientError } from '@/utils/errorReporter'

export const PART_FAILED =
  'This part of the page could not be shown. Try again, or reload the page.'
/** The same of a part that has a name of its own on the page. */
export const partFailed = (name: string) =>
  `${name} could not be shown. Try again, or reload the page.`

/**
 * For Try again: lets go of the answers under `key` that nothing on the page uses, the one that
 * could not be drawn among them, and asks for the others again. Marked old and kept, that answer
 * would be drawn first and fail again before anything is asked.
 */
export function readAfresh(client: QueryClient, key?: QueryKey): void {
  client.removeQueries({ queryKey: key, type: 'inactive' })
  if (key) void client.invalidateQueries({ queryKey: key })
}

const BUTTON =
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] border border-input bg-card px-4 text-[0.9375rem] font-semibold outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50'

interface Props {
  children: ReactNode
  /** What the part is called on the page, so that the reader knows what is missing. */
  name?: string
  /** What to look at before trying again, for a part from which an order can be sent. */
  note?: string
  /** Asked before the part is drawn again: read its answers afresh. A promise is waited for. */
  onRetry?: () => unknown
}

interface State {
  failed: boolean
  /** Try again was pressed, and what it asked for has not come yet. */
  waiting: boolean
}

export class PartBoundary extends Component<Props, State> {
  state: State = { failed: false, waiting: false }

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    reportClientError({
      message: error.message || 'Render error',
      stack: error.stack,
      component_stack: info.componentStack || undefined,
    })
  }

  /** One press is enough: drawn at once, the part would meet the answer that broke it again. */
  retry = async (): Promise<void> => {
    this.setState({ waiting: true })
    try {
      await this.props.onRetry?.()
    } catch {
      // whoever asked says why it failed; the part is drawn again either way
    }
    this.setState({ failed: false, waiting: false })
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children
    return (
      <div
        role="alert"
        className="rounded-[1.125rem] border bg-card px-4 py-6 text-center shadow-[var(--shadow-card)]"
      >
        <TriangleAlert aria-hidden="true" className="mx-auto mb-2 size-6" />
        <p className="text-base font-bold">
          {this.props.name ? partFailed(this.props.name) : PART_FAILED}
        </p>
        {this.props.note && (
          <p className="mt-1 text-sm text-[color:var(--text-secondary)]">{this.props.note}</p>
        )}
        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          <button
            type="button"
            className={BUTTON}
            disabled={this.state.waiting}
            onClick={() => void this.retry()}
          >
            <RefreshCw
              aria-hidden="true"
              className={this.state.waiting ? 'size-4 animate-spin' : 'size-4'}
            />
            Try again
          </button>
          <button type="button" className={BUTTON} onClick={() => window.location.reload()}>
            <RotateCw aria-hidden="true" className="size-4" />
            Reload the page
          </button>
        </div>
      </div>
    )
  }
}
