// SUDARSHAN (M5.13, M5.14, M20.7): Settings > Risk. The kill switch: where it stands, turning it
// on and resuming, what its last activation did; the daily loss limit and today's figure; where
// the guard checks orders; Upstox's own kill switch, which SUDARSHAN only reads; and the
// history. Server: blueprints/sudarshan_risk.py.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  CircleCheck,
  CircleMinus,
  Crosshair,
  FlaskConical,
  Gauge,
  History,
  KeyRound,
  Loader2,
  Lock,
  OctagonX,
  Play,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  TriangleAlert,
  Weight,
} from 'lucide-react'
import { type ReactNode, useEffect } from 'react'
import { type AuditRow, type RiskStage, type RiskStatus, riskApi } from '@/api/risk'
import { useSocketContext } from '@/components/socket/SocketProvider'
import { Button } from '@/components/ui/button'
import { useBookOverlay } from '@/sudarshan/books/cards/useBookOverlay'
import { DailyCard } from '@/sudarshan/risk/DailyCard'
import { noteKillSwitch } from '@/sudarshan/risk/killSwitch'
import {
  clockOf,
  fromSurface,
  RISK_AUDIT_KEY,
  RISK_STATUS_KEY,
  StepList,
  stampOf,
  surfaceOf,
} from '@/sudarshan/risk/parts'
import { ResumeSheet } from '@/sudarshan/risk/ResumeSheet'
import {
  BAND_NOTE,
  BandCard,
  DailyLimitEditor,
  LiveLimit,
  PacingCard,
  PhraseCard,
  SandboxLimit,
  SIZE_NOTE,
  SizeCard,
} from '@/sudarshan/risk/SettingsCards'
import { TurnOnSheet } from '@/sudarshan/risk/TurnOnSheet'

const CARD = 'rounded-[1.125rem] border bg-card px-4 py-4 shadow-[var(--shadow-card)] md:px-5'
const TITLE = 'flex items-center gap-2 text-[1.0625rem] font-bold'

const STAGES: Record<RiskStage, { label: string; note: string; icon: ReactNode }> = {
  on: {
    label: 'Checks Live and Sandbox',
    note: 'New orders are checked at Upstox and in the sandbox.',
    icon: <ShieldCheck aria-hidden="true" className="size-4" />,
  },
  sandbox: {
    label: 'Sandbox only',
    note: 'Only sandbox orders are checked; your Upstox account is not touched yet.',
    icon: <FlaskConical aria-hidden="true" className="size-4" />,
  },
  off: {
    label: 'Off on this server',
    note: "The risk guard is off in this release's settings, so the kill switch is not available here.",
    icon: <ShieldOff aria-hidden="true" className="size-4" />,
  },
}

function Card({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <section className={CARD} aria-label={title}>
      <h2 className={TITLE}>
        {icon}
        {title}
      </h2>
      <div className="mt-3 flex flex-col gap-3">{children}</div>
    </section>
  )
}

function StageChip({ stage }: { stage: RiskStage }) {
  const { label, icon } = STAGES[stage]
  const tone =
    stage === 'off'
      ? 'border-[color:var(--border-strong)] text-[color:var(--text-secondary)]'
      : stage === 'sandbox'
        ? 'border-[color:var(--sandbox-border)] bg-[color:var(--sandbox-tint)] text-[color:var(--sandbox-ink)]'
        : 'border-[color:var(--live-border)] bg-[color:var(--live-tint)] text-[color:var(--live-ink)]'
  return (
    <span
      data-testid="risk-stage"
      className={`inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[0.8125rem] font-bold ${tone}`}
    >
      {icon}
      {label}
    </span>
  )
}

function SwitchChip({ on }: { on: boolean }) {
  return on ? (
    <span className="sd-risk-chip inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[0.8125rem] font-bold uppercase tracking-[0.06em]">
      <OctagonX aria-hidden="true" className="size-4" />
      On
    </span>
  ) : (
    <span className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[color:var(--border-strong)] px-3 text-[0.8125rem] font-bold uppercase tracking-[0.06em] text-[color:var(--text-secondary)]">
      <CircleMinus aria-hidden="true" className="size-4" />
      Off
    </span>
  )
}

function KillSwitchCard({
  status,
  onTurnOn,
  onResume,
}: {
  status: RiskStatus
  onTurnOn: () => void
  onResume: () => void
}) {
  const ks = status.kill_switch
  const report = ks.report
  if (!ks.known) {
    return (
      <Card title="Kill switch" icon={<OctagonX aria-hidden="true" className="size-5" />}>
        <p role="alert" className="sd-risk-note">
          <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          Its state could not be read, so new orders are refused until it can. Try again in a few
          seconds.
        </p>
      </Card>
    )
  }
  return (
    <Card title="Kill switch" icon={<OctagonX aria-hidden="true" className="size-5" />}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SwitchChip on={ks.on === true} />
        {ks.on && (
          <p className="text-[0.875rem] text-[color:var(--text-secondary)]">
            Since {clockOf(ks.since)}, from {surfaceOf(ks.surface)}
            {ks.exit_all ? ', with Exit all' : ''}
          </p>
        )}
      </div>
      <p className="text-[0.9375rem] leading-snug">
        {status.stage === 'sandbox'
          ? ks.on
            ? 'New sandbox orders are refused. Live orders are not checked: this server checks the sandbox only.'
            : "Stops every new sandbox order at once and cancels the sandbox's open orders and GTTs. Live orders are not checked and Upstox is not touched."
          : ks.on
            ? 'New orders are refused from every place. Exits and cancels still go.'
            : 'Stops every new order at once, from every place, and cancels open orders and GTTs. Exits and cancels always go.'}
      </p>
      {ks.running && (
        <output className="flex items-center gap-2 text-[0.9375rem] font-semibold">
          <Loader2 aria-hidden="true" className="size-5 animate-spin" />
          {status.stage === 'sandbox'
            ? "Being turned on: cancelling the sandbox's orders."
            : 'Being turned on: cancelling and exiting at Upstox.'}
        </output>
      )}
      {report?.restarted && (
        <p role="alert" className="sd-risk-note">
          <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          {report.restarted}
        </p>
      )}
      {report && report.steps.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <h3 className="text-[0.875rem] font-semibold text-[color:var(--text-secondary)]">
            Last time it was turned on
          </h3>
          <StepList steps={report.steps} />
        </div>
      )}
      {ks.on ? (
        <Button className="h-12 text-base" onClick={onResume} disabled={ks.running === true}>
          <Play aria-hidden="true" className="size-5" />
          Resume trading
        </Button>
      ) : (
        <Button
          variant="destructive"
          className="h-12 text-base"
          onClick={onTurnOn}
          disabled={status.stage === 'off'}
          aria-haspopup="dialog"
        >
          <OctagonX aria-hidden="true" className="size-5" />
          Turn kill switch on
        </Button>
      )}
    </Card>
  )
}

function ChecksCard({ status }: { status: RiskStatus }) {
  const { gate, upstox_kill_switch: upstox } = status
  const active = (upstox ?? []).filter((segment) => segment.active)
  return (
    <Card title="Order checks" icon={<Activity aria-hidden="true" className="size-5" />}>
      <div className="flex flex-col gap-1.5">
        <StageChip stage={status.stage} />
        <p className="text-[0.875rem] text-[color:var(--text-secondary)]">
          {STAGES[status.stage].note}
        </p>
      </div>
      <p className="text-[0.875rem]" data-testid="risk-timing">
        {gate.orders > 0 && gate.p50_ms !== null && gate.p95_ms !== null
          ? `Checking took ${gate.p50_ms} ms for a typical order and at most ${gate.p95_ms} ms for 95 in 100, over the last ${gate.orders} orders.`
          : 'No order has been checked since the app started.'}
      </p>
      {gate.last_problem && (
        <p className="flex items-start gap-2 text-[0.875rem]">
          <TriangleAlert
            aria-hidden="true"
            className="mt-0.5 size-4 shrink-0 text-[color:var(--warning-text)]"
          />
          <span>
            Last problem, {stampOf(gate.last_problem.at)}: {gate.last_problem.words}
          </span>
        </p>
      )}
      {upstox && (
        <div className="flex flex-col gap-1.5" data-testid="upstox-kill-switch">
          <h3 className="text-[0.875rem] font-semibold text-[color:var(--text-secondary)]">
            Upstox's own kill switch
          </h3>
          <p className="text-[0.8125rem] text-[color:var(--text-tertiary)]">
            Set only in the Upstox app. SUDARSHAN reads it and never changes it.
          </p>
          <ul className="flex flex-wrap gap-2">
            {active.map((segment) => (
              <li
                key={segment.segment}
                className="inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[0.8125rem] font-semibold"
              >
                {segment.on ? (
                  <OctagonX aria-hidden="true" className="size-4 text-[color:var(--down)]" />
                ) : (
                  <CircleCheck aria-hidden="true" className="size-4 text-[color:var(--live-ink)]" />
                )}
                {segment.label}: {segment.on ? 'on' : 'off'}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  )
}

function HistoryCard({ rows, loading }: { rows: AuditRow[] | undefined; loading: boolean }) {
  return (
    <Card title="History" icon={<History aria-hidden="true" className="size-5" />}>
      {loading ? (
        <p className="text-[0.875rem] text-[color:var(--text-secondary)]">Reading the history.</p>
      ) : !rows || rows.length === 0 ? (
        <p className="text-[0.875rem] text-[color:var(--text-secondary)]">
          Nothing yet. Turning the kill switch on, resuming, and every order it refuses show here.
        </p>
      ) : (
        <ol className="divide-y divide-[color:var(--divider)]">
          {rows.map((row, index) => (
            <li
              key={`${row.at}-${index}`}
              className="flex flex-col gap-0.5 py-2.5 text-[0.875rem] leading-snug"
            >
              <span className="text-[0.78125rem] font-medium text-[color:var(--text-tertiary)]">
                {stampOf(row.last_at)}
                {fromSurface(row.surface) ? `, ${fromSurface(row.surface)}` : ''}
                {row.count > 1 ? `, ${row.count} times since ${clockOf(row.at)}` : ''}
              </span>
              <span>{row.summary}</span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  )
}

/** How far the server's clock is ahead of the phone's, in ms; 0 when it did not say. */
export function serverOffset(serverTime: string | undefined, receivedAt: number): number {
  const at = serverTime ? new Date(serverTime).getTime() : Number.NaN
  return Number.isNaN(at) ? 0 : at - receivedAt
}

export default function Risk() {
  const queryClient = useQueryClient()
  const { socket } = useSocketContext()
  // The sheets live in the address, so the phone's Back closes one before it leaves the page.
  const { overlay, open: openSheet, close: closeSheet } = useBookOverlay()
  const sheet = overlay?.act === 'killswitch' ? 'on' : overlay?.act === 'resume' ? 'resume' : null
  // Not market data: read once and again on every change the server announces over Socket.IO
  // (the report of an activation is announced when it is saved). Nothing polls. A page come
  // back to the front, or a connection come back, reads again whatever the age of what it
  // holds: an announcement made meanwhile reached nobody (a sleeping phone's socket drops), and
  // the switch or the day's lock must be right the moment the page is seen again.
  const status = useQuery({
    queryKey: RISK_STATUS_KEY,
    queryFn: riskApi.status,
    refetchOnWindowFocus: 'always',
  })
  const audit = useQuery({
    queryKey: RISK_AUDIT_KEY,
    queryFn: () => riskApi.audit(50),
    refetchOnWindowFocus: 'always',
  })

  // The banner's copy follows what this page read.
  useEffect(() => {
    if (status.data) noteKillSwitch(status.data.kill_switch, status.data.stage)
  }, [status.data])

  useEffect(() => {
    if (!socket) return
    const onRisk = () => {
      void queryClient.invalidateQueries({ queryKey: RISK_STATUS_KEY })
      void queryClient.invalidateQueries({ queryKey: RISK_AUDIT_KEY })
    }
    socket.on('sudarshan_risk', onRisk)
    socket.on('sudarshan_risk_day', onRisk) // the daily loss limit locked the day
    socket.on('connect', onRisk) // back after a drop: what was announced meanwhile went to nobody
    return () => {
      socket.off('sudarshan_risk', onRisk)
      socket.off('sudarshan_risk_day', onRisk)
      socket.off('connect', onRisk)
    }
  }, [socket, queryClient])

  if (status.isPending) {
    return (
      <output className="flex items-center justify-center py-16">
        <Loader2 className="size-8 animate-spin text-muted-foreground" aria-hidden="true" />
        <span className="sr-only">Loading the risk settings</span>
      </output>
    )
  }
  if (status.isError || !status.data) {
    return (
      <div className="flex flex-col gap-4 py-6">
        <p role="alert" className="sd-risk-note">
          <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          The risk settings could not be read. Try again in a few seconds.
        </p>
        <Button className="h-12" onClick={() => status.refetch()}>
          Try again
        </Button>
      </div>
    )
  }

  const data = status.data
  // The server's clock against the phone's, as of when this status arrived (the resume hold is
  // the server's minute, whatever the phone's clock says).
  const clockOffset = serverOffset(data.server_time, status.dataUpdatedAt)
  return (
    <div className="flex flex-col gap-4 md:mx-auto md:max-w-2xl">
      <div className="flex flex-col gap-1">
        <h1 className="flex items-center gap-2 text-[1.75rem] leading-none font-bold md:text-[2rem]">
          <ShieldAlert aria-hidden="true" className="size-7" />
          Risk
        </h1>
        <p className="text-[0.9375rem] text-[color:var(--text-secondary)]">
          One switch that stops every new order, your own limits, and what the guard did.
        </p>
      </div>
      <KillSwitchCard
        status={data}
        onTurnOn={() => openSheet({ act: 'killswitch', row: null })}
        onResume={() => openSheet({ act: 'resume', row: null })}
      />
      <Card title="Daily loss limit" icon={<Lock aria-hidden="true" className="size-5" />}>
        <DailyCard status={data} receivedAt={status.dataUpdatedAt} />
        {data.settings && (
          <>
            <SandboxLimit>
              <DailyLimitEditor settings={data.settings} days={data.daily} />
            </SandboxLimit>
            <LiveLimit settings={data.settings} kind="daily" stage={data.stage}>
              <DailyLimitEditor settings={data.settings} days={data.daily} live />
            </LiveLimit>
          </>
        )}
      </Card>
      {data.settings ? (
        <>
          <Card title="Price band" icon={<Crosshair aria-hidden="true" className="size-5" />}>
            <p className="text-[0.9375rem] leading-snug">{BAND_NOTE}</p>
            <SandboxLimit>
              <BandCard settings={data.settings} />
            </SandboxLimit>
            <LiveLimit settings={data.settings} kind="band" stage={data.stage}>
              <BandCard settings={data.settings} live />
            </LiveLimit>
          </Card>
          <Card title="Order size" icon={<Weight aria-hidden="true" className="size-5" />}>
            <p className="text-[0.9375rem] leading-snug">{SIZE_NOTE}</p>
            <SandboxLimit>
              <SizeCard settings={data.settings} />
            </SandboxLimit>
            <LiveLimit settings={data.settings} kind="size" stage={data.stage}>
              <SizeCard settings={data.settings} live />
            </LiveLimit>
          </Card>
          <Card title="Orders per second" icon={<Gauge aria-hidden="true" className="size-5" />}>
            <PacingCard settings={data.settings} perSecond={data.pacing?.per_second ?? null} />
          </Card>
          <Card title="Confirm phrase" icon={<KeyRound aria-hidden="true" className="size-5" />}>
            <PhraseCard />
          </Card>
        </>
      ) : (
        <p role="alert" className="sd-risk-note">
          <TriangleAlert aria-hidden="true" className="size-5 shrink-0" />
          Your limits could not be read just now, so they cannot be changed here. Try again in a few
          seconds.
        </p>
      )}
      <ChecksCard status={data} />
      <HistoryCard rows={audit.data} loading={audit.isPending} />
      <TurnOnSheet
        open={sheet === 'on'}
        onOpenChange={(next) => (next ? openSheet({ act: 'killswitch', row: null }) : closeSheet())}
        stage={data.stage}
      />
      <ResumeSheet
        open={sheet === 'resume'}
        onOpenChange={(next) => (next ? openSheet({ act: 'resume', row: null }) : closeSheet())}
        killSwitch={data.kill_switch}
        clockOffsetMs={clockOffset}
      />
    </div>
  )
}
