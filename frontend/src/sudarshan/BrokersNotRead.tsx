/**
 * The two broker pages when the list of brokers could not be read (M1.11): what the server said, or
 * a sentence in its place, with Try again. The owner logs in to Upstox here by hand when the
 * morning's auto-login has failed, and an installed app has no reload button.
 */
import { NotRead } from '@/sudarshan/NotRead'

/** What `api/broker-config.ts` says of an answer without words of its own. */
const WORDLESS = 'That did not work. Try again.'

export function BrokersNotRead({ error, onRetry }: { error: unknown; onRetry: () => unknown }) {
  const said = error instanceof Error ? error.message : ''
  return (
    <NotRead onRetry={onRetry} className="items-start px-0">
      {said && said !== WORDLESS
        ? said
        : 'Your brokers could not be read just now. Try again in a moment.'}
    </NotRead>
  )
}
