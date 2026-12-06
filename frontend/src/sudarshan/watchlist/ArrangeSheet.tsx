import { useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Check, FolderInput, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { WatchlistItem } from '@/api/watchlist'
import { cn } from '@/lib/utils'
import { istDay } from '@/sudarshan/dashboard/live'
import { BottomSheet } from './BottomSheet'
import { DragHandle, LIFTED } from './DragHandle'
import { ListPicker } from './ListPicker'
import { describe } from './rows'
import { ordinal, useDragArrange } from './useDragArrange'
import type { Overlay } from './useOverlay'
import { callOp } from './v2/api'
import {
  arrangeKeys,
  arrangeReq,
  type Draft,
  draftOf,
  dropTarget,
  fitTo,
  inGroup,
  moveRow,
  moveSection,
  placeRow,
  type Slot,
  sameDraft,
  sendRow,
  slotsOf,
  writeThenRead,
} from './v2/arrange'
import { draftFor, dropDraft, keepDraft } from './v2/draftStore'
import type { View } from './v2/types'
import { viewKey } from './v2/useListView'

const ICON_BUTTON =
  'flex size-12 shrink-0 items-center justify-center rounded-xl text-[color:var(--text-secondary)] outline-none hover:bg-accent active:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-35'
const BUTTON =
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] px-5 text-[0.9375rem] font-semibold outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50'
/** Under Save order while the moves are a draft not written yet. */
const UNSAVED = 'The new order is not saved yet.'

/** What edit mode draws while the arrangement is a draft (v2, an own list, the view read). */
export interface ArrangeEdit {
  draft: Draft
  names: ReadonlyMap<number, string>
  dirty: boolean
  busy: boolean
  said: string | null
  onMove: (id: number, by: -1 | 1) => void
  /** M8.4 N4.1: a symbol dragged into a section (null: No section), before a symbol or at its end. */
  onPlace: (id: number, section: number | null, before: number | null) => void
  onSection: (id: number, by: -1 | 1) => void
  onPick: (id: number) => void
  onSave: () => void
}

/**
 * M8.4 F5: the arrangement of the open own list while editing is a draft held here, saved with one
 * `arrange` (the section order, each symbol's section, the item order, the version `view` answered).
 * Outside edit mode `sendTo` writes the one change at once (the symbol sheet's Move to section).
 * Either way the list is read again whatever the answer.
 *
 * GA6.4: a draft that differs from the list is kept (`v2/draftStore`) on each change, so leaving the
 * page by the bottom bar does not lose it; edit mode starting on the same list, version and day
 * starts from it. Ending edit mode here (Save order, Discard moves, Done) drops it.
 */
export function useArrange({
  ref,
  listId,
  view,
  items,
  editing,
  open,
}: {
  ref: string | null
  listId: number | null
  view: View | undefined
  items: readonly WatchlistItem[]
  editing: boolean
  open: (id: number) => void
}) {
  const client = useQueryClient()
  const [held, setHeld] = useState<{ draft: Draft; base: Draft } | null>(null)
  const [busy, setBusy] = useState(false)
  const [said, setSaid] = useState<string | null>(null)
  const on = editing && view !== undefined && ref !== null
  const wasOn = useRef(false)

  useEffect(() => {
    if (!on) {
      setHeld(null)
      setSaid(null)
      // GA6.4: edit mode ended on this page. Leaving the page itself never comes here.
      if (wasOn.current) dropDraft()
    } else if (view)
      setHeld((was) => {
        if (was) return was
        const kept = listId === null ? null : draftFor(listId, view.version, Date.now())
        return kept
          ? { draft: fitTo(kept.draft, items), base: fitTo(kept.base, items) }
          : { draft: draftOf(view, items), base: draftOf(view, items) }
      })
    wasOn.current = on
  }, [on, view, items, listId])

  // GA6.4: kept while it differs from the list, on the version it was made against.
  useEffect(() => {
    if (!on || !held || !view || listId === null) return
    const draft = fitTo(held.draft, items)
    const base = fitTo(held.base, items)
    if (sameDraft(draft, base)) dropDraft(listId)
    else keepDraft({ listId, version: view.version, day: istDay(Date.now()), draft, base })
  }, [on, held, view, listId, items])

  const change = useCallback(
    (fn: (draft: Draft) => Draft) =>
      setHeld((was) => (was ? { ...was, draft: fn(fitTo(was.draft, items)) } : was)),
    [items]
  )

  const write = useCallback(
    async (draft: Draft) => {
      if (!view || !ref || listId === null) return { said: null, code: null }
      setBusy(true)
      const out = await writeThenRead(client, arrangeKeys(ref), () =>
        callOp('arrange', arrangeReq(draft, listId, view.version))
      )
      setBusy(false)
      return out
    },
    [client, view, ref, listId]
  )

  /** Save order: true once the order is written (review M4: leaving edit mode waits for it). */
  const save = useCallback(async (): Promise<boolean> => {
    if (!held || !ref) return false
    setSaid(null)
    const { draft } = held
    const out = await write(draft)
    setSaid(out.said)
    if (out.code === null) setHeld((was) => was && { ...was, base: draft })
    else if (out.code === 'conflict') {
      // The list is the other screen's now: start the draft again from it.
      const fresh = client.getQueryData<View>(viewKey(ref))
      if (fresh) setHeld({ draft: draftOf(fresh, items), base: draftOf(fresh, items) })
    }
    return out.code === null
  }, [held, ref, write, client, items])

  const names = useMemo(
    () => new Map((view?.sections ?? []).map((section) => [section.id, section.name])),
    [view]
  )
  const draft = held ? fitTo(held.draft, items) : null
  const edit: ArrangeEdit | undefined =
    on && draft && held
      ? {
          draft,
          names,
          dirty: !sameDraft(draft, fitTo(held.base, items)),
          busy,
          said,
          onMove: (id, by) => change((d) => moveRow(d, id, by)),
          onPlace: (id, section, before) => change((d) => placeRow(d, id, section, before)),
          onSection: (id, by) => change((d) => moveSection(d, id, by)),
          onPick: open,
          onSave: () => void save(),
        }
      : undefined

  /** A symbol into a section (or No section): into the draft while editing, else written now. */
  const sendTo = async (id: number, section: number | null): Promise<string | null> => {
    if (edit) {
      change((d) => sendRow(d, id, section))
      return null
    }
    if (!view) return null
    return (await write(sendRow(draftOf(view, items), id, section))).said
  }
  const sectionOf = (id: number): number | null =>
    (edit ? edit.draft.rows.find((row) => row.id === id)?.section : undefined) ??
    view?.rows.find((row) => row.item === id)?.section_id ??
    null
  return { edit, sendTo, sectionOf, save }
}

/** A slot's key for the drag: `s` and a section id for a header, `r` and an item id for a symbol. */
const slotKey = (slot: Slot) => ('header' in slot ? `s${slot.header}` : `r${slot.row}`)

/**
 * Edit mode of an own list in v2: sections with up and down, and each symbol's own controls; M8.4
 * N4.1: or a symbol dragged by its handle to any place, into any section (a drop on a header is
 * that section's top, above the first header is No section). It changes the draft, saved with
 * Save order as the arrows' moves are. A name keeps each of its parts whole, its buttons going
 * under it where they must.
 */
export function ArrangeRows({
  edit,
  items,
  onRemove,
}: {
  edit: ArrangeEdit
  items: readonly WatchlistItem[]
  onRemove: (item: WatchlistItem) => void
}) {
  const { draft } = edit
  const byId = new Map(items.map((item) => [item.id, item]))
  const groups: (number | null)[] = [null, ...draft.sections]
  const keys = slotsOf(draft).map(slotKey)
  const drag = useDragArrange({
    keys,
    fixed: new Set(draft.sections.map((id) => `s${id}`)),
    onDrop: (key, index) => {
      const id = Number(key.slice(1))
      const row = draft.rows.find((each) => each.id === id)
      if (!row) return undefined
      const { section, before } = dropTarget(draft, id, index)
      edit.onPlace(id, section, before)
      const peers = inGroup(draft, section).filter((each) => each.id !== id)
      const at = before === null ? peers.length : peers.findIndex((each) => each.id === before)
      const where = section === null ? 'No section' : (edit.names.get(section) ?? '')
      return `${describe(row.symbol, row.exchange).title} moved to ${ordinal(at + 1)} in ${where}.`
    },
  })
  return (
    <>
      <ul
        ref={drag.listRef}
        className={cn(
          'divide-y divide-[color:var(--divider)]',
          drag.lifted !== null && 'select-none'
        )}
      >
        {groups.flatMap((section) => {
          const rows = inGroup(draft, section)
          const at = section === null ? -1 : draft.sections.indexOf(section)
          const name = section === null ? '' : (edit.names.get(section) ?? '')
          return [
            ...(section === null
              ? []
              : [
                  <li
                    key={`s${section}`}
                    data-section={section}
                    {...drag.slot(`s${section}`)}
                    className="flex min-h-12 items-center gap-1 bg-[color:var(--surface-2)] pl-4"
                  >
                    <span className="min-w-0 flex-1 truncate text-[0.9375rem] font-bold">
                      {name} · {rows.length}
                    </span>
                    <button
                      type="button"
                      className={ICON_BUTTON}
                      disabled={at === 0}
                      onClick={() => edit.onSection(section, -1)}
                      aria-label={`Move section ${name} up`}
                    >
                      <ArrowUp aria-hidden="true" className="size-5" />
                    </button>
                    <button
                      type="button"
                      className={ICON_BUTTON}
                      disabled={at === draft.sections.length - 1}
                      onClick={() => edit.onSection(section, 1)}
                      aria-label={`Move section ${name} down`}
                    >
                      <ArrowDown aria-hidden="true" className="size-5" />
                    </button>
                  </li>,
                ]),
            ...rows.map((row, index) => {
              const named = describe(row.symbol, row.exchange)
              const item = byId.get(row.id)
              return (
                <li
                  key={row.id}
                  {...drag.slot(`r${row.id}`)}
                  className={cn('flex min-h-14 flex-wrap items-center gap-1 py-1 pr-1', LIFTED)}
                >
                  <DragHandle label={`Drag ${named.title}`} {...drag.handle(`r${row.id}`)} />
                  <span className="flex min-w-min flex-1 flex-col gap-0.5">
                    <span className="text-[0.9375rem] leading-tight font-semibold break-words">
                      {named.title}
                    </span>
                    <span className="text-xs leading-tight font-medium break-words text-[color:var(--text-tertiary)]">
                      {named.detail}
                    </span>
                  </span>
                  <span className="ml-auto flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      className={ICON_BUTTON}
                      disabled={index === 0}
                      onClick={() => edit.onMove(row.id, -1)}
                      aria-label={`Move ${named.title} up`}
                    >
                      <ArrowUp aria-hidden="true" className="size-5" />
                    </button>
                    <button
                      type="button"
                      className={ICON_BUTTON}
                      disabled={index === rows.length - 1}
                      onClick={() => edit.onMove(row.id, 1)}
                      aria-label={`Move ${named.title} down`}
                    >
                      <ArrowDown aria-hidden="true" className="size-5" />
                    </button>
                    {draft.sections.length > 0 && (
                      <button
                        type="button"
                        aria-haspopup="dialog"
                        className={ICON_BUTTON}
                        onClick={() => edit.onPick(row.id)}
                        aria-label={`Move ${named.title} to section`}
                      >
                        <FolderInput aria-hidden="true" className="size-5" />
                      </button>
                    )}
                    <button
                      type="button"
                      className={cn(ICON_BUTTON, 'text-[color:var(--down)]')}
                      onClick={() => item && onRemove(item)}
                      aria-label={`Remove ${named.title}`}
                    >
                      <Trash2 aria-hidden="true" className="size-5" />
                    </button>
                  </span>
                </li>
              )
            }),
          ]
        })}
      </ul>
      {/* N4.1: after a drop, for a screen reader: "RELIANCE moved to 1st in Banks." */}
      <output aria-live="polite" className="sr-only">
        {drag.said}
      </output>
      <div
        // Review M4: Save order stays on screen while the list scrolls, just above the bottom bar
        // (on a wide screen there is none). The card clips with overflow-clip in edit mode, as
        // overflow-hidden would hold a sticky bar to the end of the list.
        data-save-bar="true"
        className="sticky bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-10 flex flex-col gap-2 border-t border-[color:var(--divider)] bg-card p-3 md:bottom-0"
      >
        {edit.said && (
          <p role="alert" className="text-sm font-medium text-[color:var(--down)]">
            {edit.said}
          </p>
        )}
        <button
          type="button"
          disabled={!edit.dirty || edit.busy}
          onClick={edit.onSave}
          className={cn(BUTTON, 'bg-primary text-primary-foreground hover:bg-primary/90')}
        >
          {edit.busy ? 'Saving' : 'Save order'}
        </button>
        {/* v0.20.0 review L5: the line's room is kept while the order is saved (an invisible copy
            of it, drawn by CSS, so it is not read out), so the bar, stuck to the bottom, never
            grows when a drop makes the draft dirty: Save stays under a finger tapping it next. */}
        <p
          data-reserve={UNSAVED}
          className="text-xs font-medium text-muted-foreground empty:before:invisible empty:before:content-[attr(data-reserve)]"
        >
          {edit.dirty ? UNSAVED : null}
        </p>
      </div>
    </>
  )
}

/**
 * Review M4: leaving edit mode, or the list, while the moves are not saved asks first (`?sheet=
 * unsaved`, v2 only). Save order writes the draft and goes on; Discard moves drops it and goes on;
 * Keep editing, the close button, a tap outside or Back stays in edit mode with the moves.
 */
export function UnsavedSheet({
  open,
  listName,
  busy,
  onSave,
  onDiscard,
  onKeep,
}: {
  open: boolean
  listName: string
  busy: boolean
  onSave: () => void
  onDiscard: () => void
  onKeep: () => void
}) {
  return (
    <BottomSheet
      open={open}
      onOpenChange={(next) => !next && onKeep()}
      title="Save the new order?"
      description={listName}
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm font-medium">
          You moved symbols in {listName} and have not saved the new order.
        </p>
        <div className="flex flex-col gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={onSave}
            className={cn(BUTTON, 'bg-primary text-primary-foreground hover:bg-primary/90')}
          >
            {busy ? 'Saving' : 'Save order'}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onDiscard}
            className={cn(BUTTON, 'border border-input bg-card hover:bg-accent')}
          >
            Discard moves
          </button>
          <button
            type="button"
            onClick={onKeep}
            className={cn(BUTTON, 'border border-input bg-card hover:bg-accent')}
          >
            Keep editing
          </button>
        </div>
      </div>
    </BottomSheet>
  )
}

/** Where a symbol goes: No section, or one of the list's sections; the current one is ticked. */
function SectionPick({
  title,
  current,
  sections,
  onPick,
  onClose,
}: {
  title: string
  current: number | null
  sections: { id: number; name: string }[]
  onPick: (section: number | null) => Promise<string | null>
  onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const choose = async (section: number | null) => {
    if (section === current) return onClose()
    setBusy(true)
    const said = await onPick(section)
    setBusy(false)
    setProblem(said)
    if (said === null) onClose()
  }
  const options = [{ id: null, name: 'No section' }, ...sections]
  return (
    <BottomSheet
      open
      onOpenChange={(next) => !next && onClose()}
      title="Move to section"
      description={title}
    >
      <div className="flex flex-col">
        {options.map((option) => (
          <button
            key={option.id ?? 'none'}
            type="button"
            disabled={busy}
            aria-pressed={option.id === current}
            onClick={() => void choose(option.id)}
            className={cn(
              'flex min-h-12 w-full items-center gap-3 rounded-xl px-3 text-left text-[0.9375rem] font-semibold outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50',
              option.id === current && 'bg-[color:var(--primary-tint)] font-bold'
            )}
          >
            {option.name}
            {option.id === current && (
              <>
                <Check aria-hidden="true" className="ml-auto size-5" />
                <span className="sr-only">(now)</span>
              </>
            )}
          </button>
        ))}
      </div>
      {problem && (
        <p role="alert" className="px-1 pt-2 text-sm font-medium text-[color:var(--down)]">
          {problem}
        </p>
      )}
    </BottomSheet>
  )
}

/** The F5 sheets (`?sheet=to-section`, `?sheet=to-list`): shown over the list while v2 is on. */
export function ArrangeSheets({
  overlay,
  view,
  items,
  listId,
  sendTo,
  sectionOf,
  onClose,
}: {
  overlay: Overlay | null
  view: View | undefined
  items: readonly WatchlistItem[]
  listId: number | null
  sendTo: (id: number, section: number | null) => Promise<string | null>
  sectionOf: (id: number) => number | null
  onClose: () => void
}) {
  const itemId =
    overlay?.kind === 'pickSection'
      ? overlay.item
      : overlay?.kind === 'pickList'
        ? overlay.item
        : null
  const item = itemId === null ? null : (items.find((each) => each.id === itemId) ?? null)
  const sectionId = overlay?.kind === 'pickList' ? overlay.section : null
  const section =
    sectionId === null ? null : (view?.sections.find((each) => each.id === sectionId) ?? null)
  // What was picked is gone (removed on another screen): the sheet closes rather than stay over nothing.
  const gone =
    view !== undefined &&
    items.length > 0 &&
    ((itemId !== null && item === null) || (sectionId !== null && section === null))
  useEffect(() => {
    if (gone) onClose()
  }, [gone, onClose])
  if (!overlay || !view || listId === null || gone) return null
  if (overlay.kind === 'pickSection' && item) {
    return (
      <SectionPick
        title={describe(item.symbol, item.exchange).title}
        current={sectionOf(item.id)}
        sections={[...view.sections].sort((a, b) => a.position - b.position)}
        onPick={(next) => sendTo(item.id, next)}
        onClose={onClose}
      />
    )
  }
  if (overlay.kind === 'pickList') {
    const keys = item
      ? [`${item.exchange}:${item.symbol}`]
      : view.rows
          .filter((row) => row.item !== null && row.section_id === sectionId)
          .map((row) => row.contract.key)
    return (
      <ListPicker
        view={view}
        keys={keys}
        sectionId={sectionId}
        label={item ? describe(item.symbol, item.exchange).title : (section?.name ?? '')}
        move={overlay.move}
        onClose={onClose}
      />
    )
  }
  return null
}
