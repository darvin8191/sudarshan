// SUDARSHAN M10.6 (D13): the owner's Phone notifications page. This device on or off, with a test
// that says whether the message really arrived; a switch for each kind of message, all off until he
// turns them on; what a locked phone may show; and the devices that get them, each with Remove.
// When Chrome or Android blocks notifications the page says so and how to allow them.
// Server: blueprints/sudarshan_push.py in front of sudarshan-push (sudarshan/push/README.md).
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BellOff,
  BellRing,
  CircleCheck,
  CircleSlash,
  EyeOff,
  Loader2,
  RefreshCw,
  Send,
  Smartphone,
  Trash2,
  TriangleAlert,
} from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react'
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
import { whenOf } from '@/sudarshan/system/words'
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'
import { PhoneError, pushCall } from './api'
import { type Here, hereNow, onWorkerMessage, PHONE_WORDS, turnOff, turnOn } from './phone'
import type { Answer, KindState, PhoneRow, Snapshot } from './types'
import {
  BLOCKED_IN_ANDROID,
  BLOCKED_IN_CHROME,
  EXAMPLE,
  HERE_WORDS,
  HIDDEN_LINE,
  HIDE_ALSO,
  HIDE_WORDS,
  isPhone,
  LEAD,
  NO_PHONES,
  NOT_SHOWN,
  NOTHING_ON,
  SERVER_OFF,
  SERVER_OFF_STEPS,
  SPAM_ALSO,
  SPAM_STEPS,
  SPAM_TITLE,
  secondsClock,
} from './words'

export const PHONES_KEY = ['sudarshan-phone-notifications'] as const
/** How long a test is given to show before the page says what may be holding it. */
export const ARRIVE_MS = 15_000

const CARD =
  'flex flex-col gap-3 rounded-[1.125rem] border bg-card px-4 py-4 shadow-[var(--shadow-card)] md:px-5'
const TITLE = 'flex items-center gap-2 text-[1.0625rem] font-bold'
const SOFT = 'text-[0.875rem] leading-snug text-[color:var(--text-secondary)]'

const saidBy = (cause: unknown): string =>
  cause instanceof PhoneError ? cause.message : 'That did not work. Try again in a minute.'

function Card({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <section className={CARD} aria-label={title}>
      <h2 className={TITLE}>
        {icon}
        {title}
      </h2>
      {children}
    </section>
  )
}

function Problem({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="sd-risk-note">
      <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
      <span>{children}</span>
    </p>
  )
}

function Good({ children }: { children: ReactNode }) {
  return (
    <output className="flex items-start gap-2 text-[0.9375rem]">
      <CircleCheck
        aria-hidden="true"
        className="mt-0.5 size-5 shrink-0 text-[color:var(--live-ink)]"
      />
      <span>{children}</span>
    </output>
  )
}

function Steps({ title, steps }: { title: string; steps: readonly string[] }) {
  return (
    <div className="flex flex-col gap-1">
      <h3 className="text-[0.9375rem] font-semibold">{title}</h3>
      <ol className="flex list-decimal flex-col gap-1 pl-5 text-[0.9375rem] leading-snug">
        {steps.map((step) => (
          <li key={step} className="break-words">
            {step}
          </li>
        ))}
      </ol>
    </div>
  )
}

/** On or off in a word as well as by colour and place; the whole row is the target. */
function SwitchRow({
  label,
  hint,
  checked,
  disabled,
  onChange,
}: {
  label: string
  hint: string
  checked: boolean
  disabled: boolean
  onChange: (next: boolean) => void
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="flex min-h-14 w-full items-center justify-between gap-3 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
    >
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[0.9375rem] font-semibold">{label}</span>
        <span className={SOFT}>{hint}</span>
      </span>
      <span
        aria-hidden="true"
        className={`inline-flex min-w-14 shrink-0 items-center justify-center rounded-full border px-2.5 py-1 text-[0.8125rem] font-bold ${
          checked
            ? 'border-primary bg-primary text-primary-foreground'
            : 'border-input bg-card text-[color:var(--text-secondary)]'
        }`}
      >
        {checked ? 'On' : 'Off'}
      </span>
    </button>
  )
}

const HERE_ICONS = {
  on: BellRing,
  off: BellOff,
  blocked: CircleSlash,
  unsupported: CircleSlash,
} as const

/** A test on its way: the server's sentence once it is sent, and when the worker showed it (which
 *  can be known first). */
type TestState = {
  at: number
  sent: string | null
  arrived: number | null
  late: boolean
} | null

/** This device: its state, on, off, and a test. */
function HereCard({
  here,
  snapshot,
  busy,
  onTurnOn,
  onTurnOff,
  onTest,
  onCheck,
  test,
}: {
  here: Here
  snapshot: Snapshot
  busy: string | null
  onTurnOn: () => void
  onTurnOff: () => void
  onTest: () => void
  onCheck: () => void
  test: TestState
}) {
  const Icon = HERE_ICONS[here.state]
  const row = snapshot.phones.find((phone) => phone.mark === here.mark)
  return (
    <Card
      title={isPhone() ? 'This phone' : 'This computer'}
      icon={<Smartphone aria-hidden="true" className="size-5" />}
    >
      <p
        className="flex items-start gap-2 text-[0.9375rem] leading-snug font-semibold"
        data-here={here.state}
      >
        <Icon aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
        <span>{HERE_WORDS[here.state]}</span>
      </p>
      {row?.words && <Problem>{row.words}</Problem>}
      {here.state === 'blocked' && (
        <>
          <Steps title="In Chrome" steps={BLOCKED_IN_CHROME} />
          <Steps title="If it is on there already" steps={BLOCKED_IN_ANDROID} />
          <Button variant="outline" className="h-12 text-base" onClick={onCheck}>
            <RefreshCw aria-hidden="true" className="size-5" />
            Check again
          </Button>
        </>
      )}
      {here.state === 'off' && (
        <Button className="h-12 text-base" disabled={busy !== null} onClick={onTurnOn}>
          {busy === 'on' ? (
            <Loader2 aria-hidden="true" className="size-5 animate-spin" />
          ) : (
            <BellRing aria-hidden="true" className="size-5" />
          )}
          Turn on
        </Button>
      )}
      {here.state === 'on' && (
        <div className="grid grid-cols-2 gap-2">
          <Button className="h-12 text-base" disabled={busy !== null} onClick={onTest}>
            {busy === 'test' ? (
              <Loader2 aria-hidden="true" className="size-5 animate-spin" />
            ) : (
              <Send aria-hidden="true" className="size-5" />
            )}
            Send a test
          </Button>
          <Button
            variant="outline"
            className="h-12 text-base"
            disabled={busy !== null}
            onClick={onTurnOff}
          >
            <BellOff aria-hidden="true" className="size-5" />
            Turn off
          </Button>
        </div>
      )}
      {here.state === 'on' && isPhone() && (
        <div className="flex flex-col gap-1">
          <Steps title={SPAM_TITLE} steps={SPAM_STEPS} />
          <p className={SOFT}>{SPAM_ALSO}</p>
        </div>
      )}
      {test && (
        <div aria-live="polite" className="flex flex-col gap-2">
          {test.arrived !== null ? (
            <Good>
              The test showed here at {secondsClock(test.arrived)}. If you did not see it, look at
              the notifications at the top of the screen.
            </Good>
          ) : (
            test.sent !== null && <Good>{test.sent}</Good>
          )}
          {test.late && test.arrived === null && (
            <>
              <p className="text-[0.9375rem] font-semibold">
                It has not shown here yet. If it does not come within a minute:
              </p>
              <Steps title="What may hold it back" steps={NOT_SHOWN} />
            </>
          )}
        </div>
      )}
    </Card>
  )
}

/** Remove, asked first: the list is the only thing that stops a phone that is not at hand. */
function RemoveDialog({
  phone,
  busy,
  onKeep,
  onRemove,
}: {
  phone: PhoneRow | null
  busy: boolean
  onKeep: () => void
  onRemove: () => void
}) {
  const guard = useOpenGuard(phone !== null)
  return (
    <AlertDialog open={phone !== null} onOpenChange={(open) => !open && !busy && onKeep()}>
      <AlertDialogContent {...guard.handlers} data-settling={guard.settling ? '' : undefined}>
        <AlertDialogHeader>
          <AlertDialogTitle>Remove {phone?.label}?</AlertDialogTitle>
          <AlertDialogDescription>
            It gets no more notifications from SUDARSHAN, from now on. To have them there again,
            turn them on in the app on that device.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="h-12" disabled={busy}>
            Keep it
          </AlertDialogCancel>
          <Button variant="destructive" className="h-12" onClick={onRemove} disabled={busy}>
            {busy ? (
              <Loader2 aria-hidden="true" className="size-5 animate-spin" />
            ) : (
              <Trash2 aria-hidden="true" className="size-5" />
            )}
            Remove
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function PhoneItem({
  phone,
  mine,
  disabled,
  onRemove,
}: {
  phone: PhoneRow
  mine: boolean
  disabled: boolean
  onRemove: () => void
}) {
  return (
    <li className="flex items-center justify-between gap-3 py-2.5">
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[0.9375rem] font-semibold break-words">
          {phone.label}
          {mine && ' (this one)'}
        </span>
        <span className={SOFT}>
          Added {whenOf(phone.added_ms / 1000)}
          {phone.last_ok_ms !== null
            ? ` · last message ${whenOf(phone.last_ok_ms / 1000)}`
            : ' · no message yet'}
        </span>
        {phone.words && (
          <span className="flex items-start gap-1.5 text-[0.875rem] font-semibold text-[color:var(--warning-text)]">
            <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            {phone.words}
          </span>
        )}
      </div>
      <Button
        variant="outline"
        className="h-12 shrink-0"
        disabled={disabled}
        aria-label={`Remove ${phone.label}`}
        onClick={onRemove}
      >
        Remove
      </Button>
    </li>
  )
}

function Preview({ title, line, label }: { title: string; line: string; label: string }) {
  return (
    <figure className="flex flex-col gap-1">
      <figcaption className="text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]">
        {label}
      </figcaption>
      <div className="rounded-[0.875rem] border bg-[color:var(--bg-canvas)] px-3 py-2.5">
        <p className="text-[0.875rem] font-bold">{title}</p>
        <p className="text-[0.875rem]">{line}</p>
      </div>
    </figure>
  )
}

/** Everything below the header once the server says phone notifications are on. */
function Switched({ snapshot, take }: { snapshot: Snapshot; take: (next: Snapshot) => void }) {
  const [here, setHere] = useState<Here | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [test, setTest] = useState<TestState>(null)
  const [asking, setAsking] = useState<PhoneRow | null>(null)
  const late = useRef<ReturnType<typeof setTimeout> | null>(null)
  const { phones } = snapshot

  const look = useCallback(async (list = phones) => setHere(await hereNow(list)), [phones])
  useEffect(() => {
    void look()
    // Back from Chrome's or Android's settings: the permission may be another one now.
    const again = () => document.visibilityState === 'visible' && void look()
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [look])

  useEffect(
    () =>
      onWorkerMessage((data) => {
        if (data.type !== 'sd-phone-test' || typeof data.at !== 'number') return
        const at = data.at
        setTest((held) => (held && at >= held.at ? { ...held, arrived: at } : held))
      }),
    []
  )
  useEffect(() => () => void (late.current && clearTimeout(late.current)), [])

  /** One thing at a time; its sentence, when it went wrong, above the cards. */
  const act = async (name: string, work: () => Promise<Snapshot | null>) => {
    if (busy !== null) return
    setBusy(name)
    setProblem(null)
    let next: Snapshot | null = null
    try {
      next = await work()
    } catch (cause) {
      setProblem(saidBy(cause))
      // What is true now is on the server, whatever became of the request.
      const now = await pushCall('state').catch(() => null)
      if (now?.enabled) next = now.data
    }
    if (next) take(next)
    await look(next?.phones)
    setBusy(null)
  }

  const set = (change: { kinds?: Record<string, boolean>; hide?: boolean }) =>
    act('settings', async () => {
      const answer = await pushCall('settings_set', { version: snapshot.version, ...change })
      if (!answer.enabled) throw new PhoneError('off', answer.message)
      return answer.data
    })

  const start = () =>
    act('on', async () => {
      const done = await turnOn(snapshot)
      if (done === 'dismissed') throw new PhoneError('dismissed', PHONE_WORDS.dismissed)
      return done === 'blocked' ? null : done
    })

  const stop = (mark: string) =>
    act('off', async () => {
      setTest(null)
      return turnOff(mark)
    })

  const sendTest = (mark: string) =>
    act('test', async () => {
      if (late.current) clearTimeout(late.current)
      setTest({ at: Date.now(), sent: null, arrived: null, late: false })
      try {
        const answer = await pushCall('test', { mark })
        if (!answer.enabled) throw new PhoneError('off', answer.message)
        const { sent, words } = answer.data
        if (!sent) throw new PhoneError('test', words)
        setTest((held) => held && { ...held, sent: words })
      } catch (cause) {
        setTest(null)
        throw cause
      }
      late.current = setTimeout(() => setTest((held) => held && { ...held, late: true }), ARRIVE_MS)
      return null
    })

  const remove = async (phone: PhoneRow) => {
    await act('remove', async () => {
      if (phone.mark === here?.mark) return turnOff(phone.mark)
      const answer = await pushCall('device_remove', { mark: phone.mark })
      if (!answer.enabled) throw new PhoneError('off', answer.message)
      return answer.data
    })
    setAsking(null)
  }

  const anyOn = snapshot.kinds.some((kind) => kind.on)
  return (
    <>
      {problem && <Problem>{problem}</Problem>}
      {here === null ? (
        <p className={SOFT}>Looking at this device.</p>
      ) : (
        <HereCard
          here={here}
          snapshot={snapshot}
          busy={busy}
          test={test}
          onTurnOn={start}
          onTurnOff={() => here.mark && stop(here.mark)}
          onTest={() => here.mark && sendTest(here.mark)}
          onCheck={() => void look()}
        />
      )}
      <Card title="What shows" icon={<BellRing aria-hidden="true" className="size-5" />}>
        {!anyOn && <p className="text-[0.9375rem] font-semibold">{NOTHING_ON}</p>}
        {anyOn && phones.length === 0 && (
          <p className="text-[0.9375rem] font-semibold">{NO_PHONES}</p>
        )}
        <div className="flex flex-col divide-y divide-[color:var(--divider)]">
          {snapshot.kinds.map((kind: KindState) => (
            <SwitchRow
              key={kind.kind}
              label={kind.label}
              hint={
                kind.on && kind.last_sent_ms !== null
                  ? `${kind.what} Last one ${whenOf(kind.last_sent_ms / 1000)}.`
                  : kind.what
              }
              checked={kind.on}
              disabled={busy !== null}
              onChange={(on) => void set({ kinds: { [kind.kind]: on } })}
            />
          ))}
        </div>
      </Card>
      <Card title="On the lock screen" icon={<EyeOff aria-hidden="true" className="size-5" />}>
        <SwitchRow
          label="Hide details"
          hint={HIDE_WORDS}
          checked={snapshot.hide}
          disabled={busy !== null}
          onChange={(hide) => void set({ hide })}
        />
        <Preview
          label="How a fill shows now"
          title={EXAMPLE.title}
          line={snapshot.hide ? HIDDEN_LINE : EXAMPLE.line}
        />
        <p className={SOFT}>{HIDE_ALSO}</p>
      </Card>
      <Card title="Where they show" icon={<Smartphone aria-hidden="true" className="size-5" />}>
        {phones.length === 0 ? (
          <p className={SOFT}>
            No phone yet. Turn them on above, on the phone that should get them.
          </p>
        ) : (
          <ul className="flex flex-col divide-y divide-[color:var(--divider)]">
            {phones.map((phone) => (
              <PhoneItem
                key={phone.mark}
                phone={phone}
                mine={phone.mark === here?.mark}
                disabled={busy !== null}
                onRemove={() => setAsking(phone)}
              />
            ))}
          </ul>
        )}
        <p className={SOFT}>
          Remove a phone you no longer have: signing out does not stop its notifications. The family
          view's phones are not here; each member has their own in the family view.
        </p>
      </Card>
      <RemoveDialog
        phone={asking}
        busy={busy === 'remove'}
        onKeep={() => setAsking(null)}
        onRemove={() => asking && void remove(asking)}
      />
    </>
  )
}

export default function PhoneNotifications() {
  const client = useQueryClient()
  const query = useQuery<Answer<Snapshot>, Error>({
    queryKey: PHONES_KEY,
    queryFn: ({ signal }) => pushCall('state', undefined, signal),
    retry: false,
    staleTime: 0,
  })
  const answer = query.data
  const take = useCallback(
    (data: Snapshot) => client.setQueryData<Answer<Snapshot>>(PHONES_KEY, { enabled: true, data }),
    [client]
  )
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-4 pb-6">
      <header className="flex flex-col gap-2">
        <h1 className="flex items-center gap-2 text-[1.75rem] leading-none font-bold md:text-[2rem]">
          <BellRing aria-hidden="true" className="size-7" />
          Phone notifications
        </h1>
        <p className="text-[0.9375rem] leading-snug text-[color:var(--text-secondary)]">{LEAD}</p>
      </header>
      {query.isPending && <p className={SOFT}>Reading how it is set up.</p>}
      {query.error && !answer && (
        <>
          <Problem>{saidBy(query.error)}</Problem>
          <Button variant="outline" className="h-12 text-base" onClick={() => void query.refetch()}>
            <RefreshCw aria-hidden="true" className="size-5" />
            Try again
          </Button>
        </>
      )}
      {answer?.enabled === false && (
        <Card title="Off on the server" icon={<BellOff aria-hidden="true" className="size-5" />}>
          <p className="text-[0.9375rem] leading-snug font-semibold">{answer.message}</p>
          {answer.message === SERVER_OFF && (
            <Steps title="To switch them on" steps={SERVER_OFF_STEPS} />
          )}
        </Card>
      )}
      {answer?.enabled && <Switched snapshot={answer.data} take={take} />}
    </div>
  )
}
