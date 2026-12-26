/**
 * A drafted screen as it arrives (D35): the link's letters as the server packs them
 * (sudarshan/assistant/tests/vectors/draft_links.json, which the server's own test reads too), what
 * is pasted, and everything that is no draft.
 */
import { deflateSync } from 'node:zlib'
import { describe, expect, it, vi } from 'vitest'
import vectors from '../../../../sudarshan/assistant/tests/vectors/draft_links.json'
import {
  draftOfLink,
  draftOfText,
  LINK_DAMAGED,
  lettersIn,
  NO_UNPACKING,
  NOT_A_DRAFT,
} from './draftLink'

const packed = (text: string | Uint8Array) => deflateSync(text).toString('base64url')
const LINK = `https://app.example-desk.in/screener?new=1#draft=${vectors.cases[0].letters}`

describe('the letters of a link', () => {
  it.each(vectors.cases)('$id: $why', async ({ letters, draft }) => {
    expect(await draftOfLink(letters)).toEqual({ draft })
  })

  it('are found in the address after #draft= alone', () => {
    expect(lettersIn('#draft=abc')).toBe('abc')
    expect(lettersIn('#draft=')).toBe('')
    expect(lettersIn('')).toBeNull()
    expect(lettersIn('#other=1')).toBeNull()
  })

  it('refuse a copy with a wrong letter anywhere', async () => {
    const { letters } = vectors.cases[0]
    for (const at of [2, 40, 111, 200, letters.length - 3]) {
      const other = letters[at] === 'A' ? 'B' : 'A'
      const wrong = letters.slice(0, at) + other + letters.slice(at + 1)
      expect(await draftOfLink(wrong), `letter ${at}`).toEqual({ words: LINK_DAMAGED })
    }
  })

  it.each([
    ['cut off', vectors.cases[0].letters.slice(0, -20)],
    ['empty', ''],
    ['other letters', '%7B%22name%22%7D%%%%'],
    ['not packed', 'eyJuYW1lIjoieCJ9'],
    ['no JSON', packed('name: x')],
    ['a list', packed('[1, 2]')],
    ['a word', packed('"screen"')],
    ['nothing', packed('null')],
    ['no text', packed(new Uint8Array([0xff, 0xfe, 0x7b, 0x7d]))],
    ['more letters than any draft', 'A'.repeat(6001)],
  ])('refuse what is %s', async (_what, letters) => {
    expect(await draftOfLink(letters)).toEqual({ words: LINK_DAMAGED })
  })

  it('never unpack a small link to a large text', async () => {
    const bomb = packed(`{"name":"${' '.repeat(3_000_000)}"}`)
    expect(bomb.length).toBeLessThan(6000)
    expect(await draftOfLink(bomb)).toEqual({ words: LINK_DAMAGED })
  })

  it('say so where a browser cannot unpack them', async () => {
    vi.stubGlobal('DecompressionStream', undefined)
    expect(await draftOfLink(vectors.cases[0].letters)).toEqual({ words: NO_UNPACKING })
    vi.unstubAllGlobals()
  })
})

describe('what is pasted', () => {
  const { draft } = vectors.cases[0]
  it.each([
    ['the link', LINK],
    ['the link in a sentence', `Here it is: ${LINK} (tap it).`],
    ['the JSON', JSON.stringify(draft)],
    [
      'the JSON in a code block',
      `\`\`\`json\n${JSON.stringify(draft, null, 2)}\n\`\`\`\nSave it if you like.`,
    ],
  ])('%s', async (_what, text) => {
    expect(await draftOfText(text)).toEqual({ draft })
  })

  it.each([
    ['words', 'RSI above 60'],
    ['a list', '[{"name": "x"}, {"name": "y"}]'],
    ['half of it', JSON.stringify(draft).slice(0, 90)],
    ['nothing', ''],
    ['more than any draft', `{"name": "${'x'.repeat(50_000)}"}`],
  ])('is no draft: %s', async (_what, text) => {
    expect(await draftOfText(text)).toEqual({ words: NOT_A_DRAFT })
  })

  it('names a damaged link as one', async () => {
    expect(await draftOfText(LINK.slice(0, -5))).toEqual({ words: LINK_DAMAGED })
  })
})
