/**
 * A picture made smaller on the phone before it is sent (M14.4). jsdom draws nothing, so the canvas
 * is a stand-in that writes down the size and the quality it was asked for and answers with a blob
 * of the length the test says.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ data: vi.fn() }))
vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  journalData: api.data,
}))

import { base64Of, fitted, outgoing, PHOTO_WORDS, pictureOf, sendPicture, smaller } from './photos'
import { LIMITS } from './types'

let asked: Array<{ width: number; height: number; quality: number; white: boolean }>
let bytesFor: (quality: number, width: number) => number | null

beforeEach(() => {
  asked = []
  bytesFor = () => 1000
  api.data.mockReset()
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function (
    this: HTMLCanvasElement
  ) {
    const canvas = this
    return {
      fillStyle: '',
      fillRect(_x: number, _y: number, w: number, h: number) {
        canvas.dataset.white = String(this.fillStyle === '#ffffff' && w === canvas.width && h > 0)
      },
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D
  } as never)
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(function (
    this: HTMLCanvasElement,
    done: BlobCallback,
    type?: string,
    quality?: number
  ) {
    const { width, height } = this
    asked.push({ width, height, quality: quality ?? 0, white: this.dataset.white === 'true' })
    const size = bytesFor(quality ?? 0, width)
    done(size === null ? null : new Blob([new Uint8Array(size)], { type }))
  })
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const source = {} as CanvasImageSource

describe('a picture made smaller', () => {
  it.each([
    [1080, 2400, 1600, [720, 1600]], // a phone's screenshot
    [4000, 3000, 1600, [1600, 1200]], // its camera
    [800, 600, 1600, [800, 600]], // small already: never blown up
    [5000, 1, 1600, [1600, 1]],
  ])('%i x %i within %i is %j', (w, h, side, want) => {
    expect(fitted(w, h, side)).toEqual(want)
  })

  it('is drawn on white, at 1,600 at most, and goes down until it is within the limit', async () => {
    bytesFor = (quality, width) =>
      quality === 0.7 && width === 1280 ? LIMITS.photo_bytes : LIMITS.photo_bytes + 1
    const made = await smaller(source, 4000, 3000)
    expect(made.type).toBe('image/jpeg')
    expect(made.size).toBe(LIMITS.photo_bytes)
    expect(asked).toEqual([
      { width: 1600, height: 1200, quality: 0.85, white: true },
      { width: 1600, height: 1200, quality: 0.7, white: true },
      { width: 1280, height: 960, quality: 0.7, white: true },
    ])
  })

  it('says to crop one that stays too large, and one the phone cannot open', async () => {
    bytesFor = () => LIMITS.photo_bytes + 1
    await expect(smaller(source, 4000, 3000)).rejects.toThrow(PHOTO_WORDS.tooLarge)
    vi.stubGlobal('createImageBitmap', vi.fn().mockRejectedValue(new Error('no decoder')))
    await expect(pictureOf(new Blob(['x']))).rejects.toThrow(PHOTO_WORDS.unreadable)
  })

  it('gives the opened picture back to the phone however it ends', async () => {
    const close = vi.fn()
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width: 40, height: 30, close }))
    await pictureOf(new Blob(['x']))
    expect(close).toHaveBeenCalledTimes(1)
    bytesFor = () => null
    await expect(pictureOf(new Blob(['x']))).rejects.toThrow()
    expect(close).toHaveBeenCalledTimes(2)
  })
})

describe('a picture sent', () => {
  it('goes as base64 with its kind and the same request id each time', async () => {
    api.data.mockResolvedValue({ id: 3 })
    const one = outgoing('chart', new Blob([new Uint8Array([255, 216, 255, 0])]))
    expect(await base64Of(one.picture)).toBe('/9j/AA==')
    await sendPicture(7, one)
    await sendPicture(7, one)
    expect(api.data.mock.calls).toEqual([
      ['photo_add', { id: 7, kind: 'chart', image_b64: '/9j/AA==', request_id: one.requestId }],
      ['photo_add', { id: 7, kind: 'chart', image_b64: '/9j/AA==', request_id: one.requestId }],
    ])
    expect(outgoing('photo', one.picture).requestId).not.toBe(one.requestId)
  })
})
