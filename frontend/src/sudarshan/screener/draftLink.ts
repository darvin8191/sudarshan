/**
 * A drafted screen that arrives from outside the app (D35): in the address after `#draft=`, as the
 * assistant's link carries it (sudarshan/assistant/draftlink.py), or pasted, as that link or as the
 * draft's JSON. It is untrusted: it is unpacked within a limit, read as JSON and handed on as a plain
 * object, and nothing is drawn from it. The page has the screener's own compiler check it and fills
 * the rule builder from what that gives back; only the owner's Save keeps it.
 *
 * What stands after `#` is in no request, so a draft never reaches the server's log.
 */

/** The letters of a link's draft, and the most of them and of what they unpack to (draftlink.py). */
const LETTERS = /^[A-Za-z0-9_-]{8,6000}$/
const MAX_BYTES = 32_000
/** More text than any draft, with the words an answer has around it. */
const MAX_PASTED = 40_000

export const LINK_DAMAGED =
  'This link is cut off or damaged, so its draft could not be read. Ask for the link again, or copy the draft and paste it here.'
export const NOT_A_DRAFT =
  'That is not a draft. A draft is the text in curly brackets the assistant gives: copy it whole, from the first { to the last }.'
export const NO_UNPACKING =
  'This browser cannot open a draft from a link. Update it, or copy the draft and paste it here.'

export type DraftRead = { draft: Record<string, unknown> } | { words: string }

/** The letters of the draft in the page's address (`#draft=...`), or null when there is none. */
export function lettersIn(hash: string): string | null {
  return hash.startsWith('#draft=') ? hash.slice('#draft='.length) : null
}

const asDraft = (text: string): Record<string, unknown> | null => {
  try {
    const read: unknown = JSON.parse(text)
    return read !== null && typeof read === 'object' && !Array.isArray(read)
      ? (read as Record<string, unknown>)
      : null
  } catch {
    return null
  }
}

/** Unpacked text, never more than `MAX_BYTES` of it: a small link must not fill the phone. */
async function unpacked(letters: string): Promise<string> {
  const raw = atob(letters.replace(/-/g, '+').replace(/_/g, '/'))
  const bytes = Uint8Array.from(raw, (letter) => letter.charCodeAt(0))
  const unpacker = new DecompressionStream('deflate')
  const writer = unpacker.writable.getWriter()
  const reader = unpacker.readable.getReader()
  // Damaged letters fail on both ends: the read below says so, once.
  writer
    .write(bytes)
    .then(() => writer.close())
    .catch(() => undefined)
  const parts: Uint8Array[] = []
  let size = 0
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    size += value.length
    if (size > MAX_BYTES) {
      await reader.cancel()
      throw new Error('more than any draft')
    }
    parts.push(value)
  }
  const whole = new Uint8Array(size)
  let at = 0
  for (const part of parts) {
    whole.set(part, at)
    at += part.length
  }
  return new TextDecoder('utf-8', { fatal: true }).decode(whole)
}

/** The draft a link's letters carry, or why it cannot be read. */
export async function draftOfLink(letters: string): Promise<DraftRead> {
  if (!LETTERS.test(letters)) return { words: LINK_DAMAGED }
  if (typeof DecompressionStream === 'undefined') return { words: NO_UNPACKING }
  try {
    const draft = asDraft(await unpacked(letters))
    return draft ? { draft } : { words: LINK_DAMAGED }
  } catch {
    return { words: LINK_DAMAGED }
  }
}

/** The draft in what was pasted: the link itself, or the JSON with or without words around it. */
export async function draftOfText(text: string): Promise<DraftRead> {
  const link = /#draft=([A-Za-z0-9_-]+)/.exec(text)
  if (link) return draftOfLink(link[1])
  if (text.length > MAX_PASTED) return { words: NOT_A_DRAFT }
  const draft = asDraft(text.slice(text.indexOf('{'), text.lastIndexOf('}') + 1))
  return draft ? { draft } : { words: NOT_A_DRAFT }
}
