import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { manualClock } from '@/test/frames'
import {
  LATE_TAP_MS,
  RELEASE_MS,
  STUCK_MS,
  touchedAt,
  useChangedAt,
  useFrozen,
  usePressLock,
} from './press'

interface Taken {
  button: string
  strike: number
  at: number
  changedAt: number | null
}

/** A screen of two buttons that name the strike, as the quick-order bar does. */
function Bar({ strike, tapped }: { strike: number; tapped: (taken: Taken) => void }) {
  const press = usePressLock()
  const shown = useFrozen(strike, press.down)
  const changed = useChangedAt(String(shown))
  const button = (name: string) => (
    <button
      type="button"
      data-button={name}
      onPointerDown={() => press.land(name, shown)}
      onClick={() => {
        const taken = press.take(name, shown)
        tapped({ button: name, strike: taken.value, at: taken.at, changedAt: changed.at() })
      }}
    >
      {name} {shown}
    </button>
  )
  return (
    <div data-testid="screen" onPointerDownCapture={press.onPointerDownCapture}>
      {button('ce')}
      {button('pe')}
      <button type="button" onClick={() => changed.mine(String(strike + 50))}>
        mine
      </button>
    </div>
  )
}

const T0 = Date.UTC(2026, 10, 16, 5, 12, 5)
let tapped: Taken[]
const show = (strike: number) => <Bar strike={strike} tapped={(taken) => tapped.push(taken)} />
const ce = () => document.querySelector('[data-button="ce"]') as HTMLElement
const pe = () => document.querySelector('[data-button="pe"]') as HTMLElement
const wait = (ms: number) => act(() => vi.advanceTimersByTime(ms))

beforeEach(() => {
  manualClock()
  vi.setSystemTime(T0)
  tapped = []
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

describe('the strike under a finger', () => {
  it('is the one that was on the button when the finger went down', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce())
    view.rerender(show(25_950)) // the index has moved: the ATM is another strike
    expect(ce()).toHaveTextContent('ce 25900')
    expect(pe()).toHaveTextContent('pe 25900')
    view.rerender(show(26_000))
    fireEvent.pointerUp(ce())
    fireEvent.click(ce())
    expect(tapped.map((each) => each.strike)).toEqual([25_900])
    expect(ce()).toHaveTextContent('ce 25900')
    wait(RELEASE_MS)
    expect(ce()).toHaveTextContent('ce 26000')
  })

  it('is still that one when a busy phone brings the tap after the label has moved on', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce())
    view.rerender(show(25_950))
    fireEvent.pointerUp(ce())
    wait(RELEASE_MS)
    expect(ce()).toHaveTextContent('ce 25950')
    wait(300)
    fireEvent.click(ce())
    expect(tapped).toEqual([{ button: 'ce', strike: 25_900, at: T0, changedAt: T0 + RELEASE_MS }])
  })

  it('is not kept for a key pressed long after a finger that made no tap', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce())
    fireEvent.pointerUp(document.body)
    view.rerender(show(25_950))
    wait(LATE_TAP_MS + 1)
    fireEvent.click(ce())
    expect(tapped.map((each) => each.strike)).toEqual([25_950])
  })

  it('changes on the other buttons only once the finger has gone too', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(pe())
    view.rerender(show(25_950))
    expect(ce()).toHaveTextContent('ce 25900')
    fireEvent.pointerUp(pe())
    wait(RELEASE_MS - 1)
    expect(ce()).toHaveTextContent('ce 25900')
    wait(1)
    expect(ce()).toHaveTextContent('ce 25950')
  })

  it('moves freely with no finger down', () => {
    const view = render(show(25_900))
    view.rerender(show(25_950))
    expect(ce()).toHaveTextContent('ce 25950')
  })
})

describe('a finger that presses nothing', () => {
  it('was taken for a scroll: the next key press sends what is drawn, not what it landed on', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce())
    fireEvent.pointerCancel(ce())
    view.rerender(show(25_950))
    wait(RELEASE_MS)
    fireEvent.click(ce()) // Enter on the button: a click with no finger
    expect(tapped.map((each) => each.strike)).toEqual([25_950])
  })

  it('landed on one button and was lifted over another', () => {
    render(show(25_900))
    fireEvent.pointerDown(ce())
    fireEvent.pointerUp(pe())
    fireEvent.click(pe())
    expect(tapped).toHaveLength(1)
    expect(tapped[0]).toMatchObject({ button: 'pe', strike: 25_900, at: T0 })
  })

  it('never told the page it had gone: the screen lets go by itself', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce())
    view.rerender(show(25_950))
    wait(STUCK_MS - 1)
    expect(ce()).toHaveTextContent('ce 25900')
    wait(1)
    expect(ce()).toHaveTextContent('ce 25950')
  })

  it('was down when the page was put away', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce())
    view.rerender(show(25_950))
    fireEvent.blur(window)
    wait(RELEASE_MS)
    expect(ce()).toHaveTextContent('ce 25950')
  })
})

describe('two thumbs', () => {
  it('each send what their own button held, and the screen stands until both have gone', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce(), { pointerId: 1 })
    view.rerender(show(25_950))
    wait(100)
    fireEvent.pointerDown(pe(), { pointerId: 2 })
    fireEvent.pointerUp(ce(), { pointerId: 1 })
    fireEvent.click(ce())
    wait(RELEASE_MS + 200)
    expect(pe()).toHaveTextContent('pe 25900') // the other thumb is still down
    fireEvent.pointerUp(pe(), { pointerId: 2 })
    fireEvent.click(pe())
    wait(RELEASE_MS)
    expect(pe()).toHaveTextContent('pe 25950')
    expect(tapped).toMatchObject([
      { button: 'ce', strike: 25_900, at: T0 },
      { button: 'pe', strike: 25_900, at: T0 + 100 },
    ])
  })

  it('one of them scrolling takes nothing from the other', () => {
    const view = render(show(25_900))
    fireEvent.pointerDown(ce(), { pointerId: 1 })
    fireEvent.pointerDown(document.body, { pointerId: 2 })
    fireEvent.pointerCancel(document.body, { pointerId: 2 })
    view.rerender(show(25_950))
    wait(200)
    fireEvent.pointerUp(ce(), { pointerId: 1 })
    fireEvent.click(ce())
    expect(tapped.map((each) => each.strike)).toEqual([25_900])
  })
})

describe('what the trader changes himself', () => {
  function Own({ value, own }: { value: number; own: string }) {
    const press = usePressLock()
    return (
      <div data-testid="own" onPointerDownCapture={press.onPointerDownCapture}>
        {useFrozen(value, press.down, own)}
      </div>
    )
  }

  it('is drawn at once, though a finger is still down', () => {
    const view = render(<Own value={1} own="ce" />)
    const shown = screen.getByTestId('own')
    fireEvent.pointerDown(shown)
    view.rerender(<Own value={2} own="ce" />)
    expect(shown).toHaveTextContent('1')
    view.rerender(<Own value={3} own="pe" />)
    expect(shown).toHaveTextContent('3')
    view.rerender(<Own value={4} own="pe" />)
    expect(shown).toHaveTextContent('3')
  })
})

describe('when a button last changed by itself', () => {
  const press = () => {
    fireEvent.pointerDown(ce())
    fireEvent.pointerUp(ce())
    fireEvent.click(ce())
    wait(RELEASE_MS)
    return tapped[tapped.length - 1]
  }

  it('is when it was first drawn, then when the index moved it', () => {
    const view = render(show(25_900))
    wait(5_000)
    expect(press()).toMatchObject({ at: T0 + 5_000, changedAt: T0 })
    wait(2_000)
    const movedAt = Date.now()
    view.rerender(show(25_950))
    wait(120)
    expect(press()).toMatchObject({ at: movedAt + 120, changedAt: movedAt })
  })

  it('is not a change the trader made with a tap of his own', () => {
    const view = render(show(25_900))
    wait(5_000)
    fireEvent.click(screen.getByText('mine'))
    view.rerender(show(25_950))
    wait(50)
    expect(press().changedAt).toBeNull()
  })

  it('is one the market made, though a tap had asked for another', () => {
    const view = render(show(25_900))
    wait(5_000)
    fireEvent.click(screen.getByText('mine'))
    const movedAt = Date.now()
    view.rerender(show(26_100))
    expect(press().changedAt).toBe(movedAt)
  })
})

describe('review v0.26.0: a press is timed by the touch, not by when the page handled it', () => {
  it('is when the finger touched the glass, on a phone that handles it late', () => {
    const now = Date.now()
    // Stamped by the clock, as older browsers and the tests do.
    expect(touchedAt({ timeStamp: now - 450 })).toBe(now - 450)
    // Stamped from the page's start, as browsers do now.
    const since = vi.spyOn(performance, 'now').mockReturnValue(90_000)
    expect(touchedAt({ timeStamp: 89_550 })).toBe(now - 450)
    since.mockRestore()
  })

  it('is now for a key, and for a stamp that makes no sense', () => {
    const now = Date.now()
    expect(touchedAt()).toBe(now)
    expect(touchedAt({})).toBe(now)
    expect(touchedAt({ timeStamp: 0 })).toBe(now)
    expect(touchedAt({ timeStamp: now + 5_000 })).toBe(now) // from the future
    expect(touchedAt({ timeStamp: now - STUCK_MS - 1 })).toBe(now) // older than any finger
  })
})
