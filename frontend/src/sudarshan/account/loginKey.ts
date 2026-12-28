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
}

export interface KeyState {
  /** Codes are asked for on this account, so a new key needs one too. */
  two_factor: boolean
  /** A new key was made here and has not had its first code. */
  waiting: boolean
}

export type Answer<T> = { ok: true; data: T } | { ok: false; words: string }

const API = '/sudarshan/login-key/api'
export const NO_ANSWER = 'No answer came. Check the connection, then try again.'

interface Body<T> {
  status?: string
  message?: unknown
  data?: T
}

/** A refusal in the server's own words; without any, that nothing came. */
const refusal = (body: Body<unknown> | undefined): { ok: false; words: string } => {
  const said = body?.message
  return { ok: false, words: typeof said === 'string' && said !== '' ? said : NO_ANSWER }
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
  confirm: (code: string) => post<object>('confirm', { code }),
  drop: () => post<object>('drop', {}),
}
