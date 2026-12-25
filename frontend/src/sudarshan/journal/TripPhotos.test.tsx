/**
 * The pictures on a trade's sheet (M14.4), the bridge a stand-in. Pinned: what is added is shown at
 * once and nothing is read again under the form, a picture not confirmed is sent again under the
 * same request, removing asks first, the limit is said, and every control is 48 dp and named.
 */
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ data: vi.fn() }))
vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  journalData: api.data,
}))
const made = vi.hoisted(() => ({ pictureOf: vi.fn() }))
vi.mock('./photos', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./photos')>()),
  pictureOf: made.pictureOf,
}))

import { useQuery } from '@tanstack/react-query'
import { renderBook } from '@/test/bookPages'
import { JournalError, type TripDetail } from './api'
import { closedTrip } from './fixtures'
import { JOURNAL_KEY } from './keys'
import { PHOTO_WORDS } from './photos'
import { KEPT_WORDS, photoName, TripPhotos } from './TripPhotos'
import type { Photo } from './types'

const AT = Date.UTC(2026, 11, 22, 8, 35, 9) // Tue 22 Dec 2026, 14:05:09 IST
const photo = (id: number, over: Partial<Photo> = {}): Photo => ({
  id,
  kind: 'photo',
  width: 720,
  height: 1600,
  bytes: 210_000,
  created_ms: AT,
  ...over,
})

let reads: number
function Sheet({ photos }: { photos: Photo[] }) {
  const trip = useQuery({
    queryKey: [...JOURNAL_KEY, 'trip', 7],
    queryFn: async () => {
      reads += 1
      return { ...closedTrip({ id: 7, net_paise: 1, close_day: 20261222 }), photos } as TripDetail
    },
    staleTime: Number.POSITIVE_INFINITY,
  })
  return trip.data ? <TripPhotos tripId={7} photos={trip.data.photos ?? []} /> : null
}
const show = (photos: Photo[] = []) => renderBook('/journal', <Sheet photos={photos} />)
const pick = async () => {
  const input = (await screen.findByTestId('photo-input')) as HTMLInputElement
  const file = new File(['x'], 'shot.png', { type: 'image/png' })
  await act(async () => fireEvent.change(input, { target: { files: [file] } }))
}
const calls = (op: string) => api.data.mock.calls.filter(([name]) => name === op)

beforeEach(() => {
  reads = 0
  api.data.mockReset()
  made.pictureOf.mockReset()
  made.pictureOf.mockResolvedValue(new Blob([new Uint8Array([255, 216, 255])]))
})

describe('the pictures on a trade', () => {
  it('says how many, where they are kept and who never sees them, with one button', async () => {
    show()
    const part = await screen.findByRole('region', { name: 'Pictures' })
    expect(within(part).getByText(KEPT_WORDS)).toBeTruthy()
    expect(KEPT_WORDS).toContain('Up to 4 pictures a trade')
    expect(KEPT_WORDS).toContain('nightly backup')
    expect(KEPT_WORDS).toContain('no family member can see them')
    const add = within(part).getByRole('button', { name: 'Add a picture' })
    expect(add.className).toContain('min-h-12')
    const input = screen.getByTestId('photo-input')
    expect(input.getAttribute('accept')).toBe('image/jpeg,image/png,image/webp')
    expect(within(part).queryByTestId('trip-photos')).toBeNull()
  })

  it('shows what was added at once, and reads nothing again under the form', async () => {
    api.data.mockResolvedValue(photo(3))
    show([photo(2, { kind: 'chart' })])
    await pick()
    await waitFor(() =>
      expect(within(screen.getByTestId('trip-photos')).getAllByRole('button')).toHaveLength(2)
    )
    expect(calls('photo_add')[0][1]).toMatchObject({ id: 7, kind: 'photo', image_b64: '/9j/' })
    expect(reads).toBe(1)
    expect(
      screen.getAllByRole('button').map((b) => b.getAttribute('aria-label') ?? b.textContent)
    ).toEqual([
      'Chart of Tue 22 Dec 2026, 14:05:09',
      'Picture of Tue 22 Dec 2026, 14:05:09',
      'Add a picture',
    ])
  })

  it('opens one large with its date, and shows it from the owner’s own address', async () => {
    show([photo(3)])
    const small = await screen.findByRole('button', { name: photoName(photo(3)) })
    expect(small.getAttribute('aria-pressed')).toBe('false')
    fireEvent.click(small)
    const open = screen.getByTestId('trip-photo-open')
    const image = within(open).getByRole('img', { name: 'Picture of Tue 22 Dec 2026, 14:05:09' })
    expect(image.getAttribute('src')).toBe('/sudarshan/journal/api/photos/3')
    expect([image.getAttribute('width'), image.getAttribute('height')]).toEqual(['720', '1600'])
    const alone = within(open).getByRole('link', { name: 'Open alone' })
    expect(alone.getAttribute('href')).toBe('/sudarshan/journal/api/photos/3')
    expect(alone.getAttribute('rel')).toContain('noopener')
    fireEvent.error(image)
    expect(within(open).getByText(PHOTO_WORDS.notShown)).toBeTruthy()
    fireEvent.click(small)
    expect(screen.queryByTestId('trip-photo-open')).toBeNull()
  })

  it('asks before it removes one, and keeps it on Keep it', async () => {
    api.data.mockResolvedValue({ id: 3, version: null, words: null })
    show([photo(3), photo(4)])
    fireEvent.click((await screen.findAllByRole('button', { name: photoName(photo(3)) }))[0])
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    fireEvent.click(screen.getByRole('button', { name: 'Keep it' }))
    expect(calls('photo_remove')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove it' }))
    await waitFor(() => expect(screen.queryByTestId('trip-photo-open')).toBeNull())
    expect(calls('photo_remove').map(([, args]) => args)).toEqual([{ id: 3 }])
    expect(within(screen.getByTestId('trip-photos')).getAllByRole('button')).toHaveLength(1)
    expect(reads).toBe(1)
  })

  it('sends one that was not confirmed again under the same request, so it is kept once', async () => {
    const words = 'Not confirmed: open the journal again to see whether it was saved.'
    api.data.mockRejectedValueOnce(new JournalError({ code: 'refused', message: words }))
    api.data.mockResolvedValueOnce(photo(3))
    show()
    await pick()
    expect(await screen.findByText(words)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Send it again' }))
    expect(await screen.findByRole('button', { name: photoName(photo(3)) })).toBeTruthy()
    const ids = calls('photo_add').map(([, args]) => args.request_id)
    expect(ids).toHaveLength(2)
    expect(ids[0]).toBe(ids[1])
    expect(screen.queryByText(words)).toBeNull()
  })

  it('says why a picture could not be opened, and sends nothing', async () => {
    made.pictureOf.mockRejectedValue(
      new JournalError({ code: 'refused', message: PHOTO_WORDS.unreadable })
    )
    show()
    await pick()
    expect(await screen.findByText(PHOTO_WORDS.unreadable)).toBeTruthy()
    expect(api.data).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Send it again' })).toBeNull()
  })

  it('takes no fifth picture, and says what to do', async () => {
    show([1, 2, 3, 4].map((id) => photo(id)))
    expect(
      await screen.findByText('This trade has its 4 pictures. Remove one to add another.')
    ).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Add a picture' })).toBeNull()
  })
})
