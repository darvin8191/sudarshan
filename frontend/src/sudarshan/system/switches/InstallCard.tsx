import type { InstallStep } from '@/api/switches'
import { Copy } from '@/sudarshan/automation/Copy'
import { Card } from './parts'

/** The server cannot change settings from the phone yet: what that means, and the steps. */
export function InstallCard({ steps }: { steps: InstallStep[] }) {
  return (
    <Card level="h2" title="This server cannot change settings from the phone yet">
      <p className="text-[0.9375rem] leading-snug">
        Everything works as before, and you see below what is on. To change it from here, run{' '}
        {steps.length} commands on the server, once, in an SSH session. The README of this part
        (sudarshan/switches) says what each does and why it is safe.
      </p>
      <details>
        <summary className="inline-flex min-h-12 cursor-pointer items-center font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring">
          Show the steps
        </summary>
        <ol className="flex flex-col gap-5 pt-2">
          {steps.map((step, index) => (
            <li key={step.command} className="flex flex-col gap-2">
              <p className="text-[0.9375rem] font-semibold">
                {index + 1}. {step.text}
              </p>
              <pre className="rounded-xl border bg-[color:var(--surface-2)] p-3 text-[0.75rem] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
                {step.command}
              </pre>
              {step.see && (
                <p className="text-[0.875rem] text-[color:var(--text-secondary)]">
                  You should see: {step.see}.
                </p>
              )}
              <Copy text={step.command} what={`step ${index + 1}`} />
            </li>
          ))}
        </ol>
      </details>
    </Card>
  )
}
