<<<<<<< ours
import { Download, Loader2, Pencil, RefreshCw, X } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
||||||| base
import { Download, Loader2, Pencil, RefreshCw, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
=======
// The engine's glyph set has no pencil; this one stays until the engine draws one.
import { Pencil } from 'lucide-react'
import { useCallback, useEffect, useId, useInsertionEffect, useMemo, useRef, useState } from 'react'
>>>>>>> theirs
import { tradingApi } from '@/api/trading'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/page-loader'
import { ChromeIcon } from '@/lib/trading/glyphs'
import { cn, makeFormatCurrency, sanitizeCSV } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { onModeChange, useThemeStore } from '@/stores/themeStore'
// SUDARSHAN v0.25.0: what a GTT cancelled or changed does, in a trader's words.
import { gttCancelledToast, gttChangedToast } from '@/sudarshan/books/protect/protect'
// SUDARSHAN B1 (M5.6): what became of a cancel, so the phone's GTT cards hold theirs.
import {
  answerBody,
  answeredHeld,
  heldText,
  refusalReason,
  thrownOutcome,
  withoutCode,
} from '@/sudarshan/books/sendOutcome'
import type { SendOutcome } from '@/sudarshan/books/sent'
import { GTT_STATUS, GTT_STATUS_OTHER, SIDE_BADGE } from '@/sudarshan/books/tableColours' // SUDARSHAN B8 (M6.6)
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'
import type { GttOrder } from '@/types/trading'
import { showToast } from '@/utils/toast'
import { SideTag, TABLE, TD, TH, TH_NUM } from './dock/cells'

// SUDARSHAN B1 (M5.6, M6.1): the phone's GTT cards, loaded only where they are shown.
const GttCards = lazy(() =>
  import('@/sudarshan/books/cards/GttCards').then((module) => ({ default: module.GttCards }))
)

interface ModifyForm {
  trigger_type: 'SINGLE' | 'OCO'
  action: string
  product: string
  pricetype: string
  quantity: number
  // SINGLE: entry/limit price; for OCO this is unused (each leg has its own limit).
  price: number
  // Stoploss leg trigger + limit (OCO uses both; SINGLE may use triggerprice_sl alone).
  triggerprice_sl: number
  stoploss: number
  // Target leg trigger + limit (OCO uses both; SINGLE may use triggerprice_tg alone).
  triggerprice_tg: number
  target: number
}

<<<<<<< ours
// SUDARSHAN B8 (M6.6): a tint and the same hue's ink, with the status word.
const gttStatusColor = GTT_STATUS
||||||| base
const gttStatusColor: Record<string, string> = {
  active: 'bg-blue-500',
  triggered: 'bg-green-500',
  cancelled: 'bg-gray-500',
  expired: 'bg-gray-500',
  rejected: 'bg-red-500',
  disabled: 'bg-amber-500',
  deleted: 'bg-gray-500',
}
=======
/**
 * A trigger's status as a status pill: the dot carries the tone and the word
 * stays the broker's. Active is a working state, so its dot is text-2 like a
 * working order's; a status not listed here gets the empty ring.
 */
const GTT_STATUS_VARIANT: Record<
  string,
  'status-working' | 'status-done' | 'status-failed' | 'status-warning' | 'status-off'
> = {
  active: 'status-working',
  triggered: 'status-done',
  cancelled: 'status-off',
  expired: 'status-off',
  rejected: 'status-failed',
  disabled: 'status-warning',
  deleted: 'status-off',
}
>>>>>>> theirs

/** A GTT row is not a chart link, so its cells take the books' metrics without the pointer. */
const GTD = cn(TD, 'py-1.5')
/** Text buttons above the book: 44 on a phone, 36 on a touch tablet. */
const TOOL_TOUCH =
  'max-md:h-11 max-md:px-3 max-md:text-sm md:pointer-coarse:h-9 md:pointer-coarse:px-3'
/** Icon buttons in a row, by the same rule. */
const ICON_TOUCH = 'max-md:size-11 md:pointer-coarse:size-9'
/** A field label in a dense form: the micro label. */
const FIELD_LABEL = 'text-xs font-medium uppercase tracking-[0.06em] text-text-3 font-stretch-[90%]'
const FIELD_INPUT = 'h-8 text-right font-mono tabular-nums'

function formatPrices(prices: number[], formatCurrency: (n: number) => string): string {
  if (!prices || prices.length === 0) return '--'
  return prices.map((p) => formatCurrency(p)).join(' / ')
}

function formatDateTime(iso?: string): string {
  if (!iso) return '--'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

interface GttTabProps {
  /**
   * Asked before a cancel or a modify leaves for the broker; true refuses
   * and the host has already said why. The trading dock supplies one so a
   * GTT cannot be changed under a replaying chart, where no other order route
   * on the page will act. The order book page passes nothing.
   */
  refuse?: () => boolean
<<<<<<< ours
  /**
   * SUDARSHAN B1: a card per GTT, with a sheet each, in place of the action row
   * and the table (the order book page on a phone). Modify and Cancel are this
   * tab's own, and the modify dialog is the same.
   */
  cards?: boolean
||||||| base
=======
  /**
   * Told how many triggers the tab is showing once a read lands, or null
   * when the book could not be read. The trading dock puts it on the tab's
   * badge; it changes nothing the tab fetches.
   */
  onRows?: (count: number | null) => void
>>>>>>> theirs
}

<<<<<<< ours
export default function GttTab({ refuse, cards = false }: GttTabProps = {}) {
||||||| base
export default function GttTab({ refuse }: GttTabProps = {}) {
=======
export default function GttTab({ refuse, onRows }: GttTabProps = {}) {
>>>>>>> theirs
  const { apiKey, user } = useAuthStore()
  // SUDARSHAN v0.25.0: its toasts say where the GTT is, as the sandbox's own GTT toasts do.
  const sandbox = useThemeStore((state) => state.appMode) === 'analyzer'
  const formatCurrency = useMemo(() => makeFormatCurrency(user?.broker), [user?.broker])

  const [gtts, setGtts] = useState<GttOrder[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [cancellingId, setCancellingId] = useState<string | null>(null)

  // Modify dialog state
  const [modifyOpen, setModifyOpen] = useState(false)
  const [modifyingGtt, setModifyingGtt] = useState<GttOrder | null>(null)
  const [modifyForm, setModifyForm] = useState<ModifyForm | null>(null)
  const [isSavingModify, setIsSavingModify] = useState(false)

  // Read through a ref so the dock's callback is not a dependency of the
  // fetch: a new callback must never start a new read. Updated after each
  // commit rather than during render, which React may throw away.
  const onRowsRef = useRef(onRows)
  useInsertionEffect(() => {
    onRowsRef.current = onRows
  })

  const fetchGtts = useCallback(
    async (showRefresh = false) => {
      if (!apiKey) {
        setIsLoading(false)
        return
      }
      if (showRefresh) setIsRefreshing(true)
      try {
        // History included: a fired or cancelled trigger stays visible with
        // its status badge instead of vanishing from the tab.
        const response = await tradingApi.getGttOrderbook(apiKey, 'all')
        if (response.status === 'success') {
          const rows = (response.data as GttOrder[]) ?? []
          setGtts(rows)
          setError(null)
          onRowsRef.current?.(rows.length)
        } else {
          // 501 (broker lacks native GTT, or analyze mode) — treat as empty, show hint
          setGtts([])
          setError(response.message || 'GTT orders are not available')
          onRowsRef.current?.(null)
        }
      } catch (e) {
        const axiosError = e as { response?: { data?: { message?: string }; status?: number } }
        const status = axiosError.response?.status
        const msg =
          axiosError.response?.data?.message ||
          (status === 501
            ? 'GTT orders are not supported for this broker yet'
            : 'Failed to fetch GTT orders')
        setGtts([])
        setError(msg)
        onRowsRef.current?.(null)
      } finally {
        setIsLoading(false)
        setIsRefreshing(false)
      }
    },
    [apiKey]
  )

  useEffect(() => {
    fetchGtts()
  }, [fetchGtts])

  useEffect(() => {
    const unsubscribe = onModeChange(() => fetchGtts())
    return () => unsubscribe()
  }, [fetchGtts])

<<<<<<< ours
  // SUDARSHAN B1 (M5.6): returns what became of the cancel, so the phone holds its
  // Cancel (src/sudarshan/books/sent.ts). One that may have reached the broker is
  // "not confirmed", never "failed"; Upstox's refusal shows without its error code.
  const handleCancel = async (triggerId: string): Promise<SendOutcome> => {
    if (refuse?.()) return 'refused'
||||||| base
  const handleCancel = async (triggerId: string) => {
    if (refuse?.()) return
=======
  const fieldId = useId()

  const handleCancel = async (triggerId: string) => {
    if (refuse?.()) return
>>>>>>> theirs
    setCancellingId(triggerId)
    try {
      const response = await tradingApi.cancelGttOrder(triggerId)
      if (response.status === 'success') {
        // SUDARSHAN v0.25.0: which GTT, by what it would have done, never its id first.
        const said = gttCancelledToast(
          gtts.find((gtt) => String(gtt.trigger_id) === triggerId),
          triggerId,
          sandbox
        )
        if (said.detail) showToast.success(said.text, 'orders', { description: said.detail })
        else showToast.success(said.text, 'orders')
        // Give the broker a moment to reflect the change.
        setTimeout(() => fetchGtts(true), 800)
        return 'sent'
      }
      const held = answeredHeld(response)
      if (held) {
        showToast.warning(heldText('gttCancel', held, response), 'orders')
        setTimeout(() => fetchGtts(true), 800)
        return held
      }
      showToast.error(withoutCode(response.message) || 'Failed to cancel GTT', 'orders')
    } catch (e) {
      const outcome = thrownOutcome(e)
      if (outcome !== 'refused') {
        showToast.warning(heldText('gttCancel', outcome, answerBody(e)), 'orders')
        setTimeout(() => fetchGtts(true), 800)
        return outcome
      }
      showToast.error(withoutCode(refusalReason(e)) || 'Failed to cancel GTT', 'orders')
    } finally {
      setCancellingId(null)
    }
    return 'refused'
  }

  const openModify = (gtt: GttOrder) => {
    if (refuse?.()) return
    setModifyingGtt(gtt)

    const isOco = gtt.trigger_type === 'two-leg'
    const firstLeg = gtt.legs[0] ?? {
      action: 'BUY',
      quantity: 0,
      price: 0,
      pricetype: 'LIMIT',
      product: 'CNC',
    }
    // OCO legs come in ascending trigger order: [stoploss_leg, target_leg].
    const targetLeg = gtt.legs[1] ?? firstLeg

    setModifyForm({
      trigger_type: isOco ? 'OCO' : 'SINGLE',
      action: String(firstLeg.action || '').toUpperCase(),
      product: String(firstLeg.product || 'CNC'),
      pricetype: String(firstLeg.pricetype || 'LIMIT'),
      quantity: Number(firstLeg.quantity) || 0,
      price: Number(firstLeg.price) || 0,
      // OCO legs come in ascending trigger order: [stoploss_leg, target_leg].
      // SINGLE: only one of triggerprice_sl/triggerprice_tg is used (heuristic: index 0).
      triggerprice_sl: isOco
        ? Number(gtt.trigger_prices[0] ?? 0)
        : Number(gtt.trigger_prices[0] ?? 0),
      stoploss: isOco ? Number(firstLeg.price) || 0 : 0,
      triggerprice_tg: isOco ? Number(gtt.trigger_prices[1] ?? 0) : 0,
      target: isOco ? Number(targetLeg.price) || 0 : 0,
    })
    setModifyOpen(true)
  }

  const saveModify = async () => {
    if (!modifyingGtt || !modifyForm) return
    // Asked again here: a replay can start while the dialog stands open.
    if (refuse?.()) return
    if (modifyForm.quantity <= 0 || modifyForm.price < 0) {
      showToast.error('Quantity and limit price must be positive', 'orders')
      return
    }
    if (modifyForm.trigger_type === 'SINGLE') {
      if (modifyForm.triggerprice_sl <= 0 && modifyForm.triggerprice_tg <= 0) {
        // SUDARSHAN v0.25.0: the box's own label, never the field's name ("triggerprice_sl").
        showToast.error('Enter a trigger price.', 'orders')
        return
      }
    } else {
      if (
        modifyForm.triggerprice_sl <= 0 ||
        modifyForm.triggerprice_tg <= 0 ||
        modifyForm.stoploss <= 0 ||
        modifyForm.target <= 0
      ) {
        showToast.error(
          'Enter all four prices: Stoploss Trigger, Stoploss Limit, Target Trigger and Target Limit.',
          'orders'
        )
        return
      }
      if (modifyForm.triggerprice_sl >= modifyForm.triggerprice_tg) {
        showToast.error('Stoploss trigger must be less than target trigger', 'orders')
        return
      }
    }

    setIsSavingModify(true)
    try {
      const payload = {
        symbol: modifyingGtt.symbol,
        exchange: modifyingGtt.exchange,
        trigger_type: modifyForm.trigger_type,
        action: modifyForm.action,
        product: modifyForm.product,
        pricetype: modifyForm.pricetype,
        quantity: modifyForm.quantity,
        price: modifyForm.price,
        triggerprice_sl: modifyForm.triggerprice_sl,
        triggerprice_tg: modifyForm.triggerprice_tg,
        stoploss: modifyForm.trigger_type === 'OCO' ? modifyForm.stoploss : null,
        target: modifyForm.trigger_type === 'OCO' ? modifyForm.target : null,
        strategy: 'GTT Modify',
      }
      const response = await tradingApi.modifyGttOrder(modifyingGtt.trigger_id, payload)

      if (response.status === 'success') {
        // SUDARSHAN v0.25.0: what the GTT now does ("GTT modified: <trigger id>" before); in
        // Analyze mode one toast with the sandbox's own for the same change.
        const said = gttChangedToast({ trigger_id: modifyingGtt.trigger_id, ...payload }, sandbox)
        if (said.id) showToast.success(said.text, 'orders', { id: said.id })
        else showToast.success(said.text, 'orders')
        setModifyOpen(false)
        setTimeout(() => fetchGtts(true), 800)
      } else {
        // SUDARSHAN v0.25.0: Upstox's refusal without its error code, as the cancel shows it.
        showToast.error(withoutCode(response.message) || 'Failed to modify GTT', 'orders')
      }
    } catch (e) {
      const axiosError = e as { response?: { data?: { message?: string } } }
      showToast.error(
        withoutCode(axiosError.response?.data?.message) || 'Failed to modify GTT',
        'orders'
      )
    } finally {
      setIsSavingModify(false)
    }
  }

  const exportToCSV = () => {
    if (gtts.length === 0) {
      showToast.error('No data to export', 'system')
      return
    }
    try {
      const headers = [
        'Trigger ID',
        'Type',
        'Symbol',
        'Exchange',
        'Trigger Prices',
        'Last Price',
        'Legs',
        'Status',
        'Created',
        'Expires',
      ]
      const rows = gtts.map((g) => [
        sanitizeCSV(g.trigger_id),
        sanitizeCSV(g.trigger_type),
        sanitizeCSV(g.symbol),
        sanitizeCSV(g.exchange),
        sanitizeCSV(g.trigger_prices.join(' / ')),
        sanitizeCSV(g.last_price),
        sanitizeCSV(
          g.legs
            .map((l) => `${l.action} ${l.quantity} @ ${l.price} ${l.pricetype}/${l.product}`)
            .join(' | ')
        ),
        sanitizeCSV(g.status),
        sanitizeCSV(g.created_at ?? ''),
        sanitizeCSV(g.expires_at ?? ''),
      ])
      const csv = [headers, ...rows].map((row) => row.join(',')).join('\n')
      const blob = new Blob([csv], { type: 'text/csv' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      const filename = `gtt_orderbook_${new Date().toISOString().split('T')[0]}.csv`
      a.download = filename
      a.click()
      URL.revokeObjectURL(url)
      showToast.success(`Downloaded ${filename}`, 'clipboard')
    } catch {
      showToast.error('Failed to export CSV', 'system')
    }
  }

  const isCancellable = (status: string) => {
    const s = (status || '').toLowerCase()
    return s === 'active' || s === 'disabled'
  }

  // SUDARSHAN B1: the modify dialog takes no tap for half a second after it opens (M6.9).
  const modifyGuard = useOpenGuard(modifyOpen)

  return (
    <div className="flex flex-col">
      {/* Action row */}
<<<<<<< ours
      {!cards && (
        <div className="flex items-center justify-end gap-2 flex-wrap">
          <Button
            variant="outline"
            size="sm"
            onClick={() => fetchGtts(true)}
            disabled={isRefreshing}
          >
            <RefreshCw className={cn('h-4 w-4 mr-2', isRefreshing && 'animate-spin')} />
            Refresh
          </Button>
          <Button variant="outline" size="sm" onClick={exportToCSV} disabled={gtts.length === 0}>
            <Download className="h-4 w-4 mr-2" />
            Export
          </Button>
        </div>
      )}
||||||| base
      <div className="flex items-center justify-end gap-2 flex-wrap">
        <Button variant="outline" size="sm" onClick={() => fetchGtts(true)} disabled={isRefreshing}>
          <RefreshCw className={cn('h-4 w-4 mr-2', isRefreshing && 'animate-spin')} />
          Refresh
        </Button>
        <Button variant="outline" size="sm" onClick={exportToCSV} disabled={gtts.length === 0}>
          <Download className="h-4 w-4 mr-2" />
          Export
        </Button>
      </div>
=======
      <div className="flex flex-wrap items-center gap-2 px-2 py-1">
        <Button
          variant="secondary"
          size="xs"
          className={TOOL_TOUCH}
          onClick={() => fetchGtts(true)}
          disabled={isRefreshing}
        >
          <ChromeIcon
            id="refresh"
            className={cn(isRefreshing && 'animate-spin motion-reduce:animate-none')}
          />
          Refresh
        </Button>
        <Button
          variant="secondary"
          size="xs"
          className={TOOL_TOUCH}
          onClick={exportToCSV}
          disabled={gtts.length === 0}
        >
          <ChromeIcon id="download" />
          Export
        </Button>
      </div>
>>>>>>> theirs

<<<<<<< ours
      {/* SUDARSHAN B1: on a phone the GTT cards stand in for the table, and the card around
          it draws no box (`contents`), so they sit on the page as every phone book's do. */}
      <Card className={cn(cards && 'contents')}>
        <CardContent className={cn('p-0', cards && 'contents')}>
          {cards ? (
            <Suspense fallback={null}>
              <GttCards
                gtts={gtts}
                loading={isLoading}
                refreshing={isRefreshing}
                error={error}
                onRefresh={fetchGtts}
                onModify={openModify}
                onCancel={handleCancel}
                modifyOpen={modifyOpen}
                onModifyOpenChange={setModifyOpen}
              />
            </Suspense>
          ) : isLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin" />
            </div>
          ) : error && gtts.length === 0 ? (
            <div className="text-center py-12 text-muted-foreground">{error}</div>
          ) : gtts.length === 0 ? (
            <div className="text-center py-12 text-muted-foreground">No GTT orders</div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[120px]">Trigger ID</TableHead>
                    <TableHead className="w-[80px]">Type</TableHead>
                    <TableHead className="w-[130px]">Symbol</TableHead>
                    <TableHead className="w-[80px]">Exchange</TableHead>
                    <TableHead className="w-[140px] text-right">Trigger Prices</TableHead>
                    <TableHead className="w-[100px] text-right">Last Price</TableHead>
                    <TableHead>Legs</TableHead>
                    <TableHead className="w-[100px]">Status</TableHead>
                    <TableHead className="w-[120px]">Created</TableHead>
                    <TableHead className="w-[120px]">Expires</TableHead>
                    <TableHead className="w-[70px]">Modify</TableHead>
                    <TableHead className="w-[70px]">Cancel</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {gtts.map((g) => {
                    const statusClass =
                      gttStatusColor[(g.status || '').toLowerCase()] || GTT_STATUS_OTHER
                    return (
                      <TableRow key={g.trigger_id}>
                        <TableCell className="font-mono text-xs">{g.trigger_id}</TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {g.trigger_type === 'two-leg' ? 'OCO' : 'Single'}
                          </Badge>
                        </TableCell>
                        <TableCell className="font-medium">{g.symbol}</TableCell>
                        <TableCell>
                          <Badge variant="outline">{g.exchange}</Badge>
                        </TableCell>
                        <TableCell className="text-right font-mono">
                          {formatPrices(g.trigger_prices, formatCurrency)}
                        </TableCell>
                        <TableCell className="text-right font-mono">
                          {formatCurrency(g.last_price)}
                        </TableCell>
                        <TableCell className="text-sm">
                          <div className="flex flex-col gap-1">
                            {g.legs.map((leg, i) => (
                              <div
                                key={`${g.trigger_id}-leg-${i}`}
                                className="flex items-center gap-2"
                              >
                                <Badge
                                  className={cn(
                                    'h-5 px-1.5 text-[10px]',
                                    SIDE_BADGE[leg.action.toUpperCase()] ?? SIDE_BADGE.SELL
                                  )}
                                >
                                  {leg.action.toUpperCase()}
                                </Badge>
                                <span className="font-mono">
                                  {leg.quantity} @ {formatCurrency(leg.price)}
                                </span>
                                <span className="text-xs text-muted-foreground">
                                  {leg.pricetype} · {leg.product}
                                </span>
                                {leg.triggered_order_id && (
                                  <span className="font-mono text-xs text-muted-foreground">
                                    order {leg.triggered_order_id}
                                  </span>
                                )}
                              </div>
                            ))}
||||||| base
      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin" />
            </div>
          ) : error && gtts.length === 0 ? (
            <div className="text-center py-12 text-muted-foreground">{error}</div>
          ) : gtts.length === 0 ? (
            <div className="text-center py-12 text-muted-foreground">No GTT orders</div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[120px]">Trigger ID</TableHead>
                    <TableHead className="w-[80px]">Type</TableHead>
                    <TableHead className="w-[130px]">Symbol</TableHead>
                    <TableHead className="w-[80px]">Exchange</TableHead>
                    <TableHead className="w-[140px] text-right">Trigger Prices</TableHead>
                    <TableHead className="w-[100px] text-right">Last Price</TableHead>
                    <TableHead>Legs</TableHead>
                    <TableHead className="w-[100px]">Status</TableHead>
                    <TableHead className="w-[120px]">Created</TableHead>
                    <TableHead className="w-[120px]">Expires</TableHead>
                    <TableHead className="w-[70px]">Modify</TableHead>
                    <TableHead className="w-[70px]">Cancel</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {gtts.map((g) => {
                    const statusClass =
                      gttStatusColor[(g.status || '').toLowerCase()] || 'bg-slate-500'
                    return (
                      <TableRow key={g.trigger_id}>
                        <TableCell className="font-mono text-xs">{g.trigger_id}</TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {g.trigger_type === 'two-leg' ? 'OCO' : 'Single'}
                          </Badge>
                        </TableCell>
                        <TableCell className="font-medium">{g.symbol}</TableCell>
                        <TableCell>
                          <Badge variant="outline">{g.exchange}</Badge>
                        </TableCell>
                        <TableCell className="text-right font-mono">
                          {formatPrices(g.trigger_prices, formatCurrency)}
                        </TableCell>
                        <TableCell className="text-right font-mono">
                          {formatCurrency(g.last_price)}
                        </TableCell>
                        <TableCell className="text-sm">
                          <div className="flex flex-col gap-1">
                            {g.legs.map((leg, i) => (
                              <div
                                key={`${g.trigger_id}-leg-${i}`}
                                className="flex items-center gap-2"
                              >
                                <Badge
                                  variant={
                                    leg.action.toUpperCase() === 'BUY' ? 'default' : 'destructive'
                                  }
                                  className={cn(
                                    'h-5 px-1.5 text-[10px]',
                                    leg.action.toUpperCase() === 'BUY' && 'bg-green-500'
                                  )}
                                >
                                  {leg.action.toUpperCase()}
                                </Badge>
                                <span className="font-mono">
                                  {leg.quantity} @ {formatCurrency(leg.price)}
                                </span>
                                <span className="text-xs text-muted-foreground">
                                  {leg.pricetype} · {leg.product}
                                </span>
                                {leg.triggered_order_id && (
                                  <span className="font-mono text-xs text-muted-foreground">
                                    order {leg.triggered_order_id}
                                  </span>
                                )}
                              </div>
                            ))}
=======
      {isLoading ? (
        <div className="flex items-center justify-center py-8">
          <Spinner size={24} className="text-text-3" />
        </div>
      ) : error && gtts.length === 0 ? (
        <div className="px-6 py-8 text-center">
          <p className="mx-auto max-w-[440px] text-sm font-medium text-foreground">{error}</p>
        </div>
      ) : gtts.length === 0 ? (
        // Outside the table, which is wider than a phone and scrolls sideways:
        // a line centred across its twelve columns would sit off screen.
        <div className="px-6 py-8 text-center">
          <p className="text-sm font-medium text-foreground">No GTT orders</p>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className={TABLE}>
            <thead>
              <tr>
                <th scope="col" className={TH}>
                  Trigger ID
                </th>
                <th scope="col" className={TH}>
                  Type
                </th>
                <th scope="col" className={TH}>
                  Symbol
                </th>
                <th scope="col" className={TH}>
                  Exchange
                </th>
                <th scope="col" className={TH_NUM}>
                  Trigger Prices
                </th>
                <th scope="col" className={TH_NUM}>
                  Last Price
                </th>
                <th scope="col" className={TH}>
                  Legs
                </th>
                <th scope="col" className={TH}>
                  Status
                </th>
                <th scope="col" className={TH}>
                  Created
                </th>
                <th scope="col" className={TH}>
                  Expires
                </th>
                <th scope="col" className={TH}>
                  Modify
                </th>
                <th scope="col" className={TH}>
                  Cancel
                </th>
              </tr>
            </thead>
            <tbody>
              {gtts.map((g) => {
                const statusVariant =
                  GTT_STATUS_VARIANT[(g.status || '').toLowerCase()] ?? 'status-unknown'
                return (
                  <tr
                    key={g.trigger_id}
                    className="group transition-colors duration-120 ease-out hover:bg-raised motion-reduce:transition-none"
                  >
                    <td className={cn(GTD, 'font-mono text-text-2')}>{g.trigger_id}</td>
                    <td className={GTD}>
                      <Badge variant="secondary">
                        {g.trigger_type === 'two-leg' ? 'OCO' : 'Single'}
                      </Badge>
                    </td>
                    <td className={cn(GTD, 'font-mono font-medium text-foreground')}>{g.symbol}</td>
                    <td className={GTD}>
                      <Badge variant="secondary" className="font-mono">
                        {g.exchange}
                      </Badge>
                    </td>
                    <td className={cn(GTD, 'text-right font-mono tabular-nums whitespace-normal')}>
                      {formatPrices(g.trigger_prices, formatCurrency)}
                    </td>
                    <td className={cn(GTD, 'text-right font-mono tabular-nums')}>
                      {formatCurrency(g.last_price)}
                    </td>
                    <td className={GTD}>
                      <div className="flex flex-col gap-1.5">
                        {g.legs.map((leg, i) => (
                          <div key={`${g.trigger_id}-leg-${i}`} className="flex flex-col">
                            <div className="flex items-center gap-2">
                              <SideTag action={leg.action.toUpperCase()} />
                              <span className="font-mono">
                                {leg.quantity} @ {formatCurrency(leg.price)}
                              </span>
                            </div>
                            <span className="text-xs text-text-3">
                              {leg.pricetype} · {leg.product}
                            </span>
                            {leg.triggered_order_id && (
                              <span className="font-mono text-xs text-text-3">
                                order {leg.triggered_order_id}
                              </span>
                            )}
>>>>>>> theirs
                          </div>
<<<<<<< ours
                        </TableCell>
                        <TableCell>
                          <Badge className={cn('capitalize', statusClass)}>
                            {g.status}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {formatDateTime(g.created_at)}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {formatDateTime(g.expires_at)}
                        </TableCell>
                        <TableCell>
                          {isCancellable(g.status) && (
||||||| base
                        </TableCell>
                        <TableCell>
                          <Badge className={cn('capitalize text-white', statusClass)}>
                            {g.status}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {formatDateTime(g.created_at)}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {formatDateTime(g.expires_at)}
                        </TableCell>
                        <TableCell>
                          {isCancellable(g.status) && (
=======
                        ))}
                      </div>
                    </td>
                    <td className={GTD}>
                      <Badge variant={statusVariant} className="capitalize">
                        {g.status}
                      </Badge>
                    </td>
                    <td className={cn(GTD, 'font-mono text-text-2 whitespace-normal')}>
                      {formatDateTime(g.created_at)}
                    </td>
                    <td className={cn(GTD, 'font-mono text-text-2 whitespace-normal')}>
                      {formatDateTime(g.expires_at)}
                    </td>
                    <td className={GTD}>
                      {isCancellable(g.status) && (
                        <Button
                          variant="ghost"
                          size="icon-xs"
                          className={ICON_TOUCH}
                          onClick={() => openModify(g)}
                          aria-label={`Modify GTT ${g.trigger_id}`}
                        >
                          <Pencil />
                        </Button>
                      )}
                    </td>
                    <td className={GTD}>
                      {isCancellable(g.status) && (
                        <AlertDialog>
                          <AlertDialogTrigger asChild>
>>>>>>> theirs
                            <Button
                              variant="ghost"
<<<<<<< ours
                              size="icon"
                              className="h-8 w-8 text-[color:var(--brand)] hover:text-[color:var(--brand-hover)]"
                              onClick={() => openModify(g)}
                              aria-label={`Modify GTT ${g.trigger_id}`}
||||||| base
                              size="icon"
                              className="h-8 w-8 text-blue-500 hover:text-blue-600"
                              onClick={() => openModify(g)}
                              aria-label={`Modify GTT ${g.trigger_id}`}
=======
                              size="icon-xs"
                              className={cn(
                                'text-loss hover:bg-loss-soft/56 hover:text-loss active:bg-loss-soft active:text-loss',
                                ICON_TOUCH
                              )}
                              disabled={cancellingId === g.trigger_id}
                              aria-label={`Cancel GTT ${g.trigger_id}`}
>>>>>>> theirs
                            >
                              {cancellingId === g.trigger_id ? (
                                <Spinner />
                              ) : (
                                <ChromeIcon id="close" />
                              )}
                            </Button>
                          </AlertDialogTrigger>
                          <AlertDialogContent>
                            <AlertDialogHeader>
                              <AlertDialogTitle>Cancel GTT?</AlertDialogTitle>
                              <AlertDialogDescription>
                                GTT{' '}
                                <span className="font-mono text-foreground">{g.trigger_id}</span> on{' '}
                                <span className="font-mono font-medium text-foreground">
                                  {g.symbol}
                                </span>{' '}
                                will be removed. This cannot be undone.
                              </AlertDialogDescription>
                            </AlertDialogHeader>
                            <AlertDialogFooter>
                              <AlertDialogCancel>Keep</AlertDialogCancel>
                              <AlertDialogAction
                                className={buttonVariants({ variant: 'destructive' })}
                                onClick={() => handleCancel(g.trigger_id)}
                              >
                                Cancel GTT
                              </AlertDialogAction>
                            </AlertDialogFooter>
                          </AlertDialogContent>
                        </AlertDialog>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Modify GTT Dialog */}
      <Dialog open={modifyOpen} onOpenChange={setModifyOpen}>
        <DialogContent
          {...modifyGuard.handlers}
          data-settling={modifyGuard.settling || undefined}
          className="sm:max-w-[600px]"
        >
          <DialogHeader>
            <DialogTitle className="flex items-center gap-3">
              <span>Modify GTT</span>
              {modifyingGtt && (
                <Badge variant="secondary">
                  {modifyingGtt.trigger_type === 'two-leg' ? 'OCO' : 'Single'}
                </Badge>
              )}
            </DialogTitle>
            <DialogDescription className="sr-only">Modify GTT trigger details</DialogDescription>
          </DialogHeader>

          {modifyingGtt && (
            <>
<<<<<<< ours
              {/* Symbol + trigger ID */}
              {/* SUDARSHAN B1: long names wrap, so at 360px the dialog keeps Save in view. */}
              <div className="rounded-lg border p-4 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-lg font-semibold break-all">{modifyingGtt.symbol}</div>
                  <div className="text-sm text-muted-foreground">{modifyingGtt.exchange}</div>
||||||| base
              {/* Symbol + trigger ID */}
              <div className="rounded-lg border p-4 flex items-center justify-between">
                <div>
                  <div className="text-lg font-semibold">{modifyingGtt.symbol}</div>
                  <div className="text-sm text-muted-foreground">{modifyingGtt.exchange}</div>
=======
              {/* Symbol + trigger ID, in the first of two bordered panels: the
                  instrument, then the order the trigger places. */}
              <div className="flex items-start justify-between gap-4 rounded-lg border border-line p-4">
                <div>
                  <div className="font-mono text-base font-medium">{modifyingGtt.symbol}</div>
                  <div className="font-mono text-sm text-text-2">{modifyingGtt.exchange}</div>
>>>>>>> theirs
                </div>
<<<<<<< ours
                <div className="min-w-0 text-right">
                  <div className="text-xs text-muted-foreground">Trigger ID</div>
                  <div className="font-mono text-sm break-all">{modifyingGtt.trigger_id}</div>
||||||| base
                <div className="text-right">
                  <div className="text-xs text-muted-foreground">Trigger ID</div>
                  <div className="font-mono text-sm">{modifyingGtt.trigger_id}</div>
=======
                <div className="text-right">
                  <div className="text-xs text-text-3">Trigger ID</div>
                  <div className="font-mono text-sm">{modifyingGtt.trigger_id}</div>
>>>>>>> theirs
                </div>
              </div>

              {/* Flat order params */}
              {modifyForm && (
                <div className="space-y-3 rounded-lg border border-line p-4">
                  <div className="flex items-center gap-2">
<<<<<<< ours
                    <Badge
                      variant={modifyForm.action === 'BUY' ? 'default' : 'destructive'}
                      className={SIDE_BADGE[modifyForm.action] ?? ''}
                    >
                      {modifyForm.action}
                    </Badge>
                    <span className="text-sm text-muted-foreground">
||||||| base
                    <Badge
                      variant={modifyForm.action === 'BUY' ? 'default' : 'destructive'}
                      className={modifyForm.action === 'BUY' ? 'bg-green-500' : ''}
                    >
                      {modifyForm.action}
                    </Badge>
                    <span className="text-sm text-muted-foreground">
=======
                    <SideTag action={modifyForm.action} />
                    <span className="font-mono text-sm text-text-2">
>>>>>>> theirs
                      {modifyForm.pricetype} · {modifyForm.product}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="grid gap-1.5">
                      <Label htmlFor={`${fieldId}-qty`} className={FIELD_LABEL}>
                        Quantity
                      </Label>
                      <Input
                        id={`${fieldId}-qty`}
                        type="number"
                        step="1"
                        className={FIELD_INPUT}
                        value={modifyForm.quantity}
                        onChange={(e) =>
                          setModifyForm({
                            ...modifyForm,
                            quantity: parseInt(e.target.value, 10) || 0,
                          })
                        }
                      />
                    </div>
                  </div>

                  {modifyForm.trigger_type === 'SINGLE' ? (
                    <div className="grid grid-cols-2 gap-3">
                      <div className="grid gap-1.5">
                        <Label htmlFor={`${fieldId}-trigger`} className={FIELD_LABEL}>
                          Trigger Price
                        </Label>
                        <Input
                          id={`${fieldId}-trigger`}
                          type="number"
                          step="0.05"
                          className={FIELD_INPUT}
                          value={modifyForm.triggerprice_sl}
                          onChange={(e) =>
                            setModifyForm({
                              ...modifyForm,
                              triggerprice_sl: parseFloat(e.target.value) || 0,
                            })
                          }
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor={`${fieldId}-limit`} className={FIELD_LABEL}>
                          Limit Price
                        </Label>
                        <Input
                          id={`${fieldId}-limit`}
                          type="number"
                          step="0.05"
                          className={FIELD_INPUT}
                          value={modifyForm.price}
                          onChange={(e) =>
                            setModifyForm({
                              ...modifyForm,
                              price: parseFloat(e.target.value) || 0,
                            })
                          }
                        />
                      </div>
                    </div>
                  ) : (
                    <div className="grid grid-cols-2 gap-3">
                      <div className="grid gap-1.5">
                        <Label htmlFor={`${fieldId}-sl-trigger`} className={FIELD_LABEL}>
                          Stoploss Trigger
                        </Label>
                        <Input
                          id={`${fieldId}-sl-trigger`}
                          type="number"
                          step="0.05"
                          className={FIELD_INPUT}
                          value={modifyForm.triggerprice_sl}
                          onChange={(e) =>
                            setModifyForm({
                              ...modifyForm,
                              triggerprice_sl: parseFloat(e.target.value) || 0,
                            })
                          }
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor={`${fieldId}-sl-limit`} className={FIELD_LABEL}>
                          Stoploss Limit
                        </Label>
                        <Input
                          id={`${fieldId}-sl-limit`}
                          type="number"
                          step="0.05"
                          className={FIELD_INPUT}
                          value={modifyForm.stoploss}
                          onChange={(e) =>
                            setModifyForm({
                              ...modifyForm,
                              stoploss: parseFloat(e.target.value) || 0,
                            })
                          }
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor={`${fieldId}-tg-trigger`} className={FIELD_LABEL}>
                          Target Trigger
                        </Label>
                        <Input
                          id={`${fieldId}-tg-trigger`}
                          type="number"
                          step="0.05"
                          className={FIELD_INPUT}
                          value={modifyForm.triggerprice_tg}
                          onChange={(e) =>
                            setModifyForm({
                              ...modifyForm,
                              triggerprice_tg: parseFloat(e.target.value) || 0,
                            })
                          }
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor={`${fieldId}-tg-limit`} className={FIELD_LABEL}>
                          Target Limit
                        </Label>
                        <Input
                          id={`${fieldId}-tg-limit`}
                          type="number"
                          step="0.05"
                          className={FIELD_INPUT}
                          value={modifyForm.target}
                          onChange={(e) =>
                            setModifyForm({
                              ...modifyForm,
                              target: parseFloat(e.target.value) || 0,
                            })
                          }
                        />
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          <DialogFooter className="pt-1">
            <Button
              variant="outline"
              onClick={() => setModifyOpen(false)}
              disabled={isSavingModify}
            >
              Cancel
            </Button>
            <Button onClick={saveModify} disabled={isSavingModify}>
              {isSavingModify && <Spinner />}
              Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
