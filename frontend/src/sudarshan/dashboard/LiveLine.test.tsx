import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { feedWords, LiveLine } from './LiveLine'

const NOW = 1_760_000_000_000

describe('LiveLine', () => {
  it('says "Real-time" while ticks arrive, never "Live"', () => {
    render(<LiveLine line={{ kind: 'live' }} now={NOW} />)
    expect(screen.getByText('Real-time')).toBeInTheDocument()
    expect(screen.queryByText(/\blive\b/i)).toBeNull()
  })

  it('says "Delayed" with the age of the figures while a quote request fills in', () => {
    const { container } = render(
      <LiveLine line={{ kind: 'polling', at: NOW - 3_000, stale: false }} now={NOW} />
    )
    expect(container).toHaveTextContent('Delayed · updated 3s ago')
    expect(container.querySelector('[data-feed]')?.getAttribute('data-feed')).toBe('polling')
  })

  it('says "Stale" when the fallback has stopped answering in market hours', () => {
    const { container } = render(
      <LiveLine line={{ kind: 'polling', at: NOW - 25_000, stale: true }} now={NOW} />
    )
    expect(container).toHaveTextContent('Stale · updated 25s ago')
    expect(container.querySelector('[data-feed]')?.getAttribute('data-feed')).toBe('stale')
  })

  it('draws nothing where nothing is held: there is no price to wait for', () => {
    const { container } = render(<LiveLine line={{ kind: 'idle' }} now={NOW} />)
    expect(container).toBeEmptyDOMElement()
  })

  it("calls an index's value after the cash close its closing value, with the time it came (v0.25.0)", () => {
    // 15:44:49 in India on Mon 14 Dec 2026.
    const at = Date.UTC(2026, 11, 14, 10, 14, 49)
    const { container } = render(<LiveLine line={{ kind: 'closed', closingAt: at }} now={at} />)
    expect(container).toHaveTextContent('Closing value · 15:44')
    expect(container.querySelector('[data-feed]')?.getAttribute('data-feed')).toBe('closing')
    expect(container.querySelector('svg')).not.toBeNull()
    expect(container).not.toHaveTextContent(/Real-time|Market closed/)
  })

  it('says the pre-open and when the market opens, as the market chip does (v0.25.0)', () => {
    // 09:05 in India, the open at 09:15.
    const now = Date.UTC(2026, 11, 14, 3, 35)
    const open = Date.UTC(2026, 11, 14, 3, 45)
    const { container } = render(
      <LiveLine line={{ kind: 'closed', preOpenUntil: open }} now={now} />
    )
    expect(container).toHaveTextContent('Pre-open · opens 09:15')
    expect(container.querySelector('[data-feed]')?.getAttribute('data-feed')).toBe('pre-open')
    expect(container.querySelector('svg')).not.toBeNull()
    expect(container).not.toHaveTextContent(/Market closed|Real-time/)
  })

  it('keeps the words it already had', () => {
    expect(feedWords({ kind: 'closed' }, NOW)).toBe('Market closed')
    expect(feedWords({ kind: 'waiting' }, NOW)).toBe('Waiting for prices')
    expect(feedWords({ kind: 'delayed', at: NOW - 4_000, stale: false }, NOW)).toBe(
      'Updated 4s ago'
    )
    expect(feedWords({ kind: 'delayed', at: NOW - 40_000, stale: true }, NOW)).toBe(
      'Stale · updated 40s ago'
    )
    expect(feedWords({ kind: 'connecting', at: null, stale: false, again: false }, NOW)).toBe(
      'Connecting'
    )
    expect(feedWords({ kind: 'connecting', at: NOW - 6_000, stale: false, again: true }, NOW)).toBe(
      'Reconnecting · updated 6s ago'
    )
  })
})
