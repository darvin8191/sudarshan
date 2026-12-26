import { useQuery, useQueryClient } from '@tanstack/react-query'
import { FileUp, LoaderCircle, TriangleAlert } from 'lucide-react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { ACTION, CARD, OUTLINED } from '@/sudarshan/books/cards/parts'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { toast } from '@/utils/toast'
import { problemOf, screenerApi } from './api'
import { PRESETS_KEY, UNIVERSES_KEY } from './keys'
import type { GivenList, ListCheck } from './types'

/** The most the server takes of a list's file (listfile.py MAX_BYTES). */
export const MOST_BYTES = 200 * 1024
const TOO_BIG =
  "This file is larger than 200 KB, so it is not one of these lists. Download the list again from the index's page."
const NOT_SURE = 'Not confirmed. Close this and open it again to see whether the list was kept.'
/** What a phone may call a CSV file: with only one of them named, Android greys the file out. */
const PICK_TYPES = '.csv,text/csv,text/comma-separated-values,application/vnd.ms-excel,text/plain'
/** The oldest day a list may be of (list_ops.py OLDEST). */
const OLDEST = '2020-01-01'

/** The day (YYYY-MM-DD, in India) a file was saved on the phone, or `today` when that says nothing:
 * a phone that gives no time, or one in the future. */
export function savedOn(lastModified: number, today: string): string {
  if (!(lastModified > 0)) return today
  const day = new Date(lastModified + 5.5 * 3_600_000).toISOString().slice(0, 10)
  return day >= OLDEST && day <= today ? day : today
}

const NONE: GivenList[] = []

/** NIFTY 100, 200 and 500 as the screener holds them, given or not; read only while `shown`. */
function useGivenLists(shown = true): GivenList[] {
  const query = useQuery({
    queryKey: UNIVERSES_KEY,
    queryFn: screenerApi.universes,
    enabled: shown,
    staleTime: 5 * 60_000,
    retry: false,
  })
  return query.data?.given ?? NONE
}

function Line({ list }: { list: GivenList }) {
  return (
    <span
      className={cn(
        'flex items-start gap-1.5 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]',
        list.old && 'font-semibold text-[color:var(--warning-text)]'
      )}
    >
      {list.old && <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />}
      {list.line}
    </span>
  )
}

/** The Library's last card: which of the three lists are here, and the way to give one. */
export function NiftyListsCard({ onOpen }: { onOpen: () => void }) {
  const lists = useGivenLists()
  if (!lists.length) return null
  return (
    <section data-nifty-lists="true" className={cn(CARD, 'gap-2.5 py-3.5 active:bg-card')}>
      <h2 className="text-base font-bold">NIFTY lists</h2>
      <p className="text-[0.875rem] font-medium text-[color:var(--text-secondary)]">
        A screen or a watchlist on these looks at the list you give.
      </p>
      <dl className="flex flex-col gap-1.5">
        {lists.map((list) => (
          <div key={list.id} className="flex flex-col">
            <dt className="text-sm font-semibold">{list.name}</dt>
            <dd>
              <Line list={list} />
            </dd>
          </div>
        ))}
      </dl>
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={onOpen}
        className={cn(OUTLINED, 'self-start')}
      >
        <FileUp aria-hidden="true" className="size-5" />
        Give a list
      </button>
    </section>
  )
}

type Step =
  | { kind: 'pick'; problem: string | null }
  | { kind: 'reading'; name: string }
  | { kind: 'found'; found: ListCheck }

const PICK: Step = { kind: 'pick', problem: null }

function Problem({ children, older }: { children: ReactNode; older?: boolean }) {
  return (
    <p
      role="alert"
      data-older={older || undefined}
      className="flex items-start gap-1.5 text-sm font-semibold [overflow-wrap:anywhere]"
    >
      <TriangleAlert
        aria-hidden="true"
        className="mt-0.5 size-4 shrink-0 text-[color:var(--warning-text)]"
      />
      {children}
    </p>
  )
}

/**
 * A NIFTY list from the owner's own file (M9.2 D4), in two steps: the server reads the file and says
 * what it found, what it did not and what a screen on it costs; then he agrees and it is kept with its
 * day. SUDARSHAN downloads none of these lists itself.
 */
export function NiftyListsSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const client = useQueryClient()
  const lists = useGivenLists(open)
  const [step, setStep] = useState<Step>(PICK)
  const input = useRef<HTMLInputElement>(null)
  const wanted = useRef<GivenList | null>(null)
  // The answer for an older file, or for a sheet closed meanwhile, changes nothing.
  const asked = useRef(0)
  const day = useRef('')
  useEffect(() => {
    if (open) return
    asked.current += 1
    setStep(PICK)
  }, [open])

  const choose = (list: GivenList) => {
    wanted.current = list
    input.current?.click()
  }
  const look = async (file: File | undefined) => {
    const list = wanted.current
    if (!file || !list) return
    const n = ++asked.current
    if (file.size > MOST_BYTES) {
      setStep({ kind: 'pick', problem: TOO_BIG })
      return
    }
    setStep({ kind: 'reading', name: list.name })
    let next: Step
    try {
      const found = await screenerApi.listCheck(list.id, file)
      day.current = savedOn(file.lastModified, found.today)
      next = { kind: 'found', found }
    } catch (error) {
      next = { kind: 'pick', problem: problemOf(error).message }
    }
    if (n === asked.current) setStep(next)
  }
  const kept = (name: string) => {
    void client.invalidateQueries({ queryKey: UNIVERSES_KEY })
    void client.invalidateQueries({ queryKey: PRESETS_KEY })
    toast.success(`The ${name} list is kept. Screens and watchlists can use it now.`)
    onClose()
  }

  return (
    <BottomSheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={step.kind === 'found' ? step.found.name : 'NIFTY lists'}
      hiddenDescription="Give the file of NIFTY 100, 200 or 500."
      step={step.kind}
    >
      <input
        ref={input}
        type="file"
        accept={PICK_TYPES}
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        data-testid="list-file"
        onChange={(event) => {
          void look(event.target.files?.[0])
          event.target.value = '' // the same file chosen again is a choice
        }}
      />
      {step.kind === 'reading' ? (
        <output className="flex min-h-14 items-center gap-2 text-sm font-semibold">
          <LoaderCircle aria-hidden="true" className="size-5 shrink-0 animate-spin" />
          Reading the {step.name} file
        </output>
      ) : step.kind === 'found' ? (
        <Found
          found={step.found}
          day={day.current}
          onKept={() => kept(step.found.name)}
          onBack={() => setStep(PICK)}
        />
      ) : (
        <div className="flex flex-col gap-3">
          {step.problem && <Problem>{step.problem}</Problem>}
          <p className="text-sm font-medium text-[color:var(--text-secondary)]">
            SUDARSHAN downloads none of these. On niftyindices.com open the index, download its
            constituents (a CSV file), then choose that file here.
          </p>
          <ul className="flex flex-col gap-2">
            {lists.map((list) => (
              <li key={list.id} className="flex flex-col gap-1.5 rounded-xl border px-3 py-2.5">
                <span className="text-[0.9375rem] font-bold">{list.name}</span>
                <Line list={list} />
                <button
                  type="button"
                  aria-label={`Choose the file of ${list.name}`}
                  onClick={() => choose(list)}
                  className={cn(OUTLINED, 'self-start')}
                >
                  <FileUp aria-hidden="true" className="size-5" />
                  {list.as_of ? 'Give a newer file' : 'Choose the file'}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </BottomSheet>
  )
}

/** What the server found in the file, before anything is kept. */
function Found({
  found,
  day,
  onKept,
  onBack,
}: {
  found: ListCheck
  day: string
  onKept: () => void
  onBack: () => void
}) {
  const [asOf, setAsOf] = useState(day)
  const [sending, setSending] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  // Days as YYYY-MM-DD: the later one is the larger text.
  const older = found.kept.as_of !== null && asOf !== '' && asOf < found.kept.as_of
  const keep = async () => {
    if (sending) return
    setSending(true)
    setProblem(null)
    try {
      await screenerApi.listKeep({ list: found.list, symbols: found.symbols, as_of: asOf })
      onKept()
    } catch (error) {
      const said = problemOf(error)
      setProblem(said.code === 'unanswered' ? NOT_SURE : said.message)
      setSending(false)
    }
  }
  return (
    <div className="flex flex-col gap-3">
      <ul data-found="true" className="flex flex-col gap-1.5 text-[0.9375rem] font-semibold">
        {found.lines.map((line) => (
          <li key={line} className="[overflow-wrap:anywhere]">
            {line}
          </li>
        ))}
      </ul>
      <ul className="flex flex-col gap-1.5 text-sm font-medium text-[color:var(--text-secondary)]">
        {found.cost.map((line) => (
          <li key={line}>{line}</li>
        ))}
        {found.kept.as_of && <li>It takes the place of the one here: {found.kept.line}</li>}
      </ul>
      <label className="flex flex-col gap-1 text-sm font-semibold">
        Downloaded on
        <input
          type="date"
          value={asOf}
          min={OLDEST}
          max={found.today}
          onChange={(event) => setAsOf(event.target.value)}
          className="h-12 w-full rounded-xl border border-input bg-card px-3 text-base font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
      </label>
      {older && (
        <Problem older>
          This file is older than the list that is here, so shares that joined the index since are
          missing from it. Keep it only if you want the older list.
        </Problem>
      )}
      {problem && <Problem>{problem}</Problem>}
      <button
        type="button"
        disabled={sending || !asOf}
        onClick={() => void keep()}
        className={cn(ACTION, 'bg-primary text-primary-foreground hover:bg-primary/90')}
      >
        {sending && <LoaderCircle aria-hidden="true" className="size-5 animate-spin" />}
        {sending ? 'Keeping it' : older ? 'Keep the older list' : 'Keep this list'}
      </button>
      <button type="button" disabled={sending} onClick={onBack} className={OUTLINED}>
        Choose another file
      </button>
    </div>
  )
}
