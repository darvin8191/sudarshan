// SUDARSHAN M12.11 (C6): the step in front of "Set to Live". How the strategy did in the Sandbox
// (its alert log, and the journal's result under its name), what is still missing for a sound
// decision, what its orders will be, and the confirm phrase. It informs: a missing thing never
// holds the button back. Only what the server refuses is off, with the server's own reason.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, Loader2, Radio, TriangleAlert } from 'lucide-react'
import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { journalCall } from '@/sudarshan/journal/api'
import { paiseAmount, paiseText } from '@/sudarshan/journal/money'
import { dayOfInstant } from '@/sudarshan/portfolio/days'
import { PhraseInput } from '@/sudarshan/risk/PhraseInput'
import { PHRASE_HINT } from '@/sudarshan/risk/phrase'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { automationApi, FENCE_KEY, keepHeldBook, LIST_KEY, recordKey } from './api'
import { FENCE_WORDS, fenceState } from './fence'
import type { ListAnswer, LiveCheck, RecordAnswer, SandboxRecord, Strategy } from './types'
import { dayText } from './words'

function Part({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <h3 id={id} className="text-[1rem] font-bold">
        {title}
      </h3>
      {children}
    </section>
  )
}

function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-2 text-[0.875rem] leading-snug">
      <dt className="shrink-0 text-[color:var(--text-secondary)]">{label}</dt>
      <dd className="min-w-0 text-right font-semibold break-words">{children}</dd>
    </div>
  )
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** The strategy's closed trades in the Sandbox, as the journal has them under its name. */
function Result({ strategy, since }: { strategy: Strategy; since: number }) {
  const from = dayOfInstant(since)
  const result = useQuery({
    queryKey: [...recordKey(strategy.id), 'result', strategy.name, from],
    queryFn: () => journalCall('analytics', { mode: 'sandbox', strategy: strategy.name, from }),
    retry: false,
  })
  if (result.isPending) return <span className="font-normal">Reading the journal</span>
  if (result.isError) return <span className="font-normal">The journal did not answer</span>
  if (!result.data.enabled) return <span className="font-normal">Journal is off</span>
  const { trips, wins, losses, net_paise: net, charges_paise: charges } = result.data.data.metrics
  if (trips === 0) return <span className="font-normal">No trade closed yet</span>
  return (
    <>
      <span
        data-testid="auto-result"
        className={`whitespace-nowrap ${net > 0 ? 'text-[color:var(--up)]' : net < 0 ? 'text-[color:var(--down)]' : ''}`}
      >
        {paiseText(net)}
      </span>
      <span className="block text-[0.8125rem] font-normal text-[color:var(--text-secondary)]">
        {plural(trips, 'trade')} closed, {wins} won, {losses} lost, after est. charges{' '}
        {paiseAmount(charges)}
      </span>
    </>
  )
}

/** From when the alerts are counted, and why from then. */
function sinceText(record: SandboxRecord): string {
  const day = dayText(record.since_ms)
  if (record.since === 'changed') return `Since ${day}, when what it trades was last changed.`
  if (record.since === 'log') return `Since ${day}: the Log keeps 90 days.`
  return `Since ${day}, when it was made.`
}

function Record({ strategy, record }: { strategy: Strategy; record: SandboxRecord }) {
  return (
    <Part title="How it did in the Sandbox">
      <p className="text-[0.8125rem] text-[color:var(--text-tertiary)]">{sinceText(record)}</p>
      <dl
        data-testid="auto-record"
        className="divide-y divide-[color:var(--divider)] rounded-xl border px-3"
      >
        <Figure label="Orders sent">
          {record.sent === 0
            ? 'None yet'
            : `${record.sent} on ${plural(record.days, 'market day')}`}
        </Figure>
        <Figure label="Exits among them">{record.exits}</Figure>
        <Figure label="Alerts with nothing to do">{record.nothing}</Figure>
        <Figure label="Alerts that sent nothing">{record.refused}</Figure>
        {record.not_confirmed > 0 && (
          <Figure label="Orders not confirmed">{record.not_confirmed}</Figure>
        )}
        <Figure label="Result">
          <Result strategy={strategy} since={record.since_ms} />
        </Figure>
      </dl>
      <p className="text-[0.8125rem] text-[color:var(--text-tertiary)]">
        The Sandbox fills every order at once at the last price. Upstox’s fills can be worse, and
        come later.
      </p>
    </Part>
  )
}

function Check({ check }: { check: LiveCheck }) {
  const Icon = check.ok ? CircleCheck : TriangleAlert
  return (
    <li
      data-testid={`auto-check-${check.key}`}
      data-ok={check.ok}
      className="flex items-start gap-2 py-2 text-[0.875rem] leading-snug"
    >
      <Icon
        aria-hidden="true"
        className={`mt-0.5 size-4 shrink-0 ${check.ok ? 'text-[color:var(--up)]' : 'text-[color:var(--warning-text)]'}`}
      />
      <span className="min-w-0 break-words">
        <span className="sr-only">{check.ok ? 'In order: ' : 'To look at: '}</span>
        {check.sentence}
      </span>
    </li>
  )
}

function Checks({ checks }: { checks: LiveCheck[] }) {
  const fence = useQuery({
    queryKey: FENCE_KEY,
    queryFn: fenceState,
    staleTime: 0,
    refetchOnMount: 'always',
    retry: false,
  })
  const listed = fence.data ? [...checks, { key: 'fence', ...FENCE_WORDS[fence.data] }] : checks
  const missing = listed.filter((check) => !check.ok)
  return (
    <Part title="Before you decide">
      <p data-testid="auto-missing" className="text-[0.875rem] font-semibold">
        {missing.length === 0 ? 'Nothing is missing.' : `${missing.length} to look at first.`}
      </p>
      <ul className="divide-y divide-[color:var(--divider)] rounded-xl border px-3">
        {[...missing, ...listed.filter((check) => check.ok)].map((check) => (
          <Check key={check.key} check={check} />
        ))}
        {!fence.data && (
          <li className="flex items-start gap-2 py-2 text-[0.875rem]">
            <Loader2 aria-hidden="true" className="mt-0.5 size-4 shrink-0 animate-spin" />
            Checking whether the alert links are fenced
          </li>
        )}
      </ul>
    </Part>
  )
}

export function LiveSheet({
  open,
  onClose,
  strategy,
}: {
  open: boolean
  onClose: () => void
  strategy: Strategy | null
}) {
  const queryClient = useQueryClient()
  const id = strategy?.id ?? 0
  const read = useQuery({
    queryKey: recordKey(id),
    queryFn: () => automationApi.record(id),
    enabled: open && id > 0,
    staleTime: 0,
  })
  const [phrase, setPhrase] = useState('')
  const [sending, setSending] = useState(false)
  const [refusal, setRefusal] = useState<string | null>(null)
  const busy = useRef(false)
  const phraseId = useId()
  useEffect(() => {
    if (!open) return
    setPhrase('')
    setRefusal(null)
  }, [open])
  if (!strategy) return null
  const { name, version } = strategy

  const send = async () => {
    if (busy.current) return
    busy.current = true
    setSending(true)
    setRefusal(null)
    const answer = await automationApi.setMode(id, version, 'live', phrase)
    busy.current = false
    setSending(false)
    setPhrase('')
    // Read again either way: a refusal may mean another screen changed it first.
    void queryClient.invalidateQueries({ queryKey: LIST_KEY })
    if (!answer.ok) {
      void queryClient.invalidateQueries({ queryKey: recordKey(id) })
      return setRefusal(answer.message)
    }
    queryClient.setQueryData<ListAnswer>(LIST_KEY, (old) =>
      old
        ? {
            ...old,
            strategies: old.strategies.map((s) =>
              s.id === id ? keepHeldBook(s, answer.strategy) : s
            ),
          }
        : old
    )
    onClose()
  }

  return (
    <BottomSheet
      open={open}
      onOpenChange={(next) => !next && !sending && onClose()}
      title="Before Live"
      description={name}
      step={read.data ? 'read' : 'reading'}
      wrap
    >
      {read.data ? (
        <div className="flex flex-col gap-5">
          <Record strategy={strategy} record={read.data.record} />
          <Checks checks={read.data.checks} />
          <Part title="What it will trade">
            <ul className="flex flex-col gap-1.5 text-[0.875rem] leading-snug">
              {read.data.orders.map((said) => (
                <li key={said}>{said}</li>
              ))}
            </ul>
          </Part>
          <Confirm
            answer={read.data}
            name={name}
            phraseId={phraseId}
            phrase={phrase}
            onPhrase={setPhrase}
            sending={sending}
            onSend={send}
          />
          {refusal && (
            <p role="alert" className="sd-risk-note">
              <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
              {refusal}
            </p>
          )}
        </div>
      ) : read.isError ? (
        <div className="flex flex-col gap-3">
          <p role="alert" className="sd-risk-note">
            <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
            {read.error.message}
          </p>
          <Button variant="outline" className="h-12" onClick={() => read.refetch()}>
            Try again
          </Button>
        </div>
      ) : (
        <Loader2 aria-label="Reading its record" className="size-6 animate-spin" />
      )}
    </BottomSheet>
  )
}

/** The phrase and the button: off only while the server would refuse. */
function Confirm({
  answer,
  name,
  phraseId,
  phrase,
  onPhrase,
  sending,
  onSend,
}: {
  answer: RecordAnswer
  name: string
  phraseId: string
  phrase: string
  onPhrase: (next: string) => void
  sending: boolean
  onSend: () => void
}) {
  return (
    <div className="flex flex-col gap-3 border-t border-[color:var(--divider)] pt-4">
      {answer.live_allowed ? (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={phraseId} className="text-[0.9375rem] font-semibold">
            Confirm phrase
          </Label>
          <PhraseInput
            id={phraseId}
            value={phrase}
            onChange={onPhrase}
            describedBy={`${phraseId}-hint`}
          />
          <p id={`${phraseId}-hint`} className="text-[0.8125rem] text-[color:var(--text-tertiary)]">
            {PHRASE_HINT}
          </p>
        </div>
      ) : (
        <p
          data-testid="auto-live-blocked"
          className="flex items-start gap-2 text-[0.875rem] font-semibold text-[color:var(--warning-text)]"
        >
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>
            {answer.live_blocked_why ?? 'Live is not available on this server yet.'} {name} stays in
            the Sandbox.
          </span>
        </p>
      )}
      <Button
        className="h-12 text-base"
        disabled={sending || !answer.live_allowed || !phrase.trim()}
        onClick={onSend}
      >
        {sending ? (
          <Loader2 aria-hidden="true" className="size-5 animate-spin" />
        ) : (
          <Radio aria-hidden="true" className="size-5" />
        )}
        Set to Live
      </Button>
    </div>
  )
}
