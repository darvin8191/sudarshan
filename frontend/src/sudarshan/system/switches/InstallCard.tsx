import { ExternalLink } from 'lucide-react'
import type { Guide } from '@/api/switches'
import { Card } from './parts'

/**
 * The server does not change settings from the phone: not yet, or its part has stopped. What to do
 * is commands for the server, and no page of the app ever shows one: whoever took the app over
 * could write his own there. The owner reads them at GitHub, at the release he has.
 */
export function InstallCard({ installed, guide }: { installed: boolean; guide: Guide }) {
  const release = guide.release ? `, release ${guide.release}` : ''
  return (
    <Card
      level="h2"
      title={
        installed
          ? 'This server takes no changes from the phone now'
          : 'This server cannot change settings from the phone yet'
      }
    >
      <p className="text-[0.9375rem] leading-snug">
        {installed
          ? 'The part of it that makes them has stopped. Everything else works as before, and you see below what is on. Have the server looked at: step 4 of its README says what is wrong.'
          : 'Everything works as before, and you see below what is on. To change it from here, its part is installed once: four commands, about five minutes in an SSH session. Its README says what each does and why it is safe.'}
      </p>
      {guide.url ? (
        <a
          href={guide.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-12 items-center gap-2 self-start font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ExternalLink aria-hidden="true" className="size-5 shrink-0" />
          Open the README at GitHub{release}
        </a>
      ) : (
        <p className="text-[0.9375rem] leading-snug">
          The README is at GitHub{release}: sudarshan/switches, "Installing it, once".
        </p>
      )}
      <p className="text-[0.875rem] leading-snug text-[color:var(--text-secondary)]">
        Read the commands there and never from a page of the app. This one shows none: if it ever
        does, do not run it.
      </p>
    </Card>
  )
}
