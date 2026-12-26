import {
  Activity,
  ArrowRight,
  ClipboardList,
  Clock,
  FlaskConical,
  HeartPulse,
  Shield,
} from 'lucide-react'
import { Link } from 'react-router'
import { Badge } from '@/components/ui/badge'
import { RULE } from '@/lib/classes'
import { cn } from '@/lib/utils'

// SUDARSHAN M1.11: what each page answers, in a trader's words.
export default function LogsIndex() {
  const logCards = [
    {
      title: 'Live Logs',
      description:
        'Every order, change and cancel in Live mode: what was asked, and what came back',
      icon: ClipboardList,
      href: '/logs/live',
      countLabel: 'orders',
    },
    {
      title: 'Sandbox Logs',
      description: 'The same for Analyze mode, where orders go to the Sandbox',
      icon: FlaskConical,
      href: '/logs/sandbox',
      countLabel: 'sandbox',
    },
    {
      title: 'Latency Monitor',
      description: 'How long your orders took, and how much of it was Upstox',
      icon: Clock,
      href: '/logs/latency',
      countLabel: 'speed',
    },
    {
      title: 'Traffic Monitor',
      description:
        'What your phone, TradingView and other programs asked of OpenAlgo, and how fast it answered',
      icon: Activity,
      href: '/logs/traffic',
      countLabel: 'requests',
    },
    {
      title: 'Security Logs',
      description: 'Who tried to get in, and the addresses that are blocked',
      icon: Shield,
      href: '/logs/security',
      countLabel: 'security',
    },
    {
      title: 'Health Monitor',
      description: 'Whether the server is well: its memory, open files and connections',
      icon: HeartPulse,
      href: '/health',
      countLabel: 'health',
    },
  ]

  return (
    // Full bleed inside the frame; from 768 the six tiles fill the body down to the status
    // strip, the space the frame leaves (--frame-h).
    <div data-page-flush className="flex min-w-0 flex-col md:min-h-[calc(100dvh-var(--frame-h))]">
      <div
        className={cn(
          'border-line bg-surface flex items-center border-b px-3 py-3 md:min-h-12 md:py-2 xl:px-4',
          RULE
        )}
      >
        <h1 className="sr-only">Logs & Monitoring</h1>
        <p className="text-text-2 min-w-0 text-sm leading-5 md:truncate">
          What was sent, how fast it was answered, and whether the server is well and safe
        </p>
      </div>

      {/* The tiles draw their right and bottom hairlines; the last column's right one is clipped. */}
      <div className="flex flex-1 flex-col overflow-hidden">
        <ul className="-mr-px grid flex-1 grid-cols-1 md:grid-cols-2 md:grid-rows-3 lg:grid-cols-3 lg:grid-rows-2">
          {logCards.map((card) => (
            <li key={card.href} className="flex">
              <Link
                to={card.href}
                className={cn(
                  'group border-line bg-surface hover:bg-raised flex w-full gap-3 border-r border-b px-3 py-4 transition-colors duration-120 ease-out motion-reduce:transition-none md:flex-col md:justify-between md:gap-6 md:p-6',
                  'focus-visible:outline-ring focus-visible:outline-2 focus-visible:-outline-offset-2',
                  RULE
                )}
              >
                <div className="flex shrink-0 items-start justify-between">
                  <span className="border-line bg-raised flex size-9 items-center justify-center rounded-md border md:size-10">
                    <card.icon className="text-text-2 size-5" aria-hidden="true" />
                  </span>
                  <Badge variant="secondary" className="hidden md:inline-flex">
                    {card.countLabel}
                  </Badge>
                </div>
                <div className="flex min-w-0 flex-1 flex-col gap-1 md:flex-none md:gap-2">
                  <div className="flex items-center justify-between gap-3">
                    <div className="text-foreground text-base leading-6 font-semibold md:text-2xl md:leading-8 md:tracking-[-0.02em] md:font-stretch-[112.5%]">
                      {card.title}
                    </div>
                    <ArrowRight
                      className="text-text-3 group-hover:text-foreground size-4 shrink-0 transition-colors"
                      aria-hidden="true"
                    />
                  </div>
                  <p className="text-text-2 text-sm leading-5 md:min-h-10">{card.description}</p>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1 md:pt-3">
                    <Badge variant="secondary" className="md:hidden">
                      {card.countLabel}
                    </Badge>
                    <span className="text-text-3 text-xs leading-4">
                      Open {card.title.toLowerCase()}
                    </span>
                  </div>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
