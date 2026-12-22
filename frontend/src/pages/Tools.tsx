import { Link } from 'react-router'
<<<<<<< ours
import { type Tool, tools } from '@/lib/tools'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'

// SUDARSHAN M11.13 (T2): every tile on the brand tint with its tool's icon, in place of a palette
// colour per tile, and on a phone the tools laid out for it first, then the wide-screen pages
// under a heading that says so. The registry stays the one list (lib/tools.ts).

function ToolTile({ tool }: { tool: Tool }) {
  const Icon = tool.icon
  return (
    <Link
      to={tool.href}
      className="flex h-full min-h-12 items-start gap-3 rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)] outline-none hover:border-[color:var(--brand)] focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className="flex size-10 shrink-0 items-center justify-center rounded-[0.75rem] bg-[color:var(--brand-tint)] text-[color:var(--brand)]">
        <Icon aria-hidden="true" className="size-5" />
      </span>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-[0.9375rem] leading-tight font-bold">{tool.title}</span>
        <span className="text-[0.8125rem] leading-snug text-[color:var(--text-tertiary)]">
          {tool.description}
        </span>
      </span>
    </Link>
  )
}

function Grid({ items }: { items: Tool[] }) {
  return (
    <ul className="grid grid-cols-1 gap-2.5 md:grid-cols-2 md:gap-4 lg:grid-cols-3">
      {items.map((tool) => (
        <li key={tool.href}>
          <ToolTile tool={tool} />
        </li>
      ))}
    </ul>
  )
}
||||||| base
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { tools } from '@/lib/tools'
=======
import { PageHeader } from '@/components/ui/page-header'
import { tools } from '@/lib/tools'
>>>>>>> theirs

export default function Tools() {
  const phone = usePhoneLayout()
  const forPhone = tools.filter((tool) => tool.phone)
  const wide = tools.filter((tool) => !tool.phone)
  return (
<<<<<<< ours
    <div className="flex flex-col gap-4 md:gap-6 md:py-2">
      <div>
        <h1 className="sd-display text-[1.75rem] leading-none font-bold md:text-[2rem]">Tools</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Analytical tools for options trading and market analysis
        </p>
      </div>
      {phone ? (
        <>
          {forPhone.length > 0 && (
            <section aria-labelledby="sd-tools-phone" className="flex flex-col gap-2">
              <h2 id="sd-tools-phone" className="text-[0.9375rem] font-bold">
                Made for the phone
              </h2>
              <Grid items={forPhone} />
            </section>
          )}
          <section aria-labelledby="sd-tools-wide" className="flex flex-col gap-2">
            <h2 id="sd-tools-wide" className="text-[0.9375rem] font-bold">
              Best on a wide screen
            </h2>
            <p className="-mt-1 text-[0.8125rem] text-[color:var(--text-tertiary)]">
              Laid out for a tablet or a computer.
            </p>
            <Grid items={wide} />
          </section>
        </>
      ) : (
        <Grid items={tools} />
      )}
||||||| base
    <div className="py-6 space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold">Tools</h1>
        <p className="text-muted-foreground mt-1">
          Analytical tools for options trading and market analysis
        </p>
      </div>

      {/* Tool Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {tools.map((tool) => (
          <Link key={tool.href} to={tool.href}>
            <Card className="h-full hover:shadow-lg transition-shadow cursor-pointer group">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div
                    className={`w-10 h-10 rounded-lg ${tool.color} flex items-center justify-center`}
                  >
                    <span className="text-white font-bold text-sm">
                      {tool.title
                        .split(' ')
                        .map((w) => w[0])
                        .join('')}
                    </span>
                  </div>
                </div>
                <CardTitle className="flex items-center gap-2 group-hover:text-primary transition-colors">
                  {tool.title}
                  <ArrowRight className="h-4 w-4 opacity-0 group-hover:opacity-100 transition-opacity" />
                </CardTitle>
                <CardDescription>{tool.description}</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-sm text-muted-foreground">Click to open {tool.title}</div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>
=======
    <div data-page-flush className="flex flex-col">
      <PageHeader
        title="Tools"
        description="Analytical tools for options trading and market analysis"
        className="max-md:[&_[data-slot=page-header-title]]:sr-only max-md:[&_[data-slot=page-header-description]]:whitespace-normal"
      />

      {/* Tiles on hairlines: the registry's order, read across the rows. */}
      <div className="grid grid-cols-1 md:grid-cols-3 xl:grid-cols-4">
        {tools.map((tool) => (
          <Link
            key={tool.href}
            to={tool.href}
            className="group border-line flex min-h-24 flex-col gap-2 border-b p-3 transition-colors duration-120 ease-out [--tw-border-style:var(--rule-style)] hover:bg-raised focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring motion-reduce:transition-none md:min-h-38 md:border-r md:[&:nth-child(3n)]:border-r-0 xl:min-h-37 xl:p-4 xl:[&:nth-child(3n)]:border-r xl:[&:nth-child(4n)]:border-r-0"
          >
            <div className="flex items-center gap-3">
              <span className="bg-raised text-text-2 group-hover:bg-pressed inline-flex size-7 shrink-0 items-center justify-center rounded-md font-mono text-xs">
                {tool.title
                  .split(' ')
                  .map((w) => w[0])
                  .join('')}
              </span>
              <div className="text-foreground min-w-0 flex-1 text-sm leading-5 font-semibold">
                {tool.title}
              </div>
              <ArrowRight className="text-text-3 group-hover:text-foreground size-4 shrink-0 transition-colors" />
            </div>
            <div className="text-text-2 text-xs leading-4">{tool.description}</div>
            <div className="text-text-3 mt-auto pt-1 text-xs leading-4">
              Click to open {tool.title}
            </div>
          </Link>
        ))}
      </div>
>>>>>>> theirs
    </div>
  )
}
