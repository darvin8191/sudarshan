// SUDARSHAN (M17.9, U8): the AI assistant on the System page. Whether it is on, which app is
// connected and since when, when it last read and what, what it may read, and Disconnect, which
// ends every sign-in at once. Server: blueprints/sudarshan_system.py, sudarshan/assistant/link.py.
import { useQueryClient } from '@tanstack/react-query'
import { Bot, ChevronDown, CircleCheck, Link2, Loader2, TriangleAlert, Unplug } from 'lucide-react'
import { useState } from 'react'
import { type AssistantState, systemApi } from '@/api/system'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Copy } from '@/sudarshan/automation/Copy'
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'
import { Card, LevelMark } from './parts'
import { whenOf } from './words'

export const SYSTEM_STATUS_KEY = ['sudarshan-system-status'] as const

/** Who is connected and when it last read, in a sentence or two. */
export function connectionWords(assistant: AssistantState): string {
  if (assistant.connected === undefined) return ''
  if (assistant.connected === null) {
    return 'Whether an AI app is connected could not be read just now.'
  }
  if (!assistant.connected) return 'No AI app is connected.'
  const apps = (assistant.apps ?? [])
    .map((app) => {
      const since = app.since_ms ? whenOf(app.since_ms / 1000) : ''
      return since ? `${app.name} (since ${since})` : app.name
    })
    .join(', ')
  if (!assistant.running) {
    return `Signed in from before: ${apps}. It opens nothing while the assistant is off.`
  }
  const last = assistant.last_read
  const read = last
    ? `Last read ${whenOf(last.at_ms / 1000)}: ${last.what}.`
    : 'It has read nothing yet.'
  return `Connected: ${apps}. ${read}`
}

/** The first time: where the address goes. Only while it is on and nothing is connected. */
function HowToConnect({ address }: { address: string }) {
  return (
    <div className="flex flex-col gap-2 text-[0.875rem] leading-snug">
      <p>
        To connect Claude: in Claude's settings open Connectors, add a custom connector with this
        address, then approve it on the page SUDARSHAN shows you.
      </p>
      <code className="break-all rounded-xl border px-3 py-2 text-[0.8125rem]">{address}</code>
      <Copy text={address} what="the address" />
    </div>
  )
}

function WhatItReads({ reads }: { reads: string[] }) {
  return (
    <details className="group">
      <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-2 text-[0.9375rem] font-semibold">
        What it can read
        <ChevronDown
          aria-hidden="true"
          className="size-5 shrink-0 transition-transform group-open:rotate-180"
        />
      </summary>
      <ul className="flex list-disc flex-col gap-1 pb-2 pl-5 text-[0.875rem] leading-snug">
        {reads.map((sentence) => (
          <li key={sentence}>{sentence}</li>
        ))}
      </ul>
      <p className="text-[0.875rem] leading-snug text-[color:var(--text-secondary)]">
        It has no way to place, change or cancel an order, change a setting or send a message.
      </p>
    </details>
  )
}

export function AssistantCard({ assistant }: { assistant: AssistantState }) {
  const queryClient = useQueryClient()
  const [asking, setAsking] = useState(false)
  const [sending, setSending] = useState(false)
  const [answer, setAnswer] = useState<{ ok: boolean; message: string } | null>(null)
  const guard = useOpenGuard(asking)
  const connection = connectionWords(assistant)
  const reads = assistant.reads ?? []

  const disconnect = async () => {
    if (sending) return
    setSending(true)
    try {
      setAnswer(await systemApi.disconnect())
    } catch {
      setAnswer({
        ok: false,
        message:
          'SUDARSHAN could not confirm this. Turn on the kill switch on the Risk page: it ends the assistant too.',
      })
    } finally {
      setSending(false)
      setAsking(false)
      queryClient.invalidateQueries({ queryKey: SYSTEM_STATUS_KEY })
    }
  }

  return (
    <Card title="AI assistant" icon={<Bot aria-hidden="true" className="size-5" />}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-[0.9375rem] leading-snug">{assistant.words}</p>
        <LevelMark level={assistant.running ? 'fine' : assistant.switched_on ? 'warning' : 'off'} />
      </div>
      {connection && (
        <p
          className="flex items-start gap-2 text-[0.9375rem] leading-snug"
          data-testid="connection"
        >
          <Link2 aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span className="min-w-0 break-words">{connection}</span>
        </p>
      )}
      {assistant.running && assistant.connected === false && assistant.address && (
        <HowToConnect address={assistant.address} />
      )}
      {assistant.switched_on && !assistant.approval_required && (
        <p className="flex items-start gap-2 text-[0.875rem]">
          <TriangleAlert
            aria-hidden="true"
            className="mt-0.5 size-4 shrink-0 text-[color:var(--warning-text)]"
          />
          A new AI client would be approved without asking you. Set MCP_OAUTH_REQUIRE_APPROVAL=True
          in OpenAlgo's settings.
        </p>
      )}
      {assistant.switched_on && reads.length > 0 && <WhatItReads reads={reads} />}
      <p className="text-[0.875rem] text-[color:var(--text-secondary)]">
        Disconnect ends every AI connection at once, also while the kill switch is off or checks the
        sandbox only. Nothing comes back by itself: you connect and approve again.
      </p>
      {answer && (
        <output
          role={answer.ok ? 'status' : 'alert'}
          className={answer.ok ? 'flex items-start gap-2 text-[0.9375rem]' : 'sd-risk-note'}
        >
          {answer.ok ? (
            <CircleCheck
              aria-hidden="true"
              className="mt-0.5 size-5 shrink-0 text-[color:var(--live-ink)]"
            />
          ) : (
            <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          )}
          <span>{answer.message}</span>
        </output>
      )}
      <Button
        variant="destructive"
        className="h-12 text-base"
        onClick={() => setAsking(true)}
        aria-haspopup="dialog"
      >
        <Unplug aria-hidden="true" className="size-5" />
        Disconnect the assistant
      </Button>
      <AlertDialog open={asking} onOpenChange={(open) => !sending && setAsking(open)}>
        <AlertDialogContent
          {...guard.handlers}
          data-settling={guard.settling ? '' : undefined}
          onEscapeKeyDown={(event) => sending && event.preventDefault()}
        >
          <AlertDialogHeader>
            <AlertDialogTitle>Disconnect the assistant?</AlertDialogTitle>
            <AlertDialogDescription>
              Every AI connection to SUDARSHAN ends now. To use the assistant again you connect it
              again in Claude and approve it.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="h-12" disabled={sending}>
              Keep connected
            </AlertDialogCancel>
            <Button variant="destructive" className="h-12" onClick={disconnect} disabled={sending}>
              {sending ? (
                <Loader2 aria-hidden="true" className="size-5 animate-spin" />
              ) : (
                <Unplug aria-hidden="true" className="size-5" />
              )}
              {sending ? 'Disconnecting' : 'Disconnect'}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  )
}
