import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Info } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import {
  type AlertKind,
  type GroupAnswer,
  type GroupDelivery,
  type GroupDraft,
  type GroupRow,
  type MarketAlertsState,
  marketAlertsApi,
  problemOf,
} from '@/api/marketAlerts'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { ACTION, OUTLINED } from '@/sudarshan/books/cards/parts'
import { formatNumber } from '@/sudarshan/dashboard/format'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { NO_ANSWER_SAVE } from './AlertForm'
import { NO_ANSWER_HOLD_MS } from './actions'
import { BOX, Choices, Field, FieldError } from './fields'
import {
  endWords,
  type Form,
  formProblem,
  hasCandle,
  initialForm,
  istToday,
  KINDS,
  kindDefaults,
  onceADay,
  paramsOf,
  shownFields,
  withOwn,
} from './form'
import { type FormParts, HowOften, KindSection } from './KindSection'
import { BusyIcon, HELD } from './lines'
import { dropGroup, putGroup, STATE_KEY } from './stateCache'
import { WAY_DEFAULTS } from './volume'

/**
 * The form for an alert over a list or a section (M8.14), in a sheet: "Every symbol of Swing
 * (24)". A price level is per symbol, so it offers what holds each symbol to its own day: a % move,
 * a break of the day's or the previous day's high or low, a VWAP cross, a volume spike and an open
 * interest change; and, for the options of a list, their IV or delta against one level; with the
 * same fields one symbol's form has (KindSection.tsx). Which rows have no such figure (an index's
 * volume, a share's open interest, a future's delta) is the service's to say, after Save, in its
 * words. IV waits for its unit, as on one symbol's form. Delivery on Telegram is one of two: the first alert at once and those that follow
 * within 5 minutes as one message (the default), or each alert at once. The name and the count in
 * the heading come from whoever opened the form and are only the heading: after Save the form says
 * what the service answered, as it came (whether it fits, both numbers, what is left out). A
 * refusal (it does not fit, a ranked list, a stale version) is shown in the service's words.
 * Editing a list alert opens on its own settings; its kind stays.
 */
export interface ListTarget {
  ref: string
  name: string
  count: number | null
  /** A screen feeds the list. */
  fed: boolean
}

/** The kinds set on a list (groups.py KINDS), named as one symbol's form names them. */
const ON_A_LIST: readonly AlertKind[] = [
  'move',
  'day_break',
  'vwap',
  'volume',
  'oi',
  'iv',
  'greek',
  'prev_day',
]
const KIND_OPTIONS = ON_A_LIST.map((value) => ({
  value,
  label: KINDS.find((kind) => kind.value === value)?.label ?? value,
}))
const NOT_OPTIONS = 'Only options have IV and delta. The list’s other rows are left out.'
/** Said under an alert on a list whose figure not every row has. */
const LEFT_OUT: Partial<Record<AlertKind, string>> = {
  volume: 'Indices in the list have no traded volume, so they are left out.',
  oi: 'Only futures and options have open interest. The list’s other rows are left out.',
  iv: NOT_OPTIONS,
  greek: NOT_OPTIONS,
}

const DELIVERIES: Array<{ value: GroupDelivery; label: string }> = [
  { value: 'first_then_digest', label: 'Alerts that follow within 5 minutes go as one message' },
  { value: 'each', label: 'Each alert at once' },
]

export const FED_HINT = 'A screen feeds this list. Its own alerts may suit better.'
const KEPT_KIND = 'A list alert keeps its kind. Set another alert to change it.'

/** "Every symbol of Swing (24)". */
export function everySymbol(name: string, count: number | null): string {
  const of = name.trim() || 'this list'
  return `Every symbol of ${of}${count === null ? '' : ` (${formatNumber(count)})`}`
}

function startForm(group: GroupRow | null): Form {
  if (!group) {
    return { ...initialForm(null, null), ...kindDefaults('move'), percent: '2', oiPercent: '10' }
  }
  const stand = { ...group, symbol: '', exchange: 'NSE', tick_size: '', channels: null }
  return initialForm(stand as never, null)
}

export function ListAlertFormSheet({
  target,
  group = null,
  onClose,
}: {
  /** A new list alert over this list. */
  target?: ListTarget
  /** The list alert to edit. */
  group?: GroupRow | null
  onClose: () => void
}) {
  const client = useQueryClient()
  const [form, setForm] = useState(() => startForm(group))
  const [delivery, setDelivery] = useState<GroupDelivery>(group?.delivery ?? 'first_then_digest')
  const [version] = useState(() => group?.version ?? 0)
  const [problem, setProblem] = useState<{ field: string | null; text: string } | null>(null)
  const [saving, setSaving] = useState<'sending' | 'held' | null>(null)
  const [done, setDone] = useState<GroupAnswer | null>(null)
  const once = useRef(false)
  const isOpen = useRef(true)
  const holdTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(() => {
    isOpen.current = true
    return () => {
      isOpen.current = false
      if (holdTimer.current) clearTimeout(holdTimer.current)
    }
  }, [])
  const ids = useId()
  const inputId = (field: string) => `${ids}-input-${field}`

  const change = (next: (now: Form) => Form) => {
    setForm(next)
    setProblem(null)
  }
  const set = (patch: Partial<Form>) => change((now) => ({ ...now, ...patch }))
  // A refusal marks its field where the field is on screen, and shows above Save otherwise.
  const marked = problem?.field && shownFields(form).has(problem.field) ? problem.field : null
  const invalid = (field: string) =>
    marked === field ? { 'aria-invalid': true, 'aria-describedby': `${ids}-${field}` } : {}
  const errorOf = (field: string) =>
    marked === field && problem ? <FieldError id={`${ids}-${field}`} text={problem.text} /> : null
  const parts: FormParts = {
    form,
    set,
    setOwn: (patch) => change((now) => withOwn(now, patch)),
    refuse: (field, text) => setProblem({ field, text }),
    errorOf,
    invalid,
    inputId,
  }
  const pickKind = (kind: AlertKind) => {
    if (kind === form.kind) return
    // a volume alert keeps the way last picked, with that way's own frequency
    set({ ...kindDefaults(kind), ...(kind === 'volume' ? WAY_DEFAULTS[form.volWay] : {}) })
  }
  // IV needs the unit Upstox sends it in, set on the server: until then the service refuses it.
  const iv = client.getQueryData<MarketAlertsState>(STATE_KEY)?.iv
  const kindOff = (kind: AlertKind) => {
    if (group && kind !== group.kind) return KEPT_KIND
    return kind === 'iv' && iv && !iv.ready ? iv.reason : undefined
  }
  const named = group ? group.name : (target?.name ?? '')
  const heading = group
    ? everySymbol(named, group.members)
    : everySymbol(named, target?.count ?? null)

  const draft = (): GroupDraft => {
    const out: GroupDraft = {
      name: named,
      kind: form.kind,
      params: paramsOf(form),
      frequency: form.frequency,
      cooldown_s: form.cooldown,
      note: form.note.trim(),
      delivery,
      digest_min: group?.digest_min ?? 5,
    }
    if (!group && target) out.ref = target.ref
    if (hasCandle(form)) out.candle = onceADay(form) ? 'day' : form.candle
    if (form.ends === 'date') out.ends = form.endDate
    if (form.ends === 'none') out.ends = null
    return out
  }

  const save = async () => {
    if (once.current) return
    const typed = formProblem(form)
    if (typed) {
      setProblem(typed)
      return
    }
    once.current = true
    setSaving('sending')
    setProblem(null)
    try {
      const answer = group
        ? await marketAlertsApi.changeGroup(group.id, {
            version,
            action: 'edit',
            group: draft(),
          })
        : await marketAlertsApi.createGroup(draft())
      client.setQueryData<MarketAlertsState>(STATE_KEY, (held) =>
        held ? putGroup(held, answer.group) : held
      )
      // The member alerts are not in the answer: read them.
      void client.invalidateQueries({ queryKey: STATE_KEY })
      if (isOpen.current) {
        setDone(answer)
        setSaving(null)
      }
    } catch (error) {
      const found = problemOf(error)
      if (found.code === 'unanswered') {
        if (isOpen.current) {
          setSaving('held')
          setProblem({ field: null, text: NO_ANSWER_SAVE })
        }
        holdTimer.current = setTimeout(() => {
          holdTimer.current = null
          once.current = false
          if (isOpen.current) setSaving(null)
        }, NO_ANSWER_HOLD_MS)
        void client.invalidateQueries({ queryKey: STATE_KEY })
        return
      }
      once.current = false
      if (isOpen.current) setSaving(null)
      if (found.code === 'gone' && group) {
        client.setQueryData<MarketAlertsState>(STATE_KEY, (held) =>
          held ? dropGroup(held, group.id) : held
        )
      }
      if (found.code === 'conflict' || found.code === 'refused' || found.code === 'limit') {
        void client.invalidateQueries({ queryKey: STATE_KEY })
      }
      if (isOpen.current) setProblem({ field: found.field, text: found.message })
    }
  }

  const general = problem && !marked ? problem.text : null

  return (
    <BottomSheet
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={group ? 'Edit list alert' : 'Alert on a list'}
      description={heading}
    >
      {done ? (
        <Saved answer={done} edited={group !== null} onClose={onClose} />
      ) : (
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            void save()
          }}
          className="@container flex flex-col gap-4"
        >
          {target?.fed && (
            <p className="flex items-start gap-1.5 text-sm font-medium text-[color:var(--info)]">
              <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              {FED_HINT}
            </p>
          )}

          <Choices
            legend="Alert when"
            value={form.kind}
            options={KIND_OPTIONS.map((kind) => ({ ...kind, off: kindOff(kind.value) }))}
            onPick={pickKind}
            error={errorOf('kind')}
            oneRow
          />
          <KindSection {...parts} />
          {LEFT_OUT[form.kind] && (
            <p className="flex items-start gap-1.5 text-xs font-medium text-muted-foreground">
              <Info aria-hidden="true" className="mt-px size-3.5 shrink-0" />
              {LEFT_OUT[form.kind]}
            </p>
          )}
          <HowOften {...parts} />

          <Choices
            legend="Ends"
            value={form.ends}
            options={[
              group
                ? { value: 'keep' as const, label: 'As now' }
                : { value: 'default' as const, label: 'At expiry or in 60 days' },
              { value: 'date' as const, label: 'On a date' },
              { value: 'none' as const, label: 'No end' },
            ]}
            onPick={(ends) => set({ ends })}
            error={form.ends === 'date' ? null : errorOf('ends')}
          />
          {group && form.ends === 'keep' && (
            <p className="-mt-2 text-sm font-medium text-[color:var(--text-secondary)]">
              {endWords(group.ends_at)}
            </p>
          )}
          {form.ends === 'date' && (
            <Field id={inputId('ends')} label="Works through" after={errorOf('ends')}>
              <Input
                id={inputId('ends')}
                type="date"
                min={istToday()}
                value={form.endDate}
                onChange={(event) => set({ endDate: event.target.value })}
                className={BOX}
                {...invalid('ends')}
              />
            </Field>
          )}

          <Choices
            legend="Telegram"
            value={delivery}
            options={DELIVERIES}
            onPick={(next) => {
              setDelivery(next)
              setProblem(null)
            }}
          />

          <Field id={inputId('note')} label="Note (optional)" after={errorOf('note')}>
            <Input
              id={inputId('note')}
              maxLength={120}
              value={form.note}
              onChange={(event) => set({ note: event.target.value })}
              className={BOX}
              {...invalid('note')}
            />
          </Field>

          {general && (
            <p
              role="alert"
              className="flex items-start gap-1.5 rounded-[0.625rem] bg-[color:var(--down-tint)] px-3 py-2 text-sm font-semibold text-[color:var(--down)]"
            >
              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              {general}
            </p>
          )}

          <div className="grid grid-cols-2 gap-2">
            <button type="button" onClick={onClose} className={OUTLINED}>
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving !== null}
              className={cn(ACTION, 'bg-primary text-primary-foreground hover:bg-primary/90', HELD)}
            >
              {saving === 'sending' && <BusyIcon />}
              {saving === 'sending' ? 'Saving' : 'Save'}
            </button>
          </div>
        </form>
      )}
    </BottomSheet>
  )
}

/** What the service answered to a make or an edit, as it came: whether it fits, what is left out. */
function Saved({
  answer,
  edited,
  onClose,
}: {
  answer: GroupAnswer
  edited: boolean
  onClose: () => void
}) {
  const { group, fit } = answer
  const lines = [fit, group.status_reason, ...group.left_out].filter(Boolean)
  return (
    <div className="flex flex-col gap-3" data-saved>
      <p className="text-base font-bold">{edited ? 'List alert saved' : 'List alert set'}</p>
      {lines.map((line) => (
        <p key={line} className="text-sm font-medium text-[color:var(--text-secondary)]">
          {line}
        </p>
      ))}
      <button
        type="button"
        onClick={onClose}
        className={cn(ACTION, 'bg-primary text-primary-foreground hover:bg-primary/90')}
      >
        Done
      </button>
    </div>
  )
}
