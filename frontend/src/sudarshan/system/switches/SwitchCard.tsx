import { CircleCheck, Clock, Info, Loader2, TriangleAlert } from 'lucide-react'
import type { FeatureSwitch, Way } from '@/api/switches'
import { Button } from '@/components/ui/button'
import { Card, StateMark } from './parts'
import type { Track } from './progress'

const WORDS: Record<Way, string> = { on: 'On', off: 'Off' }

/** A change of this switch, as it runs and once it is over. */
function Progress({ track }: { track: Track }) {
  if (!track.done) {
    return (
      <output className="flex items-start gap-2 text-[0.9375rem] leading-snug">
        <Loader2 aria-hidden="true" className="mt-0.5 size-5 shrink-0 animate-spin" />
        <span>
          <span className="font-semibold">Turning {track.to}.</span> {track.text}
        </span>
      </output>
    )
  }
  if (track.done.ok) {
    return (
      <output className="flex items-start gap-2 text-[0.9375rem] leading-snug font-semibold">
        <CircleCheck
          aria-hidden="true"
          className="mt-0.5 size-5 shrink-0 text-[color:var(--live-ink)]"
        />
        <span>{track.text}</span>
      </output>
    )
  }
  return (
    <p role="alert" className="sd-risk-note">
      <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
      <span>{track.text}</span>
    </p>
  )
}

/**
 * One feature: whether it is on, what it does, what it still needs, and the button that turns it
 * the other way. A server that cannot change settings from the phone yet shows no button.
 */
export function SwitchCard({
  feature,
  ready,
  track,
  busy,
  onAsk,
}: {
  feature: FeatureSwitch
  ready: boolean
  /** The change of this switch that runs or has just ended. */
  track: Track | null
  /** A change runs, of this switch or another: one at a time. */
  busy: boolean
  onAsk: (to: Way) => void
}) {
  const ways: Way[] =
    feature.state === 'on' ? ['off'] : feature.state === 'off' ? ['on'] : ['on', 'off']
  const running = track !== null && track.done === null
  const waits = !running && feature.waits !== ''
  // The server's file says the new state before the change is over: it is not said until it is.
  const state = feature.state ? WORDS[feature.state] : 'Not clear'
  const word = running ? 'Changing' : waits ? 'Waiting' : state
  return (
    <Card title={feature.title} aside={<StateMark word={word} />}>
      <p className="text-[0.9375rem] leading-snug">{feature.what}</p>
      {feature.note && feature.state !== 'on' && (
        <p className="text-[0.875rem] leading-snug text-[color:var(--text-secondary)]">
          {feature.note}
        </p>
      )}
      {waits ? (
        <p className="sd-risk-note sd-risk-note--day">
          <Clock aria-hidden="true" className="size-5 shrink-0" />
          <span>{feature.waits}</span>
        </p>
      ) : (
        track && <Progress track={track} />
      )}
      {ready &&
        !running &&
        !waits &&
        ways.map((to) =>
          feature.why_not[to] ? (
            <p
              key={to}
              className="flex items-start gap-2 text-[0.875rem] leading-snug text-[color:var(--text-secondary)]"
            >
              <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span>{feature.why_not[to]}</span>
            </p>
          ) : (
            <Button
              key={to}
              variant="outline"
              className="h-12 min-w-32 self-end text-base font-semibold"
              onClick={() => onAsk(to)}
              disabled={busy}
              aria-haspopup="dialog"
              aria-label={`Turn ${to} ${feature.title}`}
            >
              Turn {to}
            </Button>
          )
        )}
    </Card>
  )
}
