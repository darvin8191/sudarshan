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
const MADE = '28 Dec 16.40'
const USED = {
  key: KEY,
  link: `otpauth://totp/SUDARSHAN:x?secret=${KEY}`,
  qr: 'aGVsbG8=',
  made: '',
}
const DATA = { ...USED, made: MADE }
const ok = (data: object) => Promise.resolve({ data: { status: 'success', data } })
const refused = (message: string, kind?: string) =>
  Promise.reject({ response: { data: { status: 'error', message, kind } } })

const button = (name: string) => screen.getByRole('button', { name })
const press = (name: string) => fireEvent.click(button(name))
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
const problem = () => screen.getByRole('alert')
const phone = (agent: string) => vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(agent)

let state = { two_factor: true, waiting: false, made: '' }
const write = vi.fn(async (_text: string) => {})

beforeEach(() => {
  state = { two_factor: true, waiting: false, made: '' }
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
    post.mockImplementationOnce(() => ok(USED))
    press('Get the key')
    await screen.findByRole('button', { name: 'Copy the key' })
    expect(post).toHaveBeenLastCalledWith(`${API}/show`, { password: 'wrong' })
    // A picture of this screen gives nothing away.
    expect(document.body.textContent).not.toContain(KEY)
    expect(screen.queryByAltText('QR code of the key')).toBeNull()
    press('Copy the key')
    expect(write).toHaveBeenCalledWith(KEY)
    expect(screen.getByText(/Name it SUDARSHAN; the type is Time based/)).toBeInTheDocument()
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
    expect(screen.getByText(/Name it SUDARSHAN 28 Dec 16\.40; the type/)).toBeInTheDocument()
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
    post.mockImplementationOnce(() => ok({ made: MADE }))
    press('Use the new key')
    const done = await screen.findByRole('status')
    expect(done).toHaveTextContent('The new key is in use. Delete the old entry')
    expect(done).toHaveTextContent(`The one to keep has ${MADE} in its name.`)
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

  it('checks at any time whether an entry is the one in use, and changes nothing (E33)', async () => {
    await open()
    press('Check an entry')
    const label = 'The code of an entry in your app'
    expect(button('Check it')).toBeDisabled()
    type(label, '11 11 11')
    const wrong = 'That code is not from the key in use. Type the code of another SUDARSHAN entry.'
    post.mockImplementationOnce(() => refused(wrong))
    press('Check it')
    await waitFor(() => expect(problem()).toHaveTextContent(wrong))
    expect(post).toHaveBeenLastCalledWith(`${API}/check`, { code: '111111' })
    expect(screen.getByLabelText(label)).toHaveValue('')
    type(label, '222222')
    const right = 'That code is from the key in use: keep this entry in your authenticator app.'
    post.mockImplementationOnce(() => ok({ words: right }))
    press('Check it')
    expect(await screen.findByRole('status')).toHaveTextContent(right)
    press('Done')
    expect(button('Check an entry')).toBeEnabled() // on the page again, for the next time
    press('Check an entry')
    press('Close')
    expect(button('Get the key')).toBeEnabled()
    expect(post).toHaveBeenCalledTimes(2)
  })

  it('says that the new key is in use when "Keep the old key" comes too late for it', async () => {
    await made()
    type('The code of the new entry', '777888')
    post.mockImplementationOnce(() => Promise.reject(new Error('Network Error')))
    press('Use the new key') // it reached the server, and its answer never came
    await waitFor(() => expect(problem()).toHaveTextContent(NO_ANSWER))
    const words = 'The new key is in use already. Keep the entry with 28 Dec 16.40 in its name.'
    post.mockImplementationOnce(() => refused(words, 'in_use'))
    press('Keep the old key')
    expect(await screen.findByRole('status')).toHaveTextContent(words)
    expect(screen.queryByRole('button', { name: 'Keep the old key' })).toBeNull()
  })

  it('once no new key waits, checks which entry is right and offers no old key to keep', async () => {
    await made()
    type('The code of the new entry', '777888')
    post.mockImplementationOnce(() => refused('That code is not from the key.', 'nothing_waits'))
    press('Use the new key')
    await waitFor(() => expect(problem()).toHaveTextContent('That code is not from the key.'))
    for (const name of ['Use the new key', 'Keep the old key', 'Copy the key'])
      expect(screen.queryByRole('button', { name })).toBeNull()
    type('The code of an entry in your app', '123456')
    post.mockImplementationOnce(() => refused('Keep this entry.', 'in_use'))
    press('Check it')
    expect(await screen.findByRole('status')).toHaveTextContent('Keep this entry.')
    expect(post).toHaveBeenLastCalledWith(`${API}/confirm`, { code: '123456' })
  })

  it('leaves by Close without asking the server once no new key waits', async () => {
    await made()
    post.mockImplementationOnce(() => refused('No new key waits here any more.', 'nothing_waits'))
    press('Keep the old key')
    await waitFor(() => expect(problem()).toHaveTextContent('No new key waits here any more.'))
    const asked = post.mock.calls.length
    press('Close')
    expect(button('Make a new key')).toBeInTheDocument()
    expect(post).toHaveBeenCalledTimes(asked)
  })

  it('goes on where it was when the phone closed the page meanwhile', async () => {
    Object.assign(state, { waiting: true, made: MADE })
    await open()
    expect(await screen.findByText(/it waits for its first code/)).toHaveTextContent(MADE)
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
