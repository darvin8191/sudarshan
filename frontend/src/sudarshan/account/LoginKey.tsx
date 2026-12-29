/**
 * The key of the login codes, on Profile, TOTP (M2.1): shown for the password, and changed for a
 * new one.
 *
 * - No key is on the screen by itself, not even after the password: a picture of the screen would
 *   give it away. It is copied, or opened in the authenticator app; its text and QR code are one
 *   more tap, for another device.
 * - A new key counts once its first code was right; until then the old one works as it did. The
 *   phone may close this page while the authenticator app is open, so the page asks on opening
 *   whether a new key still waits, and goes on from there.
 * - Which entry to keep and which to delete is the server's to say, once it has checked: whoever
 *   deletes the wrong one can not sign in. The new entry has its day and time in its name.
 * - "Check an entry" stays on the page (E33, v0.29.2): the answer to a change is gone with it, and
 *   with two entries in the app the owner could not see which one was right.
 */
import { CircleCheck, Copy, KeyRound, Loader2, QrCode, Smartphone } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useId, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { showToast } from '@/utils/toast'
import { type Answer, type KeyData, loginKey, type Refusal } from './loginKey'

type Step =
  | { at: 'rest' }
  /** Asking for the password, and for the code of now where a new key needs it. */
  | { at: 'ask'; for: 'show' | 'new'; needsCode: boolean }
  | { at: 'shown'; data: KeyData }
  /** A new key waits for its first code. Its data is gone where the page was closed meanwhile, and
   *  `lapsed` once the server says that none waits any more. */
  | { at: 'waits'; data: KeyData | null; made: string; lapsed?: boolean }
  /** Asking for the code of an entry, to say whether its key is the one in use. */
  | { at: 'check' }
  /** Which entry of the app to keep, and which to delete. */
  | { at: 'done'; words: string }

const SMALL = 'text-xs leading-4 text-text-2'
/** 48 on a phone, on its side too, as every button of ours; the page's own 36 from 1024. */
const TALL = 'h-12 lg:h-9'
const CODE = `${TALL} max-w-xs bg-surface text-center font-mono text-base tracking-widest`

const digits = (typed: string) => typed.replace(/\D/g, '').slice(0, 6)
const onAndroid = () => /Android/i.test(navigator.userAgent)

function copy(text: string) {
  navigator.clipboard
    .writeText(text)
    .then(() => showToast.success('Key copied. Paste it in your authenticator app.', 'clipboard'))
    .catch(() =>
      showToast.error('The key could not be copied. Show it, then type it.', 'clipboard')
    )
}

const IN_USE = (made: string) =>
  `The new key is in use. Delete the old entry in your authenticator app: its codes no longer work. The one to keep has ${made} in its name.`

/** The ways to get a key into an authenticator app, its text and picture last. It stands inside the
 *  form that takes the first code, so its buttons say that they are not the form's. */
function KeyWays({ data }: { data: KeyData }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="flex flex-col gap-2">
      {onAndroid() && (
        <Button asChild size="lg" className={`${TALL} w-full md:w-auto`}>
          <a href={data.link}>
            <Smartphone aria-hidden="true" className="size-4" />
            Open in the authenticator app
          </a>
        </Button>
      )}
      <Button
        type="button"
        variant="outline"
        size="lg"
        className={`${TALL} w-full md:w-auto`}
        onClick={() => copy(data.key)}
      >
        <Copy aria-hidden="true" className="size-4" />
        Copy the key
      </Button>
      <p className={SMALL}>
        To paste it in Google Authenticator: tap +, then Enter a setup key. Name it SUDARSHAN
        {data.made && ` ${data.made}`}; the type is Time based.
      </p>
      <Button
        type="button"
        variant="ghost"
        size="lg"
        aria-expanded={open}
        className={`${TALL} w-full md:w-auto`}
        onClick={() => setOpen((now) => !now)}
      >
        <QrCode aria-hidden="true" className="size-4" />
        {open ? 'Hide the key and its QR code' : 'Show the key and its QR code'}
      </Button>
      {open && (
        <div className="flex flex-col gap-3 rounded-md border border-line p-3">
          <p className="text-xs leading-4 font-semibold">
            Send nobody a picture of this: with it anyone can make your codes.
          </p>
          <code className="font-mono text-xs break-all">{data.key}</code>
          {/* Scanners need dark on light, so the tile is white in every look. */}
          <span className="self-center rounded-lg border border-line bg-white p-2">
            <img
              src={`data:image/png;base64,${data.qr}`}
              alt="QR code of the key"
              className="size-44"
            />
          </span>
        </div>
      )}
    </div>
  )
}

function Problem({ text }: { text: string | null }) {
  return (
    <p role="alert" className="text-xs leading-4 font-medium text-destructive empty:hidden">
      {text}
    </p>
  )
}

export function LoginKey() {
  const id = useId()
  const [step, setStep] = useState<Step>({ at: 'rest' })
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  const go = (next: Step) => {
    setStep(next)
    setPassword('')
    setCode('')
    setProblem(null)
  }

  useEffect(() => {
    let here = true
    loginKey.state().then((answer) => {
      if (!here || !answer.ok || !answer.data.waiting) return
      const { made } = answer.data
      setStep((now) => (now.at === 'rest' ? { at: 'waits', data: null, made } : now))
    })
    return () => {
      here = false
    }
  }, [])

  /** One question at a time; what went wrong stays under the fields until the next try. */
  const send = async <T,>(
    ask: () => Promise<Answer<T>>,
    then: (data: T) => void,
    refused?: (kind: Refusal, words: string) => void
  ) => {
    if (busy) return
    setBusy(true)
    setProblem(null)
    const answer = await ask()
    setBusy(false)
    if (answer.ok) return then(answer.data)
    setCode('')
    setProblem(answer.words)
    if (answer.kind) refused?.(answer.kind, answer.words)
  }
  /** While a new key waits: it is in use already (its answer was lost), or it waits no more. */
  const onRefused = (kind: Refusal, words: string) => {
    if (kind === 'in_use') return go({ at: 'done', words })
    setStep((now) => (now.at === 'waits' ? { ...now, lapsed: true } : now))
  }

  const begin = (what: 'show' | 'new') => {
    if (what === 'show') return go({ at: 'ask', for: 'show', needsCode: false })
    return send(loginKey.state, ({ two_factor }) =>
      go({ at: 'ask', for: 'new', needsCode: two_factor })
    )
  }

  const onAsk = (event: FormEvent) => {
    event.preventDefault()
    if (step.at !== 'ask') return
    if (step.for === 'show')
      void send(
        () => loginKey.show(password),
        (data) => go({ at: 'shown', data })
      )
    else
      void send(
        () => loginKey.make(password, code),
        (data) => go({ at: 'waits', data, made: data.made })
      )
  }

  const onFirstCode = (event: FormEvent) => {
    event.preventDefault()
    if (code.length !== 6) return
    void send(
      () => loginKey.confirm(code),
      ({ made }) => go({ at: 'done', words: IN_USE(made) }),
      onRefused
    )
  }

  const onCheck = (event: FormEvent) => {
    event.preventDefault()
    if (code.length !== 6) return
    void send(
      () => loginKey.check(code),
      ({ words }) => go({ at: 'done', words })
    )
  }

  const codeField = (label: string) => (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={`${id}-code`} className="text-sm font-semibold">
        {label}
      </Label>
      <Input
        id={`${id}-code`}
        inputMode="numeric"
        autoComplete="one-time-code"
        placeholder="123456"
        value={code}
        onChange={(event) => setCode(digits(event.target.value))}
        className={CODE}
      />
    </div>
  )
  const buttons = (label: string, ready: boolean, other: ReactNode) => (
    <div className="flex gap-2">
      <Button
        type="submit"
        size="lg"
        disabled={busy || !ready}
        className={`${TALL} flex-1 md:flex-none`}
      >
        {busy && <Loader2 aria-hidden="true" className="size-4 animate-spin" />}
        {label}
      </Button>
      {other}
    </div>
  )
  const leave = (words: string, then: () => void) => (
    <Button
      type="button"
      variant="outline"
      size="lg"
      disabled={busy}
      className={`${TALL} flex-1 md:flex-none`}
      onClick={then}
    >
      {words}
    </Button>
  )

  return (
    <Card data-login-key={step.at} className="border-0 border-b">
      <CardHeader>
        <h3 className="flex items-center gap-2 text-sm leading-5 font-semibold">
          <KeyRound aria-hidden="true" className="size-4" />
          Key of your login codes
        </h3>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {step.at === 'rest' && (
          <>
            <p className={SMALL}>
              Your authenticator app makes the 6-digit codes from this key. Whoever has it can make
              them too, so it is shown for your password only, and Telegram tells you of it. Make a
              new one if somebody may have seen it.
            </p>
            <Problem text={problem} />
            <div className="flex gap-2">
              {leave('Get the key', () => begin('show'))}
              {leave('Make a new key', () => begin('new'))}
            </div>
            <p className={SMALL}>
              More than one SUDARSHAN entry in the app? Type a code here to see whether it is from
              the key in use.
            </p>
            <div className="flex">{leave('Check an entry', () => go({ at: 'check' }))}</div>
          </>
        )}

        {step.at === 'ask' && (
          <form onSubmit={onAsk} className="flex flex-col gap-3">
            {step.for === 'new' && (
              <p className={SMALL}>
                The key you have now works until the first code of the new one was right.
              </p>
            )}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor={`${id}-password`} className="text-sm font-semibold">
                Your SUDARSHAN password
              </Label>
              <Input
                id={`${id}-password`}
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className={`${TALL} max-w-xs bg-surface text-base`}
              />
            </div>
            {step.needsCode && codeField('The code your app shows now')}
            <Problem text={problem} />
            {buttons(
              step.for === 'show' ? 'Get the key' : 'Make a new key',
              password !== '' && (!step.needsCode || code.length === 6),
              leave('Cancel', () => go({ at: 'rest' }))
            )}
          </form>
        )}

        {step.at === 'shown' && (
          <>
            <KeyWays data={step.data} />
            <div className="flex">{leave('Done', () => go({ at: 'rest' }))}</div>
          </>
        )}

        {(step.at === 'check' || (step.at === 'waits' && step.lapsed)) && (
          <form
            onSubmit={step.at === 'check' ? onCheck : onFirstCode}
            className="flex flex-col gap-3"
          >
            {codeField('The code of an entry in your app')}
            <Problem text={problem} />
            {buttons(
              'Check it',
              code.length === 6,
              leave('Close', () => go({ at: 'rest' }))
            )}
          </form>
        )}

        {step.at === 'waits' && !step.lapsed && (
          <form onSubmit={onFirstCode} className="flex flex-col gap-3">
            {step.data ? (
              <>
                <p className="text-sm font-semibold">
                  1. Add the new key to your authenticator app
                </p>
                <KeyWays data={step.data} />
                <p className="text-sm font-semibold">2. Come back with its first code</p>
              </>
            ) : (
              <p className={SMALL}>
                You made a new key here, and it waits for its first code. If no entry in your
                authenticator app has {step.made} in its name, press Keep the old key and make one
                again.
              </p>
            )}
            {codeField('The code of the new entry')}
            <p className={SMALL}>
              The new key waits 10 minutes for this code. The old one works until the code was
              right.
            </p>
            <Problem text={problem} />
            {buttons(
              'Use the new key',
              code.length === 6,
              leave('Keep the old key', () =>
                send(loginKey.drop, () => go({ at: 'rest' }), onRefused)
              )
            )}
          </form>
        )}

        {step.at === 'done' && (
          <>
            <output className="flex items-start gap-2 text-sm font-medium">
              <CircleCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-profit" />
              {step.words}
            </output>
            <div className="flex">{leave('Done', () => go({ at: 'rest' }))}</div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
