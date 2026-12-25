/**
 * A picture on its way to a trade (M14.4). It is made smaller here, on the phone, before anything
 * is sent: drawn onto a white canvas at 1,600 pixels on its longest side at most and written as a
 * JPEG, a few hundred kilobytes, without anything else the file carried. The service checks what
 * arrives by its bytes and draws it once more for itself (sudarshan/journal/photos.py).
 */
import { JournalError, journalData } from './api'
import { LIMITS, type Photo, type PhotoKind } from './types'

/** What the phone's picker offers. */
export const PICK_TYPES = 'image/jpeg,image/png,image/webp'

export const PHOTO_WORDS = {
  unreadable:
    'This picture could not be opened on this phone. Take a screenshot of it, then add that.',
  tooLarge: 'This picture is too large even after it was made smaller. Crop it, then add it again.',
  notShown: 'This picture could not be shown. Check the connection, then open the trade again.',
  noChart: 'The chart is not drawn yet. Wait for its candles, then save it again.',
} as const

/** The longest side and the quality tried in turn, until the picture is within its limit. */
const TRIES: ReadonlyArray<readonly [side: number, quality: number]> = [
  [1600, 0.85],
  [1600, 0.7],
  [1280, 0.7],
  [1024, 0.6],
]

/** A size with its longest side at most `side`, in whole pixels; a smaller picture stays as it is. */
export function fitted(width: number, height: number, side: number): [number, number] {
  const scale = Math.min(1, side / Math.max(width, height, 1))
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))]
}

const jpegOf = (canvas: HTMLCanvasElement, quality: number): Promise<Blob | null> =>
  new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality))

/** `source` as a JPEG within the picture limit. */
export async function smaller(
  source: CanvasImageSource,
  width: number,
  height: number
): Promise<Blob> {
  for (const [side, quality] of TRIES) {
    const canvas = document.createElement('canvas')
    const [w, h] = fitted(width, height, side)
    canvas.width = w
    canvas.height = h
    const pen = canvas.getContext('2d')
    if (!pen) break
    pen.fillStyle = '#ffffff' // a JPEG has no see-through: without this it is black
    pen.fillRect(0, 0, w, h)
    pen.drawImage(source, 0, 0, w, h)
    const made = await jpegOf(canvas, quality)
    if (!made) break
    if (made.size <= LIMITS.photo_bytes) return made
  }
  throw new JournalError({ code: 'refused', message: PHOTO_WORDS.tooLarge })
}

/** A picture the owner picked, ready to send. */
export async function pictureOf(file: Blob): Promise<Blob> {
  let opened: ImageBitmap
  try {
    opened = await createImageBitmap(file) // upright, as the phone held it
  } catch {
    throw new JournalError({ code: 'refused', message: PHOTO_WORDS.unreadable })
  }
  try {
    return await smaller(opened, opened.width, opened.height)
  } finally {
    opened.close()
  }
}

/** A blob's bytes as base64. */
export function base64Of(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? '').replace(/^[^,]*,/, ''))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
}

/** A picture ready to go: sent again under the same `requestId`, it is kept once. */
export interface Outgoing {
  kind: PhotoKind
  picture: Blob
  requestId: string
}

export const outgoing = (kind: PhotoKind, picture: Blob): Outgoing => ({
  kind,
  picture,
  requestId: crypto.randomUUID(),
})

/** Put a picture on a trade; what the service kept of it. */
export async function sendPicture(tripId: number, one: Outgoing): Promise<Photo> {
  return journalData('photo_add', {
    id: tripId,
    kind: one.kind,
    image_b64: await base64Of(one.picture),
    request_id: one.requestId,
  })
}
