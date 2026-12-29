/**
 * The key of the login codes, as Profile asks for it (M2.1, `blueprints/sudarshan_login_key.py`).
 * Every answer comes back as words the page can show; nothing here throws.
 */
import { webClient } from '@/api/client'

export interface KeyData {
  /** What an authenticator app takes as the "setup key". */
  key: string
  /** The same as an `otpauth://` link, which an authenticator app on this phone opens. */
  link: string
  /** The same as a picture for another device's camera: a PNG in base64. */
  qr: string
  /** When a new key was made, as its entry's name ends: "28 Dec 16.40". Empty for the one in use. */
  made: string
}

export interface KeyState {
  /** Codes are asked for on this account, so a new key needs one too. */
  two_factor: boolean
  /** A new key was made here and has not had its first code. */
  waiting: boolean
  /** When it was made, as its entry is named. */
  made: string
}

/** What a refusal changes for the page: the new key is in use already, or none waits any more. */
export type Refusal = 'in_use' | 'nothing_waits'
export type Answer<T> = { ok: true; data: T } | { ok: false; words: string; kind?: Refusal }

const API = '/sudarshan/login-key/api'
export const NO_ANSWER = 'No answer came. Check the connection, then try again.'

interface Body<T> {
  status?: string
  message?: unknown
  kind?: Refusal
  data?: T
}

/** A refusal in the server's own words; without any, that nothing came. */
const refusal = (body: Body<unknown> | undefined): Extract<Answer<never>, { ok: false }> => {
  const said = body?.message
  return typeof said === 'string' && said !== ''
    ? { ok: false, words: said, kind: body?.kind }
    : { ok: false, words: NO_ANSWER }
}

async function asked<T>(send: () => Promise<{ data: Body<T> }>): Promise<Answer<T>> {
  try {
    const { data: body } = await send()
    return body?.status === 'success' && body.data ? { ok: true, data: body.data } : refusal(body)
  } catch (error) {
    return refusal((error as { response?: { data?: Body<unknown> } }).response?.data)
  }
}

const post = <T>(what: string, body: object) =>
  asked<T>(() => webClient.post(`${API}/${what}`, body))

export const loginKey = {
  state: () => asked<KeyState>(() => webClient.get(`${API}/state`)),
  show: (password: string) => post<KeyData>('show', { password }),
  make: (password: string, code: string) => post<KeyData>('new', { password, code }),
  confirm: (code: string) => post<{ made: string }>('confirm', { code }),
  drop: () => post<object>('drop', {}),
  /** Whether a code is from the key in use, in the server's words (E33, v0.29.2). */
  check: (code: string) => post<{ words: string }>('check', { code }),
}
