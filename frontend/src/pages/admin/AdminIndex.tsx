import {
  Activity,
  ArrowRight,
  Bot,
  Calendar,
  Clock,
  Gauge,
  Globe,
  MonitorSmartphone,
  Shield,
  Snowflake,
  Zap,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { adminApi } from '@/api/admin'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { AdminStats } from '@/types/admin'
import { AdminBand, AdminPage, AdminPanel, RULE } from './AdminParts'

export default function AdminIndex() {
  const [stats, setStats] = useState<AdminStats | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const data = await adminApi.getStats()
        setStats(data)
      } catch (_error) {
      } finally {
        setIsLoading(false)
      }
    }

    fetchStats()
  }, [])

  // SUDARSHAN M1.11: what each page is for, in a trader's words.
  const adminCards = [
    {
      title: 'Freeze Quantity',
      description: 'The most an exchange takes in one F&O order; a larger one is split',
      icon: Snowflake,
      href: '/admin/freeze',
      count: stats?.freeze_count,
      countLabel: 'entries',
    },
    {
      title: 'Market Holidays',
      description: 'The days each exchange is closed',
      icon: Calendar,
      href: '/admin/holidays',
      count: stats?.holiday_count,
      countLabel: 'holidays',
    },
    {
      title: 'Market Timings',
      description: 'When each exchange opens and closes',
      icon: Clock,
      href: '/admin/timings',
      count: 7,
      countLabel: 'exchanges',
    },
    {
      title: 'Security Dashboard',
      description: 'Who tried to get in, and the addresses that are blocked',
      icon: Shield,
      href: '/logs/security',
      countLabel: 'monitoring',
    },
    {
      title: 'Traffic Dashboard',
      description: 'What was asked of OpenAlgo, and how fast it answered',
      icon: Activity,
      href: '/logs/traffic',
      countLabel: 'monitoring',
    },
    {
      title: 'Latency Dashboard',
      description: 'How long your orders took, and how much of it was Upstox',
      icon: Zap,
      href: '/logs/latency',
      countLabel: 'monitoring',
    },
    {
      title: 'Diagnostics',
      description: 'Recent faults, a speed check, and a report to download for support',
      icon: Gauge,
      href: '/admin/diagnostics',
      countLabel: 'troubleshoot',
    },
    {
      title: 'Agent Config',
      description:
        'Which AI model the Agent uses, its key, and whether it may trade or search the web',
      icon: Bot,
      href: '/agent/config',
      countLabel: 'models and keys',
    },
    {
      title: 'Remote MCP',
      description: 'AI apps outside OpenAlgo: let one in, see what it asked, or stop them all',
      icon: Globe,
      href: '/admin/remote-mcp',
      countLabel: 'AI clients',
    },
    {
      title: 'Device sign-in',
      description: 'Sign-in with a code for the mobile and TV apps, and whether they may trade',
      icon: MonitorSmartphone,
      href: '/admin/device-sign-in',
      countLabel: 'mobile and TV',
    },
  ]

  return (
    <AdminPage
      title="Admin Dashboard"
      aria-busy={isLoading || undefined}
      // The first load blocks the page, so nothing is acted on before the data arrives.
      inert={isLoading || undefined}
    >
      <AdminBand description="The market's limits, days and hours, and who and what may use this app" />

      {/* Tiles on hairlines: the grid runs one pixel past the edge so the last column's rule is clipped. */}
      <div className="overflow-hidden">
        <div className="-mr-px grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5">
          {adminCards.map((card) => {
            // The first two counts come from the stats call; until it answers they are placeholders.
            const counting = isLoading && 'count' in card && card.count === undefined
            return (
              // Phones: a list row (icon, then title, count and arrow on one line). From 768:
              // a tile (icon and count, then title and arrow, the description, the footer).
              <Link
                key={card.href}
                to={card.href}
                className={cn(
                  'group bg-surface grid grid-cols-[1.75rem_minmax(0,1fr)_auto_auto] content-start gap-x-3 border-r border-b border-line p-3 transition-colors duration-120 hover:bg-raised focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring motion-reduce:transition-none md:grid-cols-[minmax(0,1fr)_auto] md:grid-rows-[auto_auto_auto_1fr] md:gap-x-2 lg:min-h-43 xl:p-4',
                  RULE
                )}
              >
                <span className="bg-raised group-hover:bg-pressed col-start-1 row-span-3 row-start-1 flex size-7 items-center justify-center self-start rounded-md md:row-span-1 md:row-start-1">
                  <card.icon aria-hidden="true" className="text-text-2 size-4" />
                </span>
                {counting ? (
                  <Skeleton className="col-start-3 row-start-1 h-5 w-16 self-center md:col-span-2 md:col-start-1 md:justify-self-end" />
                ) : card.count !== undefined ? (
                  <Badge
                    variant="secondary"
                    className="col-start-3 row-start-1 self-center font-mono md:col-span-2 md:col-start-1 md:justify-self-end"
                  >
                    {card.count} {card.countLabel}
                  </Badge>
                ) : null}
                <span className="text-foreground col-start-2 row-start-1 self-center text-sm leading-5 font-semibold md:col-start-1 md:row-start-2 md:mt-3">
                  {card.title}
                </span>
                <ArrowRight
                  aria-hidden="true"
                  className="text-text-3 group-hover:text-foreground col-start-4 row-start-1 size-4 self-center md:col-start-2 md:row-start-2 md:mt-3 md:justify-self-end"
                />
                <span className="text-text-2 col-span-3 col-start-2 row-start-2 pt-1 text-xs leading-4 md:col-span-2 md:col-start-1 md:row-start-3">
                  {card.description}
                </span>
                <span className="text-text-3 col-span-3 col-start-2 row-start-3 pt-1 text-xs leading-4 md:col-span-2 md:col-start-1 md:row-start-4 md:self-end md:pt-4">
                  Open {card.title.toLowerCase()}
                </span>
              </Link>
            )
          })}
        </div>
      </div>

      <AdminPanel title="About Admin Settings" className={cn('border-b border-line', RULE)}>
        <div className="text-text-2 space-y-2 px-(--card-pad) py-3 text-sm leading-5">
          <p>What the first three pages change:</p>
          <ul className="list-disc space-y-1 pl-5">
            <li>
              <strong className="text-foreground font-semibold">Freeze Quantity:</strong> The most
              the exchange takes in one order of a future or an option. A larger order is split by
              itself.
            </li>
            <li>
              <strong className="text-foreground font-semibold">Market Holidays:</strong> The days
              on which the exchanges are closed (NSE, BSE, NFO, BFO, MCX, CDS, BCD).
            </li>
            <li>
              <strong className="text-foreground font-semibold">Market Timings:</strong> When each
              exchange opens and closes, special sessions like Muhurat trading included.
            </li>
          </ul>
        </div>
      </AdminPanel>
    </AdminPage>
  )
}
