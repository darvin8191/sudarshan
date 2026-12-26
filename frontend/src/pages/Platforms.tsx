import { ArrowRight, BarChart3, Lightbulb, LineChart } from 'lucide-react'
import { Link } from 'react-router'
import { PageBand, PageRoot, RULE, TABLET } from '@/components/platforms/parts'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

// SUDARSHAN M1.11: this page's sentences are in a trader's words.
export default function Platforms() {
  const platforms = [
    {
      title: 'TradingView',
      description: 'Charts whose alerts and Pine Script strategies can place orders here',
      icon: BarChart3,
      href: '/tradingview',
    },
    {
      title: 'GoCharting',
      description: 'Charts made for the Indian markets, whose alerts can place orders here',
      icon: LineChart,
      href: '/gocharting',
    },
    {
      title: 'Chartink',
      description: 'Stock scans of your own, whose results can place orders here',
      icon: Lightbulb,
      href: '/chartink',
    },
  ]

  return (
    <PageRoot>
      <PageBand
        title="Trading Platforms"
        description="Let the alerts of a charting platform place orders here"
      />

      {/* One row of three from 1024; a list of rows below it. */}
      <div className={cn('grid border-b border-line lg:grid-cols-3', RULE)}>
        {platforms.map((platform) => (
          <Link
            key={platform.href}
            to={platform.href}
            className={cn(
              'group relative flex items-center gap-4 border-b border-line p-3 transition-colors last:border-b-0 hover:bg-raised focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring',
              'lg:min-h-[264px] lg:flex-col lg:items-start lg:gap-0 lg:border-r lg:border-b-0 lg:p-6 lg:last:border-r-0',
              RULE
            )}
          >
            <div className="flex size-10 shrink-0 items-center justify-center rounded-md border border-line bg-raised text-foreground">
              <platform.icon className="size-5" />
            </div>
            <div className="min-w-0 flex-1 lg:mt-auto lg:flex-none lg:pt-12">
              <div className="text-base leading-6 font-semibold text-foreground lg:text-2xl lg:leading-8 lg:tracking-[-0.02em] lg:font-stretch-[112.5%]">
                {platform.title}
              </div>
              <div className="mt-0.5 text-sm leading-5 text-text-2 lg:mt-2">
                {platform.description}
              </div>
              <div className="mt-1 text-xs leading-4 text-text-3 lg:mt-4">
                Set up {platform.title}
              </div>
            </div>
            <ArrowRight className="size-4 shrink-0 text-text-3 transition-colors group-hover:text-foreground lg:absolute lg:top-6 lg:right-6" />
          </Link>
        ))}
      </div>

      {/* Information Section */}
      <div className={cn('border-b border-line p-3 xl:p-4', RULE)}>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-4 sm:rounded-md sm:border sm:border-line sm:bg-raised sm:pr-3">
          <Alert className="sm:border-0 sm:bg-transparent">
            <Lightbulb />
            <AlertTitle>Getting Started</AlertTitle>
            <AlertDescription>
              A platform sends its alerts to an address of yours. Make your API key first (API Key
              in the menu), then open the platform here to get that address and the message to paste
              into the alert.
            </AlertDescription>
          </Alert>
          <Button
            asChild
            variant="outline"
            className={cn('h-11 w-full shrink-0 sm:h-8 sm:w-auto', TABLET)}
          >
            <a href="https://docs.openalgo.in" target="_blank" rel="noopener noreferrer">
              View Documentation
            </a>
          </Button>
        </div>
      </div>
    </PageRoot>
  )
}
