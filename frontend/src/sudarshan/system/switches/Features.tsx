// SUDARSHAN (M20.8, D25): the Features page. One card for each feature that only reads or tells:
// whether it is on, what it does, what it still needs, and a button that turns it the other way
// with the account password. The server's own small program does the change and may restart the
// app with it, so the page keeps asking until the answer is there. What can send an order or
// guards one is shown with its state and changed on the server. Server: sudarshan/switches,
// blueprints/sudarshan_switches.py.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, Clock, Loader2, ToggleRight, TriangleAlert } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { type FeatureSwitch, type FeaturesState, switchesApi, type Way } from '@/api/switches'
import { Button } from '@/components/ui/button'
import { whenOf } from '@/sudarshan/system/words'
import { ChangeSheet } from './ChangeSheet'
import { InstallCard } from './InstallCard'
import { Card, StateMark } from './parts'
import { begin, follow, type Track } from './progress'
import { SwitchCard } from './SwitchCard'

export const FEATURES_KEY = ['sudarshan-features'] as const
/** While a change runs; otherwise what the page shows changes only from this page. */
const ASK_MS = 2_000
const LOOK_MS = 60_000

function Groups({
  state,
  track,
  onAsk,
}: {
  state: FeaturesState
  track: Track | null
  onAsk: (feature: FeatureSwitch, to: Way) => void
}) {
  const groups = useMemo(() => [...new Set(state.switches.map((one) => one.group))], [state])
  const busy = track !== null && track.done === null
  return groups.map((group) => (
    <section key={group} aria-label={group} className="flex flex-col gap-3">
      <h2 className="pt-2 text-[1.0625rem] font-bold text-[color:var(--text-secondary)]">
        {group}
      </h2>
      {state.switches
        .filter((one) => one.group === group)
        .map((one) => (
          <SwitchCard
            key={one.id}
            feature={one}
            ready={state.ready}
            track={track?.switch === one.id ? track : null}
            busy={busy}
            onAsk={(to) => onAsk(one, to)}
          />
        ))}
    </section>
  ))
}

function OnTheServer({ state }: { state: FeaturesState }) {
  return (
    <Card level="h2" title="Changed on the server">
      <p className="text-[0.9375rem] leading-snug">
        What can send, change or cancel an order, or guards one, is never changed from a phone. This
        is how the server has it now.
      </p>
      <ul className="divide-y divide-[color:var(--divider)]">
        {state.fixed.map((one) => (
          <li key={one.id} className="flex flex-col gap-0.5 py-2.5">
            <div className="flex items-start justify-between gap-3">
              <span className="text-[0.9375rem] font-semibold">{one.title}</span>
              <StateMark word={one.state} />
            </div>
            {one.why && (
              <p className="text-[0.875rem] leading-snug text-[color:var(--text-secondary)]">
                {one.why}
              </p>
            )}
          </li>
        ))}
      </ul>
    </Card>
  )
}

function LastChanges({ state }: { state: FeaturesState }) {
  if (state.last.length === 0) return null
  return (
    <Card level="h2" title="Last changes">
      <ul className="divide-y divide-[color:var(--divider)]">
        {state.last.map((one) => {
          const [Icon, tone] = one.ok
            ? [CircleCheck, 'text-[color:var(--live-ink)]']
            : one.waits
              ? [Clock, 'text-[color:var(--warning-text)]']
              : [TriangleAlert, 'text-[color:var(--down)]']
          return (
            <li key={one.id} className="flex items-start gap-2 py-2.5 text-[0.875rem]">
              <Icon aria-hidden="true" className={`mt-0.5 size-4 shrink-0 ${tone}`} />
              <span className="leading-snug">
                {one.text}{' '}
                <span className="text-[color:var(--text-secondary)]">{whenOf(one.at)}</span>
              </span>
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

export default function Features() {
  const queryClient = useQueryClient()
  const [track, setTrack] = useState<Track | null>(null)
  const [sheet, setSheet] = useState<{ feature: FeatureSwitch; to: Way } | null>(null)
  const [open, setOpen] = useState(false)
  const running = track !== null && track.done === null

  const query = useQuery({
    queryKey: FEATURES_KEY,
    queryFn: switchesApi.state,
    refetchInterval: running ? ASK_MS : LOOK_MS,
    refetchOnWindowFocus: true,
    retry: false,
  })
  const { data, isError, dataUpdatedAt, errorUpdatedAt } = query

  useEffect(() => {
    const at = Math.max(dataUpdatedAt, errorUpdatedAt)
    if (at === 0) return
    setTrack((now) => follow(now, { state: isError ? null : (data ?? null), at }))
  }, [data, isError, dataUpdatedAt, errorUpdatedAt])

  if (query.isPending) {
    return (
      <output className="flex items-center justify-center py-16">
        <Loader2 className="size-8 animate-spin text-muted-foreground" aria-hidden="true" />
        <span className="sr-only">Reading which features are on</span>
      </output>
    )
  }
  if (!data) {
    return (
      <div className="flex flex-col gap-4 py-6">
        <p role="alert" className="sd-risk-note">
          <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          Which features are on could not be read. Only the owner's account can open this page. Try
          again in a few seconds.
        </p>
        <Button className="h-12" onClick={() => query.refetch()}>
          Try again
        </Button>
      </div>
    )
  }

  const waiting = data.switches.filter((one) => one.waits !== '')
  return (
    <div className="flex flex-col gap-4 md:mx-auto md:max-w-2xl">
      <div className="flex flex-col gap-1">
        <h1 className="flex items-center gap-2 text-[1.75rem] leading-none font-bold md:text-[2rem]">
          <ToggleRight aria-hidden="true" className="size-7" />
          Features
        </h1>
        <p className="text-[0.9375rem] text-[color:var(--text-secondary)]">
          Turn on and off what only reads or tells. Your password is asked every time, and every
          change comes on Telegram.
        </p>
      </div>
      {!data.ready && <InstallCard installed={data.installed} guide={data.guide} />}
      {data.ready && data.market_until && (
        <p className="sd-risk-note sd-risk-note--day">
          <Clock aria-hidden="true" className="size-5 shrink-0" />
          <span>
            The market is open, or opens soon. Nothing can be turned on before {data.market_until},
            and what restarts SUDARSHAN itself or the price feed cannot be turned off before then.
          </span>
        </p>
      )}
      {waiting.length > 0 && (
        <p className="sd-risk-note sd-risk-note--day">
          <Clock aria-hidden="true" className="size-5 shrink-0" />
          <span>
            A change waits for the market's close: {waiting.map((one) => one.title).join(', ')}. The
            server finishes it by itself.
          </span>
        </p>
      )}
      <Groups
        state={data}
        track={track}
        onAsk={(feature, to) => {
          setSheet({ feature, to })
          setOpen(true)
        }}
      />
      <LastChanges state={data} />
      <OnTheServer state={data} />
      {sheet && (
        <ChangeSheet
          feature={sheet.feature}
          to={sheet.to}
          open={open}
          onOpenChange={(next) => {
            setOpen(next)
            if (!next) void queryClient.invalidateQueries({ queryKey: FEATURES_KEY })
          }}
          onAsked={(id) => {
            setTrack(begin(id, sheet.feature.id, sheet.to))
            setOpen(false)
            void queryClient.invalidateQueries({ queryKey: FEATURES_KEY })
          }}
        />
      )}
    </div>
  )
}
