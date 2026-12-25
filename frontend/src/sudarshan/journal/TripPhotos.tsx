// SUDARSHAN M14.4: the pictures on a trade, on its sheet. A row of small ones; a tap shows one
// large, with its date, a way to open it alone and a way to remove it (asked once). Adding takes
// the phone's own picker (camera or gallery); the picture is made smaller here before it is sent
// (photos.ts). A picture is no part of the form: it is kept as soon as it is added, the form's
// unsaved changes stay as they are, and the trade's version does not move.
import { useQueryClient } from '@tanstack/react-query'
import { ExternalLink, ImagePlus, LoaderCircle, Trash2 } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { istTime } from '@/sudarshan/books/time'
import { dayOfInstant } from '@/sudarshan/portfolio/days'
import { journalData, photoUrl, problemOf, type TripDetail } from './api'
import { JOURNAL_KEY } from './keys'
import { dayWords } from './live'
import { Problem, Section } from './parts'
import { type Outgoing, outgoing, PHOTO_WORDS, PICK_TYPES, pictureOf, sendPicture } from './photos'
import { LIMITS, type Photo } from './types'

const BUTTON =
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] border border-input bg-card px-4 text-[0.9375rem] font-semibold hover:bg-accent focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-60'

export const KEPT_WORDS = `Up to ${LIMITS.photos_per_trade} pictures a trade, made smaller on this phone before they are sent. They stay on your server and in its nightly backup; no family member can see them. To add the chart, tap See on chart below, then Save to this trade.`

/** "Chart of Tue 22 Dec 2026, 14:05:09", "Picture of ...": what a picture is called. */
export function photoName(photo: Photo): string {
  const kind = photo.kind === 'chart' ? 'Chart' : 'Picture'
  return `${kind} of ${dayWords(dayOfInstant(photo.created_ms))}, ${istTime(photo.created_ms)}`
}

export function TripPhotos({ tripId, photos }: { tripId: number; photos: readonly Photo[] }) {
  const queries = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const hintId = useId()
  const [shown, setShown] = useState<number | null>(null)
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState<'adding' | 'removing' | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [waiting, setWaiting] = useState<Outgoing | null>(null)
  const [unshown, setUnshown] = useState<ReadonlySet<number>>(new Set())
  const open = photos.find((p) => p.id === shown) ?? null
  const full = photos.length >= LIMITS.photos_per_trade

  /** The trade's pictures as they are now, put in the read trade: nothing is read again. */
  const put = (change: (now: Photo[]) => Photo[]) =>
    queries.setQueryData<TripDetail>([...JOURNAL_KEY, 'trip', tripId], (trip) =>
      trip ? { ...trip, photos: change(trip.photos ?? []) } : trip
    )

  const send = async (one: Outgoing) => {
    const made = await sendPicture(tripId, one)
    setWaiting(null)
    put((now) => [...now.filter((p) => p.id !== made.id), made])
  }

  const run = async (what: 'adding' | 'removing', work: () => Promise<void>) => {
    if (busy) return
    setBusy(what)
    setProblem(null)
    try {
      await work()
    } catch (error) {
      setProblem(problemOf(error).message)
    } finally {
      setBusy(null)
    }
  }

  const pick = (file: File | undefined) => {
    if (!file) return
    void run('adding', async () => {
      const one = outgoing('photo', await pictureOf(file))
      setWaiting(one)
      await send(one)
    })
  }

  const remove = (photo: Photo) =>
    void run('removing', async () => {
      await journalData('photo_remove', { id: photo.id })
      put((now) => now.filter((p) => p.id !== photo.id))
      setShown(null)
      setAsking(false)
    })

  return (
    <Section title="Pictures">
      {photos.length > 0 && (
        <ul className="grid grid-cols-4 gap-2" data-testid="trip-photos">
          {photos.map((photo) => (
            <li key={photo.id}>
              <button
                type="button"
                aria-pressed={photo.id === shown}
                aria-label={photoName(photo)}
                onClick={() => {
                  setAsking(false)
                  setShown(photo.id === shown ? null : photo.id)
                }}
                className={cn(
                  'relative block aspect-square min-h-12 w-full overflow-hidden rounded-[0.75rem] border bg-[color:var(--divider)] focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50',
                  photo.id === shown
                    ? 'border-2 border-[color:var(--brand)]'
                    : 'border-[color:var(--border-strong)]'
                )}
              >
                <img
                  src={photoUrl(photo.id)}
                  alt=""
                  loading="lazy"
                  decoding="async"
                  className="size-full object-cover"
                />
                {photo.kind === 'chart' && (
                  <span className="absolute bottom-0 left-0 rounded-tr-md bg-card px-1.5 text-[0.6875rem] font-semibold text-[color:var(--text-primary)]">
                    Chart
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
      {open && (
        <figure className="flex flex-col gap-2" data-testid="trip-photo-open">
          {unshown.has(open.id) ? (
            <Problem>{PHOTO_WORDS.notShown}</Problem>
          ) : (
            <img
              src={photoUrl(open.id)}
              alt={photoName(open)}
              width={open.width}
              height={open.height}
              onError={() => setUnshown((now) => new Set(now).add(open.id))}
              className="h-auto w-full rounded-[0.75rem] border border-[color:var(--border-strong)]"
            />
          )}
          <figcaption className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
            {photoName(open)}
          </figcaption>
          {asking ? (
            <div className="flex flex-col gap-2">
              <p className="text-sm font-semibold">
                Remove this picture? It cannot be brought back from here.
              </p>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={busy !== null}
                  onClick={() => remove(open)}
                  className={BUTTON}
                >
                  {busy === 'removing' && (
                    <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
                  )}
                  {busy === 'removing' ? 'Removing' : 'Remove it'}
                </button>
                <button type="button" onClick={() => setAsking(false)} className={BUTTON}>
                  Keep it
                </button>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <a
                href={photoUrl(open.id)}
                target="_blank"
                rel="noopener noreferrer"
                className={BUTTON}
              >
                <ExternalLink aria-hidden="true" className="size-4" />
                Open alone
              </a>
              <button type="button" onClick={() => setAsking(true)} className={BUTTON}>
                <Trash2 aria-hidden="true" className="size-4" />
                Remove
              </button>
            </div>
          )}
        </figure>
      )}
      {!full && (
        <>
          <input
            ref={input}
            type="file"
            accept={PICK_TYPES}
            className="sr-only"
            tabIndex={-1}
            aria-hidden="true"
            data-testid="photo-input"
            onChange={(event) => {
              pick(event.target.files?.[0])
              event.target.value = '' // the same picture picked again is a pick
            }}
          />
          <button
            type="button"
            disabled={busy !== null}
            aria-describedby={hintId}
            onClick={() => input.current?.click()}
            className={BUTTON}
          >
            {busy === 'adding' ? (
              <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
            ) : (
              <ImagePlus aria-hidden="true" className="size-4" />
            )}
            {busy === 'adding' ? 'Adding' : 'Add a picture'}
          </button>
        </>
      )}
      {problem && (
        <div className="flex flex-col gap-2">
          <Problem>{problem}</Problem>
          {waiting && (
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void run('adding', () => send(waiting))}
              className={BUTTON}
            >
              Send it again
            </button>
          )}
        </div>
      )}
      <p id={hintId} className="text-xs font-medium text-[color:var(--text-tertiary)]">
        {full
          ? `This trade has its ${LIMITS.photos_per_trade} pictures. Remove one to add another.`
          : KEPT_WORDS}
      </p>
    </Section>
  )
}
