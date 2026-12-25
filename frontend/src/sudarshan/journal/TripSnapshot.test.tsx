/**
 * The chart kept as a picture on the trade it was opened from (M14.4): only on such a chart, with
 * what it shows and when written above it, once for one tap, and in words when it cannot be.
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ data: vi.fn() }))
vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  journalData: api.data,
}))
const made = vi.hoisted(() => ({ smaller: vi.fn() }))
vi.mock('./photos', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./photos')>()),
  smaller: made.smaller,
}))

import { JournalError } from './api'
import { PHOTO_WORDS } from './photos'
import { captioned, TripSnapshot } from './TripSnapshot'

const drawnText: string[] = []
beforeEach(() => {
  drawnText.length = 0
  api.data.mockReset()
  made.smaller.mockReset()
  made.smaller.mockResolvedValue(new Blob([new Uint8Array([255, 216, 255])]))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    fillRect: vi.fn(),
    fillText: (text: string) => drawnText.push(text),
    drawImage: vi.fn(),
  } as never)
})

afterEach(() => vi.restoreAllMocks())

const canvas = (width = 780, height = 900) => {
  const made = document.createElement('canvas')
  made.width = width
  made.height = height
  return made
}
const show = (over: Partial<Parameters<typeof TripSnapshot>[0]> = {}) =>
  render(
    <TripSnapshot
      tripId={7}
      chart={{ picture: () => canvas() }}
      symbol="NIFTY22DEC2625800CE"
      exchange="NFO"
      interval="5m"
      {...over}
    />
  )
const tap = async (name: string) =>
  act(async () => fireEvent.click(screen.getByRole('button', { name })))

describe('the chart on a trade', () => {
  it('is offered only on a chart opened from a trade', () => {
    show({ tripId: null })
    expect(screen.queryByTestId('trip-snapshot')).toBeNull()
  })

  it('goes to that trade with the contract, the candles and the moment written above it', async () => {
    api.data.mockResolvedValue({ id: 3 })
    show()
    const button = screen.getByRole('button', { name: 'Save to this trade' })
    expect(button.className).toContain('min-h-12')
    await tap('Save to this trade')
    expect(await screen.findByText(/This chart is on the trade now/)).toBeTruthy()
    expect(drawnText[0]).toBe('NIFTY 25,800 CE · 5m')
    expect(drawnText[1]).toMatch(/^NFO · 22 Dec 2026 · as on .+, \d\d:\d\d:\d\d IST$/)
    expect(api.data.mock.calls.map(([op, args]) => [op, args.id, args.kind])).toEqual([
      ['photo_add', 7, 'chart'],
    ])
    expect(screen.getByRole('button', { name: 'Save again' })).toBeTruthy()
  })

  it('says the chart is not drawn yet, and sends nothing', async () => {
    show({ chart: { picture: () => null } })
    await tap('Save to this trade')
    expect(await screen.findByText(PHOTO_WORDS.noChart)).toBeTruthy()
    expect(api.data).not.toHaveBeenCalled()
  })

  it('sends the same picture again after an answer that did not come', async () => {
    const words = 'Not confirmed: open the journal again to see whether it was saved.'
    api.data.mockRejectedValueOnce(new JournalError({ code: 'refused', message: words }))
    api.data.mockResolvedValueOnce({ id: 3 })
    const picture = vi.fn(() => canvas())
    show({ chart: { picture } })
    await tap('Save to this trade')
    expect(await screen.findByText(words)).toBeTruthy()
    await tap('Send it again')
    expect(await screen.findByText(/This chart is on the trade now/)).toBeTruthy()
    expect(picture).toHaveBeenCalledTimes(1)
    const ids = api.data.mock.calls.map(([, args]) => args.request_id)
    expect(ids).toHaveLength(2)
    expect(ids[0]).toBe(ids[1])
  })

  it('keeps the chart’s own sharpness under the strip', () => {
    const out = captioned(canvas(1170, 1500), 'NIFTY FUT · 1m', 'NFO', 3)
    expect([out.width, out.height]).toEqual([1170, 1500 + 46 * 3])
  })
})
