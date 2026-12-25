import { Eye, EyeOff, Loader2, Power, RotateCcw, TriangleAlert } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { type FeatureSwitch, switchesApi, type Way } from '@/api/switches'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuthStore } from '@/stores/authStore'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'

export const NO_ANSWER =
  'No answer came back. The change may still be running: close this and look at the card.'

/**
 * Turning one feature on or off: what will restart, then the account password. It is asked every
 * time and kept nowhere here, so the phone's own password manager may fill it in. Like every sheet
 * it ignores taps for half a second after it opens, and it sends once however it is tapped.
 */
export function ChangeSheet({
  feature,
  to,
  open,
  onOpenChange,
  onAsked,
}: {
  feature: FeatureSwitch
  to: Way
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The server has the request; its answer comes with the state. */
  onAsked: (id: string) => void
}) {
  const username = useAuthStore((s) => s.user?.username)
  const [password, setPassword] = useState('')
  const [shown, setShown] = useState(false)
  const [sending, setSending] = useState(false)
  const [refused, setRefused] = useState('')
  const busy = useRef(false)
  const id = useId()

  useEffect(() => {
    if (open) return
    setPassword('')
    setShown(false)
    setRefused('')
  }, [open])

  const send = async () => {
    if (busy.current || !password) return
    busy.current = true
    setSending(true)
    setRefused('')
    try {
      const answer = await switchesApi.change(feature.id, to, password)
      setPassword('')
      if ('id' in answer) onAsked(answer.id)
      else setRefused(answer.refused)
    } catch {
      setPassword('')
      setRefused(NO_ANSWER)
    } finally {
      busy.current = false
      setSending(false)
    }
  }

  const known = to === 'on' ? feature.note : feature.off_note
  return (
    <BottomSheet
      open={open}
      onOpenChange={(next) => {
        if (!sending) onOpenChange(next)
      }}
      title={`Turn ${to} ${feature.title}`}
      wrap
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          void send()
        }}
      >
        <ul className="flex flex-col gap-2 text-[0.9375rem] leading-snug">
          {known && <li>{known}</li>}
          {feature.restarts.map((line) => (
            <li key={line} className="flex items-start gap-2.5">
              <RotateCcw
                aria-hidden="true"
                className="mt-0.5 size-5 shrink-0 text-[color:var(--text-secondary)]"
              />
              <span>{line}</span>
            </li>
          ))}
        </ul>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor={id} className="text-[0.9375rem] font-semibold">
            Your SUDARSHAN password
          </Label>
          {/* Whose password it is, for the phone's password manager. */}
          <input
            type="text"
            name="username"
            autoComplete="username"
            value={username ?? ''}
            readOnly
            hidden
          />
          <div className="relative">
            <Input
              id={id}
              name="password"
              type={shown ? 'text' : 'password'}
              autoComplete="current-password"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="h-12 pr-14 text-base"
              aria-describedby={`${id}-hint`}
            />
            <Button
              type="button"
              variant="ghost"
              className="absolute top-0 right-0 size-12"
              onClick={() => setShown((now) => !now)}
              aria-label={shown ? 'Hide password' : 'Show password'}
            >
              {shown ? (
                <EyeOff aria-hidden="true" className="size-5" />
              ) : (
                <Eye aria-hidden="true" className="size-5" />
              )}
            </Button>
          </div>
          <p id={`${id}-hint`} className="text-[0.8125rem] text-[color:var(--text-secondary)]">
            The one you sign in with, not the login code. It is asked for every change, and Telegram
            tells you of each one.
          </p>
        </div>

        {refused && (
          <p role="alert" className="sd-risk-note">
            <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
            <span>{refused}</span>
          </p>
        )}

        <Button type="submit" className="h-12 text-base" disabled={sending || !password}>
          {sending ? (
            <Loader2 aria-hidden="true" className="size-5 animate-spin" />
          ) : (
            <Power aria-hidden="true" className="size-5" />
          )}
          {sending ? 'Asking the server' : `Turn ${to}`}
        </Button>
      </form>
    </BottomSheet>
  )
}
