import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const [get, post] = [vi.fn(), vi.fn()]
vi.mock('@/api/client', () => ({
  webClient: { get: (...a: unknown[]) => get(...a), post: (...a: unknown[]) => post(...a) },
}))
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { LoginKey } from './LoginKey'
import { NO_ANSWER } from './loginKey'

const API = '/sudarshan/login-key/api'
const KEY = 'MADEUPKEYFORTHISTESTONLYAAAAAAAA' // made up here
const DATA = { key: KEY, link: `otpauth://totp/SUDARSHAN:x?secret=${KEY}`, qr: 'aGVsbG8=' }
const ok = (data: object) => Promise.resolve({ data: { status: 'success', data } })
const refused = (message: string) =>
  Promise.reject({ response: { data: { status: 'error', message } } })

const button = (name: string) => screen.getByRole('button', { name })
const press = (name: string) => fireEvent.click(button(name))
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
const problem = () => screen.getByRole('alert')
const phone = (agent: string) => vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(agent)

let state = { two_factor: true, waiting: false }
const write = vi.fn(async (_text: string) => {})

beforeEach(() => {
  state = { two_factor: true, waiting: false }
  get.mockReset().mockImplementation(() => ok(state))
  post.mockReset()
  toast.success.mockReset()
  write.mockClear()
  Object.defineProperty(navigator, 'clipboard', { value: { writeText: write }, configurable: true })
  phone('Mozilla/5.0 (Linux; Android 16) Chrome/143')
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

async function open() {
  render(<LoginKey />)
  await waitFor(() => expect(get).toHaveBeenCalledWith(`${API}/state`))
}
async function made() {
  await open()
  press('Make a new key')
  type(
    await screen.findByLabelText('Your SUDARSHAN password').then(() => 'Your SUDARSHAN password'),
    'pw'
  )
  type('The code your app shows now', '12 34 56')
  post.mockImplementationOnce(() => ok(DATA))
  press('Make a new key')
  await screen.findByLabelText('The code of the new entry')
}

describe('the key of the login codes', () => {
  it('is on the page only after the password, and seen only on one more tap', async () => {
    await open()
    expect(document.body.textContent).not.toContain(KEY)
    press('Get the key')
    expect(button('Get the key')).toBeDisabled()
    type('Your SUDARSHAN password', 'wrong')
    post.mockImplementationOnce(() => refused('That is not the password.'))
    press('Get the key')
    await waitFor(() => expect(problem()).toHaveTextContent('That is not the password.'))
    post.mockImplementationOnce(() => ok(DATA))
    press('Get the key')
    await screen.findByRole('button', { name: 'Copy the key' })
    expect(post).toHaveBeenLastCalledWith(`${API}/show`, { password: 'wrong' })
    // A picture of this screen gives nothing away.
    expect(document.body.textContent).not.toContain(KEY)
    expect(screen.queryByAltText('QR code of the key')).toBeNull()
    press('Copy the key')
    expect(write).toHaveBeenCalledWith(KEY)
    press('Show the key and its QR code')
    expect(screen.getByText(KEY)).toBeInTheDocument()
    expect(screen.getByAltText('QR code of the key')).toHaveAttribute(
      'src',
      'data:image/png;base64,aGVsbG8='
    )
    expect(screen.getByText(/Send nobody a picture of this/)).toBeInTheDocument()
    press('Done')
    expect(document.body.textContent).not.toContain(KEY)
  })

  it('is changed with the password, the code of now and the first code of the new one', async () => {
    await made()
    expect(post).toHaveBeenCalledWith(`${API}/new`, { password: 'pw', code: '123456' })
    expect(document.body.textContent).not.toContain(KEY)
    expect(screen.getByRole('link', { name: 'Open in the authenticator app' })).toHaveAttribute(
      'href',
      DATA.link
    )
    // Getting the key into the app asks the server nothing, whatever stands in the code's field.
    type('The code of the new entry', '654321')
    for (const name of ['Copy the key', 'Show the key and its QR code']) press(name)
    expect(post).toHaveBeenCalledTimes(1)
    press('Hide the key and its QR code')
    type('The code of the new entry', '')
    expect(button('Use the new key')).toBeDisabled()
    type('The code of the new entry', '65432')
    expect(button('Use the new key')).toBeDisabled()
    type('The code of the new entry', '654321')
    post.mockImplementationOnce(() => refused('That code is from the old key.'))
    press('Use the new key')
    await waitFor(() => expect(problem()).toHaveTextContent('That code is from the old key.'))
    expect(screen.getByLabelText('The code of the new entry')).toHaveValue('')
    type('The code of the new entry', '777888')
    post.mockImplementationOnce(() => ok({}))
    press('Use the new key')
    expect(await screen.findByRole('status')).toHaveTextContent('The new key is in use.')
    expect(post).toHaveBeenLastCalledWith(`${API}/confirm`, { code: '777888' })
    press('Done')
    expect(button('Make a new key')).toBeInTheDocument()
  })

  it('asks for no code while 2FA is off, as the server does not', async () => {
    state.two_factor = false
    await open()
    press('Make a new key')
    await screen.findByLabelText('Your SUDARSHAN password')
    expect(screen.queryByLabelText('The code your app shows now')).toBeNull()
    type('Your SUDARSHAN password', 'pw')
    expect(button('Make a new key')).toBeEnabled()
  })

  it('goes on where it was when the phone closed the page meanwhile', async () => {
    state.waiting = true
    await open()
    expect(await screen.findByText(/it waits for its first code/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Copy the key' })).toBeNull()
    post.mockImplementationOnce(() => ok({}))
    press('Keep the old key')
    await waitFor(() => expect(button('Make a new key')).toBeInTheDocument())
    expect(post).toHaveBeenLastCalledWith(`${API}/drop`, {})
  })

  it('says so when no answer comes, and keeps what was typed but the code', async () => {
    await open()
    get.mockImplementationOnce(() => Promise.reject(new Error('Network Error')))
    press('Make a new key')
    await waitFor(() => expect(problem()).toHaveTextContent(NO_ANSWER))
    press('Make a new key')
    await screen.findByLabelText('Your SUDARSHAN password')
    type('Your SUDARSHAN password', 'pw')
    type('The code your app shows now', '123456')
    post.mockImplementationOnce(() => Promise.reject(new Error('timeout')))
    press('Make a new key')
    await waitFor(() => expect(problem()).toHaveTextContent(NO_ANSWER))
    expect(screen.getByLabelText('Your SUDARSHAN password')).toHaveValue('pw')
    expect(screen.getByLabelText('The code your app shows now')).toHaveValue('')
  })

  it('never takes an answer without a success in it for one', async () => {
    get.mockImplementation(() => Promise.resolve({ data: '<!doctype html>' }))
    await open()
    press('Make a new key')
    await waitFor(() => expect(problem()).toHaveTextContent(NO_ANSWER))
    press('Get the key')
    type('Your SUDARSHAN password', 'pw')
    const said = { data: { status: 'error', message: 'Try again later.' } }
    post.mockImplementationOnce(() => Promise.resolve(said))
    press('Get the key')
    await waitFor(() => expect(problem()).toHaveTextContent('Try again later.'))
    expect(screen.queryByRole('button', { name: 'Copy the key' })).toBeNull()
  })

  it('offers the app’s link on an Android phone only', async () => {
    phone('Mozilla/5.0 (Windows NT 10.0) Chrome/143')
    await made()
    expect(screen.queryByRole('link')).toBeNull()
    expect(button('Copy the key')).toBeInTheDocument()
  })
})
