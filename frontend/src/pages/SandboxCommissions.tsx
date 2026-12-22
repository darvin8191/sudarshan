import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Calculator, CircleAlert, Loader2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import {
  CHARGE_SETTINGS_KEY,
  type ChargeSettings,
  chargesErrorMessage,
  sandboxChargesApi,
} from '@/api/sandbox-charges'
import { PlanTab } from '@/components/sandbox/ChargesPlan'
import { ReportTab } from '@/components/sandbox/ChargesReport'
import { type Draft, sameAmount } from '@/components/sandbox/planDraft'
import { SandboxBand, SandboxSectionNav } from '@/components/sandbox/SandboxParts'
import { INSET, SEGMENTED_LIST, SEGMENTED_TRIGGER } from '@/components/sandbox/sandboxLook'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { PHONE_QUERY } from '@/lib/breakpoints'
import { CHARGE_WORDS, moneyOf } from '@/lib/sandboxCharges'
import { cn, makeFormatCurrency } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { showToast } from '@/utils/toast'

const TABS = ['plan', 'report'] as const
type TabName = (typeof TABS)[number]

function draftFrom(settings: ChargeSettings): Draft {
  return Object.fromEntries(
    settings.segments.map((segment) => [
      segment.key,
      { flat: segment.flat, percent: segment.percent },
    ])
  )
}

export default function SandboxCommissions() {
  const { user } = useAuthStore()
  const money = useMemo(() => moneyOf(makeFormatCurrency(user?.broker)), [user?.broker])
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const requested = searchParams.get('tab') as TabName | null
  const tab: TabName = requested && TABS.includes(requested) ? requested : 'plan'

  const settings = useQuery({ queryKey: CHARGE_SETTINGS_KEY, queryFn: sandboxChargesApi.settings })
  const [draft, setDraft] = useState<Draft>({})
  const [enabled, setEnabled] = useState(true)

  /** Put the stored plan in the fields, in place of whatever was typed. */
  const adopt = (stored: ChargeSettings) => {
    setDraft(draftFrom(stored))
    setEnabled(stored.enabled)
  }

  // On load, the fields take the stored plan.
  useEffect(() => {
    if (settings.data) {
      setDraft(draftFrom(settings.data))
      setEnabled(settings.data.enabled)
    }
  }, [settings.data])

  // A save and a reset both answer with the stored plan, and it is adopted
  // here rather than left to the effect above. The query cache keeps the same
  // object when the plan it is given is equal to the one it holds, so a reset
  // that restores what was already stored would never reach the effect, and a
  // value typed but not saved would stay on screen as if the reset had failed.
  const store = (result: { settings: ChargeSettings; message: string }) => {
    queryClient.setQueryData(CHARGE_SETTINGS_KEY, result.settings)
    adopt(result.settings)
    showToast.success(result.message, 'analyzer')
  }

  const save = useMutation({
    mutationFn: () => sandboxChargesApi.save({ enabled, segments: draft }),
    onSuccess: store,
    onError: (error) =>
      showToast.error(chargesErrorMessage(error, 'The charges could not be saved.'), 'analyzer'),
  })

  const reset = useMutation({
    mutationFn: sandboxChargesApi.reset,
    onSuccess: store,
    onError: (error) =>
      showToast.error(
        chargesErrorMessage(error, 'The defaults could not be restored.'),
        'analyzer'
      ),
  })

  // Below 768 the plan and the report become blocks and rows in place of tables.
  const phone = useMediaQuery(PHONE_QUERY)

  if (settings.isLoading) {
    return (
      <div data-page-flush className="flex min-w-0 flex-col">
        <SandboxSectionNav />
        <div className="text-text-2 flex items-center justify-center gap-2 py-24 text-sm">
          <Loader2 className="size-4 animate-spin" />
          Loading sandbox charges
        </div>
      </div>
    )
  }

  if (settings.isError || !settings.data) {
    return (
      <div data-page-flush className="flex min-w-0 flex-col">
        <SandboxSectionNav />
        <div className={cn('py-3', INSET)}>
          <Alert variant="destructive">
            <CircleAlert />
            <AlertDescription>
              {chargesErrorMessage(settings.error, 'The sandbox charges could not be loaded.')}
            </AlertDescription>
          </Alert>
        </div>
      </div>
    )
  }

  const saved = settings.data
  const crypto = saved.market === 'crypto'
  const words = CHARGE_WORDS[saved.market]
  const dirty =
    enabled !== saved.enabled ||
    saved.segments.some((segment) => {
      const typed = draft[segment.key]
      return (
        typed !== undefined &&
        (!sameAmount(typed.flat, segment.flat) || !sameAmount(typed.percent, segment.percent))
      )
    })

  return (
<<<<<<< ours
    <div className="container mx-auto py-6 px-4">
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-8 gap-4">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-2">
            <ReceiptText className="h-8 w-8" />
            Sandbox Charges
          </h1>
          <p className="text-muted-foreground mt-1">
            {crypto
              ? 'The venue fee on every sandbox trade, and what it has cost so far'
              : 'Brokerage and statutory charges on every sandbox trade, and what they have cost so far'}
          </p>
        </div>
        {/* SUDARSHAN (v0.21.0 phone review L6): the three links and the two tabs are 48 dp. */}
        <div className="flex flex-wrap gap-3">
          <Button asChild className="min-h-12">
            <Link to="/sandbox/calculator">
              <Calculator className="h-4 w-4 mr-2" />
              {words.calculator}
            </Link>
          </Button>
          <Button asChild variant="outline" className="min-h-12">
            <Link to="/sandbox">
              <Settings className="h-4 w-4 mr-2" />
              Sandbox Config
            </Link>
          </Button>
          <Button asChild variant="outline" className="min-h-12">
            <Link to="/sandbox/mypnl">
              <BarChart3 className="h-4 w-4 mr-2" />
              My P&L
            </Link>
          </Button>
        </div>
      </div>

||||||| base
    <div className="container mx-auto py-6 px-4">
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-8 gap-4">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-2">
            <ReceiptText className="h-8 w-8" />
            Sandbox Charges
          </h1>
          <p className="text-muted-foreground mt-1">
            {crypto
              ? 'The venue fee on every sandbox trade, and what it has cost so far'
              : 'Brokerage and statutory charges on every sandbox trade, and what they have cost so far'}
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button asChild>
            <Link to="/sandbox/calculator">
              <Calculator className="h-4 w-4 mr-2" />
              {words.calculator}
            </Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/sandbox">
              <Settings className="h-4 w-4 mr-2" />
              Sandbox Config
            </Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/sandbox/mypnl">
              <BarChart3 className="h-4 w-4 mr-2" />
              My P&L
            </Link>
          </Button>
        </div>
      </div>

=======
    <div data-page-flush className="flex min-w-0 flex-col">
      <h1 className="sr-only">Sandbox Charges</h1>
      <SandboxSectionNav />
>>>>>>> theirs
      <Tabs
        value={tab}
        onValueChange={(value) => setSearchParams(value === 'plan' ? {} : { tab: value })}
        className="gap-0"
      >
<<<<<<< ours
        {/* SUDARSHAN (v0.19.0 phone review L5): the two tabs wrap on a narrow phone. */}
        <TabsList className="mb-4 h-auto max-w-full flex-wrap">
          <TabsTrigger value="plan" className="min-h-12 gap-2">
            <Settings className="h-4 w-4" />
            {words.plan}
          </TabsTrigger>
          <TabsTrigger value="report" className="min-h-12 gap-2">
            <ReceiptText className="h-4 w-4" />
            Transaction Costs
          </TabsTrigger>
        </TabsList>
||||||| base
        <TabsList className="mb-4">
          <TabsTrigger value="plan" className="gap-2">
            <Settings className="h-4 w-4" />
            {words.plan}
          </TabsTrigger>
          <TabsTrigger value="report" className="gap-2">
            <ReceiptText className="h-4 w-4" />
            Transaction Costs
          </TabsTrigger>
        </TabsList>
=======
        {/* Phone: the line, then the views. 768 to 1279: the views and the link, then the line. */}
        <SandboxBand>
          <TabsList className={cn(SEGMENTED_LIST, 'order-2 md:order-1 md:h-8')}>
            <TabsTrigger value="plan" className={SEGMENTED_TRIGGER}>
              {words.plan}
            </TabsTrigger>
            <TabsTrigger value="report" className={SEGMENTED_TRIGGER}>
              Transaction Costs
            </TabsTrigger>
          </TabsList>
          <p className="text-text-2 order-1 min-w-0 basis-full text-sm leading-5 md:order-3 xl:order-2 xl:flex-1 xl:basis-0">
            {crypto
              ? 'The venue fee on every sandbox trade, and what it has cost so far'
              : 'Brokerage and statutory charges on every sandbox trade, and what they have cost so far'}
          </p>
          {!phone && (
            <Button asChild variant="outline" className="order-2 ml-auto md:h-9 xl:order-3 xl:h-8">
              <Link to="/sandbox/calculator">
                <Calculator />
                {words.calculator}
              </Link>
            </Button>
          )}
        </SandboxBand>
>>>>>>> theirs

        <TabsContent value="plan">
          <PlanTab
            saved={saved}
            draft={draft}
            enabled={enabled}
            dirty={dirty}
            money={money}
            saving={save.isPending}
            resetting={reset.isPending}
            phone={phone}
            onEnabled={setEnabled}
            onChange={(key, field, value) =>
              setDraft((current) => ({ ...current, [key]: { ...current[key], [field]: value } }))
            }
            onSave={() => save.mutate()}
            onReset={() => reset.mutateAsync()}
          />
        </TabsContent>

        <TabsContent value="report">
          <ReportTab money={money} market={saved.market} phone={phone} />
        </TabsContent>
      </Tabs>
    </div>
  )
}
<<<<<<< ours

// ---------------------------------------------------------------------------
// Brokerage plan
// ---------------------------------------------------------------------------

interface PlanTabProps {
  saved: ChargeSettings
  draft: Draft
  enabled: boolean
  dirty: boolean
  money: Money
  saving: boolean
  resetting: boolean
  onEnabled: (enabled: boolean) => void
  onChange: (key: string, field: 'flat' | 'percent', value: string) => void
  onSave: () => void
  onReset: () => Promise<unknown>
}

function PlanTab({
  saved,
  draft,
  enabled,
  dirty,
  money,
  saving,
  resetting,
  onEnabled,
  onChange,
  onSave,
  onReset,
}: PlanTabProps) {
  const [confirmReset, setConfirmReset] = useState(false)
  const crypto = saved.market === 'crypto'
  const none = CHARGE_WORDS[saved.market].none
  const groups = useMemo(() => {
    const order: string[] = []
    const byGroup: Record<string, ChargeSegment[]> = {}
    for (const segment of saved.segments) {
      if (!byGroup[segment.group]) {
        byGroup[segment.group] = []
        order.push(segment.group)
      }
      byGroup[segment.group].push(segment)
    }
    return order.map((name) => ({ name, segments: byGroup[name] }))
  }, [saved.segments])

  const valid = saved.segments.every((segment) => {
    const typed = draft[segment.key]
    return typed === undefined || (isAmount(typed.flat) && isAmount(typed.percent))
  })

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="flex items-start justify-between gap-6 p-6">
          <div className="space-y-1">
            <Label htmlFor="charges-enabled" className="text-base font-semibold">
              Charge sandbox trades
            </Label>
            <p className="text-sm text-muted-foreground">
              {!enabled
                ? 'Sandbox trades cost nothing. Results will look better than the same trades would in a live account.'
                : crypto
                  ? 'Every sandbox trade pays the venue fee entered below. It is taken from the available balance when the order fills.'
                  : 'Every sandbox trade pays brokerage and statutory charges. They are taken from the available balance when the order fills.'}
            </p>
          </div>
          {/* SUDARSHAN: the 44 x 24 switch takes a tap 12 px around it, a 48 dp target (rules
              file); the label's words still toggle it. The inset starts inside the switch's
              2 px border, so it is 14 px (v0.21.0 phone review L1: 12 gave 64 x 44). */}
          <Switch
            id="charges-enabled"
            checked={enabled}
            onCheckedChange={onEnabled}
            className="relative after:absolute after:-inset-[14px] after:content-['']"
          />
        </CardContent>
      </Card>

      <Card className={cn(!enabled && 'opacity-60')}>
        <CardHeader>
          <CardTitle>{crypto ? 'Venue fee' : 'Brokerage plan'}</CardTitle>
          <CardDescription>
            {crypto
              ? 'Enter the fee your venue charges on each order. When both an amount and a percentage are set, the lower of the two is charged on each executed order. Set either to 0 to leave it out. Until a fee is entered, trades cost nothing here.'
              : 'Enter what your broker charges in each segment. When both an amount and a percentage are set, the lower of the two is charged on each executed order. Set either to 0 to leave it out.'}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Segment</TableHead>
                  <TableHead className="w-36">Per executed order</TableHead>
                  <TableHead className="w-36">% of trade value</TableHead>
                  <TableHead>Charged as</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {groups.map((group) => (
                  <Fragment key={group.name}>
                    <TableRow className="bg-muted/40 hover:bg-muted/40">
                      <TableCell
                        colSpan={4}
                        className="py-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground"
                      >
                        {group.name}
                      </TableCell>
                    </TableRow>
                    {group.segments.map((segment) => {
                      const typed = draft[segment.key] ?? {
                        flat: segment.flat,
                        percent: segment.percent,
                      }
                      const changed =
                        !sameAmount(typed.flat, segment.flat) ||
                        !sameAmount(typed.percent, segment.percent)
                      return (
                        <TableRow key={segment.key}>
                          <TableCell>
                            <div className="font-semibold">{segment.label}</div>
                            <div className="text-xs text-muted-foreground">
                              {segment.applies_to}
                            </div>
                          </TableCell>
                          <TableCell>
                            <Input
                              type="number"
                              inputMode="decimal"
                              min="0"
                              max={saved.limits.flat_max}
                              step="any"
                              className="h-12" // SUDARSHAN (L5): a 48 dp target
                              aria-label={`${segment.label} amount per executed order`}
                              aria-invalid={!isAmount(typed.flat)}
                              value={typed.flat}
                              onChange={(event) =>
                                onChange(segment.key, 'flat', event.target.value)
                              }
                            />
                          </TableCell>
                          <TableCell>
                            <Input
                              type="number"
                              inputMode="decimal"
                              min="0"
                              max={saved.limits.percent_max}
                              step="any"
                              className="h-12" // SUDARSHAN (L5): a 48 dp target
                              aria-label={`${segment.label} percentage of trade value`}
                              aria-invalid={!isAmount(typed.percent)}
                              value={typed.percent}
                              onChange={(event) =>
                                onChange(segment.key, 'percent', event.target.value)
                              }
                            />
                          </TableCell>
                          <TableCell className="text-sm">
                            <span data-testid={`plan-${segment.key}`}>
                              {describePlan(typed.flat, typed.percent, money, none)}
                            </span>
                            {changed && (
                              <Badge variant="secondary" className="ml-2">
                                Not saved
                              </Badge>
                            )}
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </Fragment>
                ))}
              </TableBody>
            </Table>
          </div>

          <div className="mt-6 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
            <Button
              variant="outline"
              className="min-h-12" // SUDARSHAN (L5)
              onClick={() => setConfirmReset(true)}
              disabled={saving || resetting}
            >
              <RotateCcw className="h-4 w-4 mr-2" />
              Reset to defaults
            </Button>
            <div className="flex items-center gap-3">
              <span className="text-sm text-muted-foreground">
                {dirty
                  ? 'You have changes that are not saved.'
                  : 'Saved. Applies to the next trade.'}
              </span>
              <Button
                className="min-h-12" // SUDARSHAN (L5)
                onClick={onSave}
                disabled={!dirty || !valid || saving || resetting}
              >
                {saving ? (
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                ) : (
                  <Save className="h-4 w-4 mr-2" />
                )}
                Save charges
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {crypto ? (
        <Card className={cn(!enabled && 'opacity-60')}>
          <CardHeader>
            <CardTitle>Nothing is added to the fee</CardTitle>
            <CardDescription>
              A crypto trade is charged the fee above and nothing else. If your venue adds a tax or
              a levy to its fee, include it in the fee you enter.
            </CardDescription>
          </CardHeader>
        </Card>
      ) : (
        <StatutoryCard saved={saved} enabled={enabled} />
      )}

      <Card>
        <CardHeader>
          <CardTitle>What the sandbox does not charge</CardTitle>
          <CardDescription>
            {crypto
              ? 'A live account can cost more than the sandbox in these cases.'
              : 'A live account will cost a little more than the sandbox in these cases.'}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="list-disc space-y-2 pl-5 text-sm text-muted-foreground">
            {(crypto ? NOT_CHARGED_CRYPTO : NOT_CHARGED_INDIAN).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Dialog open={confirmReset} onOpenChange={setConfirmReset}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Reset charges to the defaults?</DialogTitle>
            <DialogDescription>
              {crypto
                ? 'The fee goes back to the default, which is no fee, and charges are switched on. Your trades, positions, funds and the charges already paid are not changed.'
                : 'The brokerage plan goes back to the default for every segment and charges are switched on. Your trades, positions, funds and the charges already paid are not changed.'}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirmReset(false)}>
              Cancel
            </Button>
            <Button
              disabled={resetting}
              onClick={() =>
                onReset()
                  .catch(() => undefined)
                  .finally(() => setConfirmReset(false))
              }
            >
              {resetting && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              Reset charges
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/** What a live Indian account pays that the sandbox leaves out. */
const NOT_CHARGED_INDIAN = [
  'Depository (DP) charges when delivery shares are sold.',
  'STT on an option that is held to expiry and exercised. A position settled at expiry is closed without an order and pays no charges.',
  'A delivery buy and sell on the same day pays delivery rates on both. A broker bills that pair at intraday rates.',
  'Agricultural commodities and NCDEX contracts use the MCX rates for other commodities.',
  "STT and stamp duty are rounded to the nearest rupee on each trade. A contract note rounds them once on the day's total, so a day of many small trades can differ from it by a rupee or two.",
]

/** What a live crypto account pays that the sandbox leaves out. */
const NOT_CHARGED_CRYPTO = [
  "Anything at all, until you enter your venue's fee above. That fee is charged as entered, with nothing added to it.",
  'A different fee for an order that adds to the book and one that takes from it. One fee applies to every executed order.',
  'Any tax or levy your venue adds to its fee, unless you include it in the fee you enter.',
]

function StatutoryCard({ saved, enabled }: { saved: ChargeSettings; enabled: boolean }) {
  return (
    <Card className={cn(!enabled && 'opacity-60')}>
      <CardHeader>
        <CardTitle>Statutory charges</CardTitle>
        <CardDescription>
          Added to every trade on top of brokerage. The exchanges and the government set these and
          they are the same at every broker, so they cannot be changed here. Rates as of{' '}
          {saved.statutory_as_of}.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Segment</TableHead>
                <TableHead>STT / CTT</TableHead>
                <TableHead>Exchange transaction charges</TableHead>
                <TableHead>SEBI charges</TableHead>
                <TableHead>Stamp duty</TableHead>
                <TableHead>GST</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {saved.segments.map((segment) => (
                <TableRow key={segment.key}>
                  <TableCell className="font-semibold">{segment.label}</TableCell>
                  <TableCell>{sttText(segment.statutory)}</TableCell>
                  <TableCell>{exchangeText(segment)}</TableCell>
                  <TableCell>{rateText(segment.statutory.sebi)}</TableCell>
                  <TableCell>{rateText(segment.statutory.stamp_buy, ' on buy')}</TableCell>
                  <TableCell>{rateText(segment.statutory.gst)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <p className="mt-4 text-sm text-muted-foreground">
          GST is charged on brokerage, exchange transaction charges and SEBI charges. STT, CTT and
          stamp duty are a percentage of the trade value; on options that is the premium. STT and
          stamp duty are rounded to the nearest rupee, as on a contract note.
        </p>
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------------------
// Transaction cost report
// ---------------------------------------------------------------------------

function ReportTab({ money, market }: { money: Money; market: ChargeMarket }) {
  const crypto = market === 'crypto'
  const lines = chargeLinesFor(market)
  const [typed, setTyped] = useState(defaultRange)
  const [range, setRange] = useState(typed)
  const report = useQuery({
    queryKey: costReportKey(range.from, range.to),
    queryFn: () => sandboxChargesApi.report(range.from, range.to),
  })

  const data: CostReport | undefined = report.data
  const statutory = data ? data.totals.total_charges - data.totals.brokerage : 0
  const share =
    data && data.totals.turnover > 0
      ? `${((data.totals.total_charges / data.totals.turnover) * 100).toFixed(3)}% of turnover`
      : 'No turnover'

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="flex flex-col gap-4 p-6 md:flex-row md:items-end">
          <div className="space-y-2">
            <Label htmlFor="report-from">From</Label>
            <Input
              id="report-from"
              type="date"
              value={typed.from}
              max={typed.to}
              onChange={(event) =>
                setTyped((current) => ({ ...current, from: event.target.value }))
              }
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="report-to">To</Label>
            <Input
              id="report-to"
              type="date"
              value={typed.to}
              min={typed.from}
              onChange={(event) => setTyped((current) => ({ ...current, to: event.target.value }))}
            />
          </div>
          <Button onClick={() => setRange(typed)} disabled={!typed.from || !typed.to}>
            Show
          </Button>
          <div className="md:ml-auto">
            <Button
              variant="outline"
              disabled={!data || data.trades_total === 0}
              onClick={() => {
                window.location.href = costReportExportUrl(range.from, range.to)
              }}
            >
              <Download className="h-4 w-4 mr-2" />
              Export CSV
            </Button>
          </div>
        </CardContent>
      </Card>

      {report.isLoading && (
        <div className="flex items-center justify-center py-16 text-muted-foreground">
          <Loader2 className="mr-2 h-5 w-5 animate-spin" />
          Loading transaction costs
        </div>
      )}

      {report.isError && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>
            {chargesErrorMessage(report.error, 'The report could not be loaded.')}
          </AlertDescription>
        </Alert>
      )}

      {data && data.trades_total === 0 && (
        <Card>
          <CardContent className="py-12 text-center text-muted-foreground">
            <ReceiptText className="h-12 w-12 mx-auto mb-4 opacity-50" />
            <p>No sandbox trades between these dates.</p>
            <p className="text-sm mt-2">
              Charges are recorded on each trade as it fills, from the release that introduced them.
            </p>
          </CardContent>
        </Card>
      )}

      {data && data.trades_total > 0 && (
        <>
          {/* SUDARSHAN (L5): one figure a row on a phone, where two left a rupee total no room. */}
          <div
            className={cn(
              'grid grid-cols-1 gap-4 sm:grid-cols-2',
              crypto ? 'lg:grid-cols-3' : 'lg:grid-cols-5'
            )}
          >
            <SummaryCard
              label={crypto ? 'Total fees' : 'Total charges'}
              value={money(data.totals.total_charges)}
              note={share}
              strong
            />
            {!crypto && <SummaryCard label="Brokerage" value={money(data.totals.brokerage)} />}
            {!crypto && <SummaryCard label="Statutory charges" value={money(statutory)} />}
            <SummaryCard label="Turnover" value={money(data.totals.turnover)} />
            <SummaryCard label="Trades" value={String(data.totals.trades)} />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>By segment</CardTitle>
            </CardHeader>
            <CardContent>
              <CostTable
                first="Segment"
                rows={data.by_segment.map((bucket) => ({ ...bucket, name: bucket.label }))}
                totals={data.totals}
                lines={lines}
                money={money}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>By day</CardTitle>
            </CardHeader>
            <CardContent>
              <CostTable
                first="Date"
                rows={data.by_day.map((bucket) => ({ ...bucket, name: bucket.date }))}
                totals={data.totals}
                lines={lines}
                money={money}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Trades</CardTitle>
              <CardDescription>
                {data.trades_listed < data.trades_total
                  ? `The latest ${data.trades_listed} of ${data.trades_total} trades. The totals above cover all of them, and the CSV lists every one.`
                  : `All ${data.trades_total} trades in this range, latest first.`}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Time</TableHead>
                      <TableHead>Symbol</TableHead>
                      <TableHead>Action</TableHead>
                      <TableHead className="text-right">Qty</TableHead>
                      <TableHead className="text-right">Price</TableHead>
                      <TableHead className="text-right">Turnover</TableHead>
                      {lines.map((line) => (
                        <TableHead key={line.key} className="text-right">
                          {line.short}
                        </TableHead>
                      ))}
                      <TableHead className="text-right">Total</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.trades.map((trade) => (
                      <TableRow key={trade.tradeid}>
                        <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                          {trade.timestamp}
                        </TableCell>
                        <TableCell>
                          <div className="font-semibold">{trade.symbol}</div>
                          <div className="text-xs text-muted-foreground">
                            {trade.exchange} {trade.product}, {trade.segment_label}
                          </div>
                        </TableCell>
                        <TableCell>
                          <Badge variant={trade.action === 'BUY' ? 'default' : 'destructive'}>
                            {trade.action}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-right">{trade.quantity}</TableCell>
                        <TableCell className="text-right">{money(trade.price)}</TableCell>
                        <TableCell className="text-right">{money(trade.turnover)}</TableCell>
                        {lines.map((line) => (
                          <TableCell key={line.key} className="text-right">
                            {money(trade[line.key])}
                          </TableCell>
                        ))}
                        <TableCell className="text-right font-semibold">
                          {money(trade.total_charges)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

function SummaryCard({
  label,
  value,
  note,
  strong,
}: {
  label: string
  value: string
  note?: string
  strong?: boolean
}) {
  return (
    <Card className={cn(strong && 'border-2 border-primary')}>
      <CardContent className="p-4">
        <div className="text-sm text-muted-foreground">{label}</div>
        <div className="text-2xl font-bold">{value}</div>
        {note && <div className="text-xs text-muted-foreground mt-1">{note}</div>}
      </CardContent>
    </Card>
  )
}

interface CostRow extends ChargeBreakdown {
  name: string
  trades: number
  turnover: number
}

function CostTable({
  first,
  rows,
  totals,
  lines,
  money,
}: {
  first: string
  rows: CostRow[]
  totals: ChargeBreakdown & { trades: number; turnover: number }
  /** The lines of the market the account is on. */
  lines: ChargeLine[]
  money: Money
}) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{first}</TableHead>
            <TableHead className="text-right">Trades</TableHead>
            <TableHead className="text-right">Turnover</TableHead>
            {lines.map((line) => (
              <TableHead key={line.key} className="text-right">
                {line.short}
              </TableHead>
            ))}
            <TableHead className="text-right">Total</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.name}>
              <TableCell className="font-semibold whitespace-nowrap">{row.name}</TableCell>
              <TableCell className="text-right">{row.trades}</TableCell>
              <TableCell className="text-right">{money(row.turnover)}</TableCell>
              {lines.map((line) => (
                <TableCell key={line.key} className="text-right">
                  {money(row[line.key])}
                </TableCell>
              ))}
              <TableCell className="text-right font-semibold">{money(row.total_charges)}</TableCell>
            </TableRow>
          ))}
          <TableRow className="bg-muted/40 font-semibold hover:bg-muted/40">
            <TableCell>Total</TableCell>
            <TableCell className="text-right">{totals.trades}</TableCell>
            <TableCell className="text-right">{money(totals.turnover)}</TableCell>
            {lines.map((line) => (
              <TableCell key={line.key} className="text-right">
                {money(totals[line.key])}
              </TableCell>
            ))}
            <TableCell className="text-right">{money(totals.total_charges)}</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </div>
  )
}
||||||| base

// ---------------------------------------------------------------------------
// Brokerage plan
// ---------------------------------------------------------------------------

interface PlanTabProps {
  saved: ChargeSettings
  draft: Draft
  enabled: boolean
  dirty: boolean
  money: Money
  saving: boolean
  resetting: boolean
  onEnabled: (enabled: boolean) => void
  onChange: (key: string, field: 'flat' | 'percent', value: string) => void
  onSave: () => void
  onReset: () => Promise<unknown>
}

function PlanTab({
  saved,
  draft,
  enabled,
  dirty,
  money,
  saving,
  resetting,
  onEnabled,
  onChange,
  onSave,
  onReset,
}: PlanTabProps) {
  const [confirmReset, setConfirmReset] = useState(false)
  const crypto = saved.market === 'crypto'
  const none = CHARGE_WORDS[saved.market].none
  const groups = useMemo(() => {
    const order: string[] = []
    const byGroup: Record<string, ChargeSegment[]> = {}
    for (const segment of saved.segments) {
      if (!byGroup[segment.group]) {
        byGroup[segment.group] = []
        order.push(segment.group)
      }
      byGroup[segment.group].push(segment)
    }
    return order.map((name) => ({ name, segments: byGroup[name] }))
  }, [saved.segments])

  const valid = saved.segments.every((segment) => {
    const typed = draft[segment.key]
    return typed === undefined || (isAmount(typed.flat) && isAmount(typed.percent))
  })

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="flex items-start justify-between gap-6 p-6">
          <div className="space-y-1">
            <Label htmlFor="charges-enabled" className="text-base font-semibold">
              Charge sandbox trades
            </Label>
            <p className="text-sm text-muted-foreground">
              {!enabled
                ? 'Sandbox trades cost nothing. Results will look better than the same trades would in a live account.'
                : crypto
                  ? 'Every sandbox trade pays the venue fee entered below. It is taken from the available balance when the order fills.'
                  : 'Every sandbox trade pays brokerage and statutory charges. They are taken from the available balance when the order fills.'}
            </p>
          </div>
          <Switch id="charges-enabled" checked={enabled} onCheckedChange={onEnabled} />
        </CardContent>
      </Card>

      <Card className={cn(!enabled && 'opacity-60')}>
        <CardHeader>
          <CardTitle>{crypto ? 'Venue fee' : 'Brokerage plan'}</CardTitle>
          <CardDescription>
            {crypto
              ? 'Enter the fee your venue charges on each order. When both an amount and a percentage are set, the lower of the two is charged on each executed order. Set either to 0 to leave it out. Until a fee is entered, trades cost nothing here.'
              : 'Enter what your broker charges in each segment. When both an amount and a percentage are set, the lower of the two is charged on each executed order. Set either to 0 to leave it out.'}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Segment</TableHead>
                  <TableHead className="w-36">Per executed order</TableHead>
                  <TableHead className="w-36">% of trade value</TableHead>
                  <TableHead>Charged as</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {groups.map((group) => (
                  <Fragment key={group.name}>
                    <TableRow className="bg-muted/40 hover:bg-muted/40">
                      <TableCell
                        colSpan={4}
                        className="py-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground"
                      >
                        {group.name}
                      </TableCell>
                    </TableRow>
                    {group.segments.map((segment) => {
                      const typed = draft[segment.key] ?? {
                        flat: segment.flat,
                        percent: segment.percent,
                      }
                      const changed =
                        !sameAmount(typed.flat, segment.flat) ||
                        !sameAmount(typed.percent, segment.percent)
                      return (
                        <TableRow key={segment.key}>
                          <TableCell>
                            <div className="font-semibold">{segment.label}</div>
                            <div className="text-xs text-muted-foreground">
                              {segment.applies_to}
                            </div>
                          </TableCell>
                          <TableCell>
                            <Input
                              type="number"
                              inputMode="decimal"
                              min="0"
                              max={saved.limits.flat_max}
                              step="any"
                              aria-label={`${segment.label} amount per executed order`}
                              aria-invalid={!isAmount(typed.flat)}
                              value={typed.flat}
                              onChange={(event) =>
                                onChange(segment.key, 'flat', event.target.value)
                              }
                            />
                          </TableCell>
                          <TableCell>
                            <Input
                              type="number"
                              inputMode="decimal"
                              min="0"
                              max={saved.limits.percent_max}
                              step="any"
                              aria-label={`${segment.label} percentage of trade value`}
                              aria-invalid={!isAmount(typed.percent)}
                              value={typed.percent}
                              onChange={(event) =>
                                onChange(segment.key, 'percent', event.target.value)
                              }
                            />
                          </TableCell>
                          <TableCell className="text-sm">
                            <span data-testid={`plan-${segment.key}`}>
                              {describePlan(typed.flat, typed.percent, money, none)}
                            </span>
                            {changed && (
                              <Badge variant="secondary" className="ml-2">
                                Not saved
                              </Badge>
                            )}
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </Fragment>
                ))}
              </TableBody>
            </Table>
          </div>

          <div className="mt-6 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
            <Button
              variant="outline"
              onClick={() => setConfirmReset(true)}
              disabled={saving || resetting}
            >
              <RotateCcw className="h-4 w-4 mr-2" />
              Reset to defaults
            </Button>
            <div className="flex items-center gap-3">
              <span className="text-sm text-muted-foreground">
                {dirty
                  ? 'You have changes that are not saved.'
                  : 'Saved. Applies to the next trade.'}
              </span>
              <Button onClick={onSave} disabled={!dirty || !valid || saving || resetting}>
                {saving ? (
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                ) : (
                  <Save className="h-4 w-4 mr-2" />
                )}
                Save charges
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {crypto ? (
        <Card className={cn(!enabled && 'opacity-60')}>
          <CardHeader>
            <CardTitle>Nothing is added to the fee</CardTitle>
            <CardDescription>
              A crypto trade is charged the fee above and nothing else. If your venue adds a tax or
              a levy to its fee, include it in the fee you enter.
            </CardDescription>
          </CardHeader>
        </Card>
      ) : (
        <StatutoryCard saved={saved} enabled={enabled} />
      )}

      <Card>
        <CardHeader>
          <CardTitle>What the sandbox does not charge</CardTitle>
          <CardDescription>
            {crypto
              ? 'A live account can cost more than the sandbox in these cases.'
              : 'A live account will cost a little more than the sandbox in these cases.'}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="list-disc space-y-2 pl-5 text-sm text-muted-foreground">
            {(crypto ? NOT_CHARGED_CRYPTO : NOT_CHARGED_INDIAN).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Dialog open={confirmReset} onOpenChange={setConfirmReset}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Reset charges to the defaults?</DialogTitle>
            <DialogDescription>
              {crypto
                ? 'The fee goes back to the default, which is no fee, and charges are switched on. Your trades, positions, funds and the charges already paid are not changed.'
                : 'The brokerage plan goes back to the default for every segment and charges are switched on. Your trades, positions, funds and the charges already paid are not changed.'}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirmReset(false)}>
              Cancel
            </Button>
            <Button
              disabled={resetting}
              onClick={() =>
                onReset()
                  .catch(() => undefined)
                  .finally(() => setConfirmReset(false))
              }
            >
              {resetting && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              Reset charges
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/** What a live Indian account pays that the sandbox leaves out. */
const NOT_CHARGED_INDIAN = [
  'Depository (DP) charges when delivery shares are sold.',
  'STT on an option that is held to expiry and exercised. A position settled at expiry is closed without an order and pays no charges.',
  'A delivery buy and sell on the same day pays delivery rates on both. A broker bills that pair at intraday rates.',
  'Agricultural commodities and NCDEX contracts use the MCX rates for other commodities.',
  "STT and stamp duty are rounded to the nearest rupee on each trade. A contract note rounds them once on the day's total, so a day of many small trades can differ from it by a rupee or two.",
]

/** What a live crypto account pays that the sandbox leaves out. */
const NOT_CHARGED_CRYPTO = [
  "Anything at all, until you enter your venue's fee above. That fee is charged as entered, with nothing added to it.",
  'A different fee for an order that adds to the book and one that takes from it. One fee applies to every executed order.',
  'Any tax or levy your venue adds to its fee, unless you include it in the fee you enter.',
]

function StatutoryCard({ saved, enabled }: { saved: ChargeSettings; enabled: boolean }) {
  return (
    <Card className={cn(!enabled && 'opacity-60')}>
      <CardHeader>
        <CardTitle>Statutory charges</CardTitle>
        <CardDescription>
          Added to every trade on top of brokerage. The exchanges and the government set these and
          they are the same at every broker, so they cannot be changed here. Rates as of{' '}
          {saved.statutory_as_of}.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Segment</TableHead>
                <TableHead>STT / CTT</TableHead>
                <TableHead>Exchange transaction charges</TableHead>
                <TableHead>SEBI charges</TableHead>
                <TableHead>Stamp duty</TableHead>
                <TableHead>GST</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {saved.segments.map((segment) => (
                <TableRow key={segment.key}>
                  <TableCell className="font-semibold">{segment.label}</TableCell>
                  <TableCell>{sttText(segment.statutory)}</TableCell>
                  <TableCell>{exchangeText(segment)}</TableCell>
                  <TableCell>{rateText(segment.statutory.sebi)}</TableCell>
                  <TableCell>{rateText(segment.statutory.stamp_buy, ' on buy')}</TableCell>
                  <TableCell>{rateText(segment.statutory.gst)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <p className="mt-4 text-sm text-muted-foreground">
          GST is charged on brokerage, exchange transaction charges and SEBI charges. STT, CTT and
          stamp duty are a percentage of the trade value; on options that is the premium. STT and
          stamp duty are rounded to the nearest rupee, as on a contract note.
        </p>
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------------------
// Transaction cost report
// ---------------------------------------------------------------------------

function ReportTab({ money, market }: { money: Money; market: ChargeMarket }) {
  const crypto = market === 'crypto'
  const lines = chargeLinesFor(market)
  const [typed, setTyped] = useState(defaultRange)
  const [range, setRange] = useState(typed)
  const report = useQuery({
    queryKey: costReportKey(range.from, range.to),
    queryFn: () => sandboxChargesApi.report(range.from, range.to),
  })

  const data: CostReport | undefined = report.data
  const statutory = data ? data.totals.total_charges - data.totals.brokerage : 0
  const share =
    data && data.totals.turnover > 0
      ? `${((data.totals.total_charges / data.totals.turnover) * 100).toFixed(3)}% of turnover`
      : 'No turnover'

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="flex flex-col gap-4 p-6 md:flex-row md:items-end">
          <div className="space-y-2">
            <Label htmlFor="report-from">From</Label>
            <Input
              id="report-from"
              type="date"
              value={typed.from}
              max={typed.to}
              onChange={(event) =>
                setTyped((current) => ({ ...current, from: event.target.value }))
              }
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="report-to">To</Label>
            <Input
              id="report-to"
              type="date"
              value={typed.to}
              min={typed.from}
              onChange={(event) => setTyped((current) => ({ ...current, to: event.target.value }))}
            />
          </div>
          <Button onClick={() => setRange(typed)} disabled={!typed.from || !typed.to}>
            Show
          </Button>
          <div className="md:ml-auto">
            <Button
              variant="outline"
              disabled={!data || data.trades_total === 0}
              onClick={() => {
                window.location.href = costReportExportUrl(range.from, range.to)
              }}
            >
              <Download className="h-4 w-4 mr-2" />
              Export CSV
            </Button>
          </div>
        </CardContent>
      </Card>

      {report.isLoading && (
        <div className="flex items-center justify-center py-16 text-muted-foreground">
          <Loader2 className="mr-2 h-5 w-5 animate-spin" />
          Loading transaction costs
        </div>
      )}

      {report.isError && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>
            {chargesErrorMessage(report.error, 'The report could not be loaded.')}
          </AlertDescription>
        </Alert>
      )}

      {data && data.trades_total === 0 && (
        <Card>
          <CardContent className="py-12 text-center text-muted-foreground">
            <ReceiptText className="h-12 w-12 mx-auto mb-4 opacity-50" />
            <p>No sandbox trades between these dates.</p>
            <p className="text-sm mt-2">
              Charges are recorded on each trade as it fills, from the release that introduced them.
            </p>
          </CardContent>
        </Card>
      )}

      {data && data.trades_total > 0 && (
        <>
          <div
            className={cn('grid grid-cols-2 gap-4', crypto ? 'lg:grid-cols-3' : 'lg:grid-cols-5')}
          >
            <SummaryCard
              label={crypto ? 'Total fees' : 'Total charges'}
              value={money(data.totals.total_charges)}
              note={share}
              strong
            />
            {!crypto && <SummaryCard label="Brokerage" value={money(data.totals.brokerage)} />}
            {!crypto && <SummaryCard label="Statutory charges" value={money(statutory)} />}
            <SummaryCard label="Turnover" value={money(data.totals.turnover)} />
            <SummaryCard label="Trades" value={String(data.totals.trades)} />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>By segment</CardTitle>
            </CardHeader>
            <CardContent>
              <CostTable
                first="Segment"
                rows={data.by_segment.map((bucket) => ({ ...bucket, name: bucket.label }))}
                totals={data.totals}
                lines={lines}
                money={money}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>By day</CardTitle>
            </CardHeader>
            <CardContent>
              <CostTable
                first="Date"
                rows={data.by_day.map((bucket) => ({ ...bucket, name: bucket.date }))}
                totals={data.totals}
                lines={lines}
                money={money}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Trades</CardTitle>
              <CardDescription>
                {data.trades_listed < data.trades_total
                  ? `The latest ${data.trades_listed} of ${data.trades_total} trades. The totals above cover all of them, and the CSV lists every one.`
                  : `All ${data.trades_total} trades in this range, latest first.`}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Time</TableHead>
                      <TableHead>Symbol</TableHead>
                      <TableHead>Action</TableHead>
                      <TableHead className="text-right">Qty</TableHead>
                      <TableHead className="text-right">Price</TableHead>
                      <TableHead className="text-right">Turnover</TableHead>
                      {lines.map((line) => (
                        <TableHead key={line.key} className="text-right">
                          {line.short}
                        </TableHead>
                      ))}
                      <TableHead className="text-right">Total</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.trades.map((trade) => (
                      <TableRow key={trade.tradeid}>
                        <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                          {trade.timestamp}
                        </TableCell>
                        <TableCell>
                          <div className="font-semibold">{trade.symbol}</div>
                          <div className="text-xs text-muted-foreground">
                            {trade.exchange} {trade.product}, {trade.segment_label}
                          </div>
                        </TableCell>
                        <TableCell>
                          <Badge variant={trade.action === 'BUY' ? 'default' : 'destructive'}>
                            {trade.action}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-right">{trade.quantity}</TableCell>
                        <TableCell className="text-right">{money(trade.price)}</TableCell>
                        <TableCell className="text-right">{money(trade.turnover)}</TableCell>
                        {lines.map((line) => (
                          <TableCell key={line.key} className="text-right">
                            {money(trade[line.key])}
                          </TableCell>
                        ))}
                        <TableCell className="text-right font-semibold">
                          {money(trade.total_charges)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

function SummaryCard({
  label,
  value,
  note,
  strong,
}: {
  label: string
  value: string
  note?: string
  strong?: boolean
}) {
  return (
    <Card className={cn(strong && 'border-2 border-primary')}>
      <CardContent className="p-4">
        <div className="text-sm text-muted-foreground">{label}</div>
        <div className="text-2xl font-bold">{value}</div>
        {note && <div className="text-xs text-muted-foreground mt-1">{note}</div>}
      </CardContent>
    </Card>
  )
}

interface CostRow extends ChargeBreakdown {
  name: string
  trades: number
  turnover: number
}

function CostTable({
  first,
  rows,
  totals,
  lines,
  money,
}: {
  first: string
  rows: CostRow[]
  totals: ChargeBreakdown & { trades: number; turnover: number }
  /** The lines of the market the account is on. */
  lines: ChargeLine[]
  money: Money
}) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{first}</TableHead>
            <TableHead className="text-right">Trades</TableHead>
            <TableHead className="text-right">Turnover</TableHead>
            {lines.map((line) => (
              <TableHead key={line.key} className="text-right">
                {line.short}
              </TableHead>
            ))}
            <TableHead className="text-right">Total</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.name}>
              <TableCell className="font-semibold whitespace-nowrap">{row.name}</TableCell>
              <TableCell className="text-right">{row.trades}</TableCell>
              <TableCell className="text-right">{money(row.turnover)}</TableCell>
              {lines.map((line) => (
                <TableCell key={line.key} className="text-right">
                  {money(row[line.key])}
                </TableCell>
              ))}
              <TableCell className="text-right font-semibold">{money(row.total_charges)}</TableCell>
            </TableRow>
          ))}
          <TableRow className="bg-muted/40 font-semibold hover:bg-muted/40">
            <TableCell>Total</TableCell>
            <TableCell className="text-right">{totals.trades}</TableCell>
            <TableCell className="text-right">{money(totals.turnover)}</TableCell>
            {lines.map((line) => (
              <TableCell key={line.key} className="text-right">
                {money(totals[line.key])}
              </TableCell>
            ))}
            <TableCell className="text-right">{money(totals.total_charges)}</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </div>
  )
}
=======
>>>>>>> theirs
