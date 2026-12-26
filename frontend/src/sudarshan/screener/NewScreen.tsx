import { ClipboardPaste, FileCheck2, LoaderCircle, TriangleAlert } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router'
import { cn } from '@/lib/utils'
import { ACTION, OUTLINED } from '@/sudarshan/books/cards/parts'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { problemOf, screenerApi } from './api'
import { type DraftRead, draftOfLink, draftOfText, lettersIn } from './draftLink'
import { ScreenEditor } from './ScreenEditor'
import type { Preview, ScreenRow, ScreenSpec } from './types'
import type { Address } from './useScreenerAddress'

/** What the editor starts from: nothing, or a draft the screener's compiler took. */
type Start =
  | { kind: 'blank' }
  | { kind: 'checking' }
  | { kind: 'refused'; words: string; again: (() => void) | null }
  | { kind: 'draft'; spec: ScreenSpec; preview: Preview; n: number }

const BLANK: Start = { kind: 'blank' }

/**
 * A screen being written (`?new=1`): blank, or filled in from a draft that came in the address
 * (`#draft=`, the assistant's link) or was pasted. A draft is checked by the screener's own compiler
 * through the check the editor makes of everything the owner writes, and the builder is filled from
 * what the compiler gives back, never from the draft itself. One that does not fit says why.
 * Nothing is saved until Save.
 */
export function NewScreen({
  address,
  openSheet,
  closeSheet,
  onSaved,
}: {
  address: Address
  openSheet: (sheet: string, extra?: Record<string, string>) => void
  closeSheet: () => void
  onSaved: (row: ScreenRow) => void
}) {
  const letters = lettersIn(useLocation().hash)
  const [start, setStart] = useState<Start>(letters === null ? BLANK : { kind: 'checking' })
  // The answer of an older draft never takes the place of a newer one's.
  const asked = useRef(0)

  const take = useCallback(async (read: Promise<DraftRead>) => {
    const n = ++asked.current
    const show = (next: Start) => {
      if (n === asked.current) setStart(next)
    }
    setStart({ kind: 'checking' })
    const found = await read
    if ('words' in found) {
      show({ kind: 'refused', words: found.words, again: null })
      return
    }
    try {
      const preview = await screenerApi.preview({ spec: found.draft })
      if (preview.spec) show({ kind: 'draft', spec: preview.spec, preview, n })
      else show({ kind: 'refused', words: NOT_CHECKED, again: null })
    } catch (error) {
      const problem = problemOf(error)
      const wrong = problem.code === 'invalid' || problem.code === 'refused'
      show({
        kind: 'refused',
        words: wrong ? `This draft does not fit: ${problem.message}` : problem.message,
        again: wrong ? null : () => void take(Promise.resolve(found)),
      })
    }
  }, [])

  // The draft in the address is taken once: coming back to it with Back changes nothing.
  const taken = useRef<string | null>(null)
  useEffect(() => {
    if (letters === null || taken.current === letters) return
    taken.current = letters
    void take(draftOfLink(letters))
  }, [letters, take])

  const paste = (
    <button
      type="button"
      aria-haspopup="dialog"
      onClick={() => openSheet('paste')}
      className={cn(OUTLINED, 'self-start')}
    >
      <ClipboardPaste aria-hidden="true" className="size-5" />
      Paste a draft
    </button>
  )
  return (
    <div className="flex flex-col gap-3">
      {start.kind === 'checking' ? (
        <output className="flex min-h-14 items-center gap-2 rounded-[1.125rem] border bg-card px-4 text-sm font-semibold shadow-[var(--shadow-card)]">
          <LoaderCircle aria-hidden="true" className="size-5 shrink-0 animate-spin" />
          Checking the draft
        </output>
      ) : start.kind === 'refused' ? (
        <section className="flex flex-col gap-3 rounded-[1.125rem] border bg-card p-4 shadow-[var(--shadow-card)]">
          <p
            role="alert"
            className="flex items-start gap-1.5 text-[0.9375rem] font-semibold [overflow-wrap:anywhere]"
          >
            <TriangleAlert
              aria-hidden="true"
              className="mt-0.5 size-5 shrink-0 text-[color:var(--warning-text)]"
            />
            {start.words}
          </p>
          <div className="flex flex-wrap gap-2">
            {start.again && (
              <button type="button" onClick={start.again} className={OUTLINED}>
                Try again
              </button>
            )}
            {paste}
            <button type="button" onClick={() => setStart(BLANK)} className={OUTLINED}>
              Start with a blank one
            </button>
          </div>
        </section>
      ) : (
        <>
          {start.kind === 'draft' ? (
            <p
              data-from-draft="true"
              className="flex items-start gap-1.5 rounded-xl bg-[color:var(--brand-tint)] px-3 py-2 text-sm font-semibold"
            >
              <FileCheck2 aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-primary" />
              Filled in from a draft. Read it through: nothing is saved until you press Save, and
              then it starts checking.
            </p>
          ) : (
            paste
          )}
          <ScreenEditor
            key={start.kind === 'draft' ? start.n : 0}
            given={start.kind === 'draft' ? start : undefined}
            address={address}
            openSheet={openSheet}
            closeSheet={closeSheet}
            onSaved={onSaved}
          />
        </>
      )}
      <PasteSheet
        open={address.sheet === 'paste'}
        onClose={closeSheet}
        onTake={(text) => {
          closeSheet()
          void take(draftOfText(text))
        }}
      />
    </div>
  )
}

const NOT_CHECKED = 'The screener could not check this draft. Try again in a minute.'

function PasteSheet({
  open,
  onClose,
  onTake,
}: {
  open: boolean
  onClose: () => void
  onTake: (text: string) => void
}) {
  const [text, setText] = useState('')
  return (
    <BottomSheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title="Paste a draft"
      hiddenDescription="Paste the link the assistant gave you, or the draft itself."
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm font-medium text-[color:var(--text-secondary)]">
          The link the assistant gave you, or the draft itself: the text in curly brackets.
        </p>
        <textarea
          aria-label="The draft"
          value={text}
          rows={6}
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          onChange={(event) => setText(event.target.value)}
          className="w-full rounded-xl border border-input bg-card px-3 py-2 text-[0.9375rem] font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
        <p className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
          It takes the place of what is on this page. Nothing is saved until you press Save.
        </p>
        <button
          type="button"
          disabled={!text.trim()}
          onClick={() => {
            onTake(text)
            setText('')
          }}
          className={cn(ACTION, 'bg-primary text-primary-foreground hover:bg-primary/90')}
        >
          Check it and fill it in
        </button>
      </div>
    </BottomSheet>
  )
}
