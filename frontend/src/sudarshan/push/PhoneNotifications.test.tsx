/**
 * The Phone notifications page (D13), answered with the real bridge's recorded answers and a fake
 * browser: off on the server with what to do, blocked in Chrome or Android with how to allow it,
 * on only when the server has this phone, a test that says whether it arrived, the switches, what
 * the lock screen shows, and Remove, asked first.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'

const request = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { request } }))

import { FakePhone, NOW, recorded } from '@/test/fakePhone'
import PhoneNotifications, { ARRIVE_MS } from './PhoneNotifications'
import type { Snapshot } from './types'
import { EXAMPLE, HIDDEN_LINE, NO_PHONES, NOTHING_ON, SPAM_TITLE } from './words'

type Name = Parameters<typeof recorded>[0]
let phone: FakePhone
/** What each op answers next: a recorded answer, by name; a refusal is thrown as axios throws it. */
let answers: Record<string, Array<Name | object>>

const reply = (named: Name | object) => {
  const body = (typeof named === 'string' ? recorded(named) : named) as { status: string }
  if (body.status === 'success') return { data: body }
  throw { isAxiosError: true, response: { status: 400, data: body } }
}

beforeEach(() => {
  localStorage.clear()
  answers = { state: ['empty'] }
  request.mockReset()
  request.mockImplementation(async ({ url }: { url: string }) => {
    const op = url.replace('/sudarshan/push/api/', '')
    const waiting = answers[op]
    if (!waiting?.length) throw new Error(`the test answers no ${op}`)
    return reply(waiting.length > 1 ? (waiting.shift() as Name) : waiting[0])
  })
})
afterEach(() => {
  vi.useRealTimers()
  phone?.remove()
})

const show = () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <PhoneNotifications />
    </QueryClientProvider>
  )
}
const sent = (path: string) =>
  request.mock.calls.map(([call]) => call).filter((call) => call.url.endsWith(path))
const button = (name: string | RegExp) => screen.findByRole('button', { name })
const kind = (name: string) => screen.findByRole('switch', { name })
const here = async (state: string) =>
  waitFor(() => expect(document.querySelector(`[data-here="${state}"]`)).not.toBeNull())

describe('off on the server', () => {
  it('says so, that Telegram stays, and the steps to switch it on', async () => {
    phone = new FakePhone()
    answers.state = ['off']
    show()
    expect(
      await screen.findByText('Phone notifications are switched off on the server.')
    ).toBeVisible()
    expect(
      screen.getByText(/Telegram stays exactly as it is, and it stays the sure channel/)
    ).toBeVisible()
    const steps = screen.getAllByRole('listitem').map((item) => item.textContent)
    expect(steps).toHaveLength(3)
    expect(steps[0]).toContain('SUDARSHAN_PUSH=on')
    expect(screen.queryByRole('switch')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Turn on' })).toBeNull()
  })

  it('gives another reason as it is, without steps that would not help', async () => {
    phone = new FakePhone()
    const why = 'The key that signs your phone notifications cannot be read, so they are off.'
    answers.state = [{ status: 'success', enabled: false, data: null, message: why }]
    show()
    expect(await screen.findByText(why)).toBeVisible()
    expect(screen.queryByRole('listitem')).toBeNull()
  })

  it('says it when the service does not answer, and tries again when asked', async () => {
    phone = new FakePhone()
    answers.state = ['not_answering', 'empty']
    show()
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /is not answering\. Telegram is not affected\./
    )
    fireEvent.click(await button('Try again'))
    expect(await button('Turn on')).toBeEnabled()
  })
})

describe('blocked', () => {
  it('names the two places that block, asks for nothing, and looks again', async () => {
    phone = new FakePhone({ permission: 'denied' })
    show()
    await here('blocked')
    expect(screen.getByText(/Blocked\. Chrome or Android does not let this app/)).toBeVisible()
    expect(screen.getByRole('heading', { name: 'In Chrome' })).toBeVisible()
    expect(screen.getByText(/icon at the left end of the address bar/)).toBeVisible()
    expect(screen.getByText(/Settings, then Apps, then Chrome, then Notifications/)).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Turn on' })).toBeNull()
    expect(phone.asked).not.toHaveBeenCalled()
    phone.permission = 'default'
    fireEvent.click(await button('Check again'))
    await here('off')
  })

  it('sees the change by itself when the owner comes back from the settings', async () => {
    phone = new FakePhone({ permission: 'denied' })
    show()
    await here('blocked')
    phone.permission = 'granted'
    act(() => void document.dispatchEvent(new Event('visibilitychange')))
    await here('off')
  })

  it('shows it when the owner says no to Chrome, and keeps nothing', async () => {
    phone = new FakePhone({ answer: 'denied' })
    show()
    fireEvent.click(await button('Turn on'))
    await here('blocked')
    expect(sent('/devices')).toEqual([])
  })

  it('says what to do when Chrome got no answer', async () => {
    phone = new FakePhone({ answer: 'default' })
    show()
    fireEvent.click(await button('Turn on'))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Tap Turn on and choose Allow\./)
    await here('off')
  })

  it('says so in a browser that cannot show any', async () => {
    phone = new FakePhone()
    phone.remove()
    show()
    await here('unsupported')
    expect(screen.getByText(/not in a private \(Incognito\) tab/)).toBeVisible()
    expect(await kind('Market alerts')).toBeVisible() // the switches still work for his phones
  })
})

describe('on this phone', () => {
  it('is on once the server has it, with every kind still off and said so', async () => {
    phone = new FakePhone()
    answers.devices = ['added']
    show()
    fireEvent.click(await button('Turn on'))
    await here('on')
    expect(phone.asked).toHaveBeenCalledOnce()
    expect(screen.getByText(NOTHING_ON)).toBeVisible()
    expect(screen.getByText('Pixel 9 · Chrome (this one)')).toBeVisible()
    const switches = screen.getAllByRole('switch')
    expect(switches).toHaveLength(7)
    for (const each of switches) {
      const wanted = each.getAttribute('aria-label') === 'Hide details' ? 'true' : 'false'
      expect(each).toHaveAttribute('aria-checked', wanted)
    }
  })

  it('stays off and says why when the server refuses it', async () => {
    phone = new FakePhone({ permission: 'granted' })
    answers.devices = ['too_many']
    show()
    fireEvent.click(await button('Turn on'))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Five phones are in the list already.'
    )
    await here('off')
    expect(phone.held).toBeNull()
  })

  it('goes off here when the owner turns it off', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    answers.state = ['kinds_on']
    answers['devices/remove'] = ['empty']
    show()
    fireEvent.click(await button('Turn off'))
    await here('off')
    expect(sent('/devices/remove')[0].data).toEqual({
      mark: recorded('added').data.phones[0].mark,
    })
    expect(phone.held).toBeNull()
  })

  // v0.29.3: on 29 Dec Chrome folded two of the app's messages under "Possible spam (2)".
  it('says the way out when Chrome calls a message possible spam, while on and on a phone only', async () => {
    const agent = vi.spyOn(navigator, 'userAgent', 'get')
    agent.mockReturnValue(
      'Mozilla/5.0 (Linux; Android 16; Pixel 9) Chrome/148 Mobile Safari/537.36'
    )
    phone = new FakePhone({ permission: 'granted' })
    answers.devices = ['added']
    const view = show()
    await here('off')
    expect(screen.queryByRole('heading', { name: SPAM_TITLE })).toBeNull()
    fireEvent.click(await button('Turn on'))
    await here('on')
    expect(screen.getByRole('heading', { name: SPAM_TITLE })).toBeVisible()
    expect(screen.getByText(/tap Show notifications/)).toBeVisible()
    expect(screen.getByText(/Then tap Always allow/)).toBeVisible()
    expect(screen.getByText(/Unsubscribe turns these notifications off/)).toBeVisible()
    view.unmount()
    agent.mockReturnValue('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/148 Safari/537.36')
    answers.state = ['added']
    show()
    await here('on')
    expect(screen.queryByRole('heading', { name: SPAM_TITLE })).toBeNull()
    agent.mockRestore()
  })

  it('says beside the phone when its messages do not arrive', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    answers.state = ['two_phones']
    show()
    await here('on')
    expect(
      screen.getAllByText(/The last 3 messages could not be delivered to this phone\./)
    ).toHaveLength(2)
  })
})

describe('a test', () => {
  const ready = async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    answers.state = ['kinds_on']
    answers.test = ['tested']
    show()
    await here('on')
  }

  it('says it was sent, then that it showed, and when', async () => {
    await ready()
    fireEvent.click(await button('Send a test'))
    expect(await screen.findByText(/^Sent at 10:15:00\./)).toBeVisible()
    act(() => phone.say({ type: 'sd-phone-test', at: Date.UTC(2099, 0, 1, 4, 45, 2) }))
    expect(await screen.findByText(/The test showed here at 10:15:02\./)).toBeVisible()
    expect(screen.queryByText(/^Sent at/)).toBeNull()
  })

  it('knows a test that showed before the server had answered', async () => {
    await ready()
    let answer: (value: unknown) => void = () => undefined
    request.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          answer = resolve
        })
    )
    fireEvent.click(await button('Send a test'))
    act(() => phone.say({ type: 'sd-phone-test', at: Date.now() + 1 }))
    await act(async () => answer({ data: recorded('tested') }))
    expect(await screen.findByText(/The test showed here at/)).toBeVisible()
  })

  it('says what may hold it back when it does not show', async () => {
    await ready()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    fireEvent.click(screen.getByRole('button', { name: 'Send a test' }))
    await act(async () => void (await vi.advanceTimersByTimeAsync(10)))
    expect(screen.queryByText(/It has not shown here yet/)).toBeNull()
    await act(async () => void (await vi.advanceTimersByTimeAsync(ARRIVE_MS)))
    expect(screen.getByText(/It has not shown here yet/)).toBeVisible()
    expect(screen.getByText(/open Battery and choose Unrestricted/)).toBeVisible()
  })

  it('gives the reason of a test that was not sent, and goes off when the phone has ended', async () => {
    await ready()
    answers.test = ['test_failed']
    fireEvent.click(await button('Send a test'))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      "Not sent: Google's notification service is having trouble; try again later."
    )
    answers.test = ['test_gone']
    answers.state = ['after_gone']
    fireEvent.click(await button('Send a test'))
    expect(await screen.findByText(/This phone's notifications have ended/)).toBeVisible()
    await here('off')
  })
})

describe('the switches', () => {
  it('sends one change with the version it saw, and shows what the server then holds', async () => {
    phone = new FakePhone()
    answers.settings = ['kinds_on']
    show()
    fireEvent.click(await kind('Fills and rejections'))
    await waitFor(async () =>
      expect(await kind('Fills and rejections')).toHaveAttribute('aria-checked', 'true')
    )
    expect(sent('/settings')[0].data).toEqual({ version: 1, kinds: { orders: true } })
    expect(await kind('Server and login')).toHaveAttribute('aria-checked', 'true')
    expect(screen.queryByText(NOTHING_ON)).toBeNull()
  })

  it('says so when they were changed on another screen, and shows them as they are now', async () => {
    phone = new FakePhone()
    answers.settings = ['conflict']
    answers.state = ['empty', 'kinds_on']
    show()
    fireEvent.click(await kind('Screener results'))
    expect(await screen.findByRole('alert')).toHaveTextContent(/changed on another screen/)
    expect(await kind('Market alerts')).toHaveAttribute('aria-checked', 'true')
    expect(await kind('Screener results')).toHaveAttribute('aria-checked', 'false')
  })

  it('hides details from the start and shows what a fill looks like either way', async () => {
    phone = new FakePhone()
    answers.settings = ['details_shown']
    show()
    expect(await screen.findByText(HIDDEN_LINE)).toBeVisible()
    expect(screen.queryByText(EXAMPLE.line)).toBeNull()
    // what he watches is hidden too, and the page says how such a message then reads
    expect(
      screen.getByText(
        /A market alert and a screener result show only "Market alert" or "Screener"/
      )
    ).toBeVisible()
    fireEvent.click(await kind('Hide details'))
    expect(await screen.findByText(EXAMPLE.line)).toBeVisible()
    expect(sent('/settings')[0].data).toEqual({ version: 1, hide: false })
  })

  it('says when a kind is on and no phone is there to get it', async () => {
    phone = new FakePhone()
    const none = recorded('kinds_on') as { data: Snapshot }
    answers.state = [{ ...none, data: { ...none.data, phones: [] } }]
    show()
    expect(await screen.findByText(NO_PHONES)).toBeVisible()
  })
})

describe('Remove', () => {
  it('is asked first, ignores the tail of a double tap, and takes out that phone only', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    answers.state = ['two_phones']
    answers['devices/remove'] = ['after_gone']
    show()
    await here('on')
    OPEN_GUARD.ms = 500
    vi.useFakeTimers({ now: NOW, toFake: ['Date'] }) // the guard's clock, moved by the test
    fireEvent.click(await button('Remove Android phone · Chrome'))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Remove Android phone · Chrome?')).toBeVisible()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    expect(sent('/devices/remove')).toEqual([])
    vi.setSystemTime(NOW + 501)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(sent('/devices/remove')).toHaveLength(1))
    const [, other] = recorded('two_phones').data.phones
    expect(sent('/devices/remove')[0].data).toEqual({ mark: other.mark })
    expect(phone.held).not.toBeNull()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('beside this phone also drops its own subscription', async () => {
    phone = new FakePhone({ permission: 'granted', held: 1 })
    answers.state = ['added']
    answers['devices/remove'] = ['empty']
    show()
    await here('on')
    fireEvent.click(await button('Remove Pixel 9 · Chrome'))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await here('off')
    expect(phone.held).toBeNull()
  })
})

it('shows times in India and never a phone address or a key', async () => {
  phone = new FakePhone({ permission: 'granted', held: 1 })
  answers.state = ['two_phones']
  vi.useFakeTimers({ now: NOW + 60_000, toFake: ['Date'] })
  const { container } = show()
  await here('on')
  expect(screen.getByText(/^Added 10:15 · last message 10:15$/)).toBeVisible()
  expect(screen.getByText(/^Added 10:25 · no message yet$/)).toBeVisible()
  expect(container.innerHTML).not.toMatch(/googleapis|SYNTH|P256DH/)
  expect(container.innerHTML).not.toContain(recorded('empty').data.key)
})
