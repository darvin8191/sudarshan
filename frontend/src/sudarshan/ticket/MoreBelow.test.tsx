/**
 * E47: the ticket's line that names a price box standing below what shows. jsdom lays nothing out,
 * so a stand-in observer says where each box is; `e2e/sd-ticket.spec.ts` and `sd-positions.spec.ts`
 * measure the real ticket on a phone's sizes.
 */
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useRef } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MoreBelow, type TicketBox } from './MoreBelow'

const TRIGGER = { id: 'trigger', name: 'Trigger price' }
const PRICE = { id: 'price', name: 'Price' }

let tell: IntersectionObserverCallback = () => undefined
let watched: Element[] = []
const disconnect = vi.fn()

class Observer {
  constructor(callback: IntersectionObserverCallback) {
    tell = callback
  }
  observe(element: Element) {
    watched.push(element)
  }
  disconnect = disconnect
}

/** Where the boxes stand, top and bottom, in a part of the ticket that shows down to 400. */
function at(places: Record<string, [number, number]>) {
  act(() =>
    tell(
      Object.entries(places).map(
        ([id, [top, bottom]]) =>
          ({
            target: document.getElementById(id),
            boundingClientRect: { top, bottom },
            rootBounds: { top: 50, bottom: 400 },
          }) as unknown as IntersectionObserverEntry
      ),
      {} as IntersectionObserver
    )
  )
}

function Ticket({ boxes }: { boxes: TicketBox[] }) {
  const body = useRef<HTMLDivElement>(null)
  return (
    <div ref={body}>
      {boxes.map((box) => (
        <input key={box.id} id={box.id} aria-label={box.name} />
      ))}
      <MoreBelow body={body} boxes={boxes} />
    </div>
  )
}

beforeEach(() => {
  watched = []
  disconnect.mockReset()
  vi.stubGlobal('IntersectionObserver', Observer)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('a price box below what the ticket shows', () => {
  it('is named, the trigger before the price, until it is in sight', () => {
    render(<Ticket boxes={[TRIGGER, PRICE]} />)
    expect(watched.map((each) => each.id)).toEqual(['trigger', 'price'])
    expect(screen.queryByTestId('ticket-more-below')).toBeNull()
    at({ trigger: [410, 458], price: [480, 528] })
    expect(screen.getByRole('button', { name: 'Trigger price is below' })).toBeInTheDocument()
    at({ trigger: [300, 348], price: [385, 433] })
    expect(screen.getByRole('button', { name: 'Price is below' })).toBeInTheDocument()
    at({ price: [340, 388] })
    expect(screen.queryByTestId('ticket-more-below')).toBeNull()
  })

  it('is not named while half of it or more shows, nor once it is scrolled past', () => {
    render(<Ticket boxes={[PRICE]} />)
    at({ price: [370, 418] })
    expect(screen.queryByTestId('ticket-more-below')).toBeNull()
    at({ price: [-60, -12] })
    expect(screen.queryByTestId('ticket-more-below')).toBeNull()
  })

  it('comes up with a tap', () => {
    render(<Ticket boxes={[PRICE]} />)
    const into = vi.fn()
    ;(document.getElementById('price') as HTMLElement).scrollIntoView = into
    at({ price: [410, 458] })
    fireEvent.click(screen.getByRole('button', { name: 'Price is below' }))
    expect(into).toHaveBeenCalledWith({ block: 'center' })
  })

  it('watches the boxes of the price type now picked, and none for a market order', () => {
    const { rerender } = render(<Ticket boxes={[PRICE]} />)
    at({ price: [410, 458] })
    rerender(<Ticket boxes={[]} />)
    expect(disconnect).toHaveBeenCalledTimes(1)
    expect(screen.queryByTestId('ticket-more-below')).toBeNull()
    watched = []
    rerender(<Ticket boxes={[TRIGGER, PRICE]} />)
    expect(watched.map((each) => each.id)).toEqual(['trigger', 'price'])
  })

  it('says nothing where the browser cannot tell', () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    render(<Ticket boxes={[PRICE]} />)
    expect(watched).toEqual([])
    expect(screen.queryByTestId('ticket-more-below')).toBeNull()
  })
})
