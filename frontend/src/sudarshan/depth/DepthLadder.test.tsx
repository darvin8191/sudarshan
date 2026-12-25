import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type Book, hasDeepBook, type Levels, ladderOf, leanWords, sentLevels } from './book'
import { DEEP_WAIT_MS, DepthLadder } from './DepthLadder'

/** A book as the proxy sends it: `real` levels with orders, padded with empty ones to `length`. */
const book = (length: 5 | 30, real = length): Book => {
  const side = (best: number, step: number, quantity: number) =>
    Array.from({ length }, (_, i) =>
      i < real ? { price: best + i * step, quantity: quantity + i * 10 } : { price: 0, quantity: 0 }
    )
  return { bids: side(100, -0.05, 100), asks: side(100.05, 0.05, 50) }
}

const show = (props: Partial<Parameters<typeof DepthLadder>[0]> = {}) => {
  const all = {
    book: book(5),
    exchange: 'NFO',
    decimals: 2,
    grey: false,
    current: true,
    levels: 5 as Levels,
    granted: null,
    onLevels: vi.fn(),
    empty: 'Waiting for market depth.',
    ...props,
  }
  const view = render(<DepthLadder {...all} />)
  return {
    onLevels: all.onLevels,
    now: (next: typeof props) => view.rerender(<DepthLadder {...all} {...next} />),
  }
}
const rows = () => within(screen.getByRole('table')).getAllByRole('row').slice(1)
const total = () => document.querySelector('[data-depth-total]')?.textContent

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('the book', () => {
  it('knows the markets Upstox sends 30 levels of', () => {
    expect(['NSE', 'NFO', 'BSE', 'BFO', 'MCX', 'CDS'].filter(hasDeepBook)).toEqual(['NSE', 'NFO'])
  })

  it('tells what Upstox is sending from the length of a side, also with three orders in it', () => {
    expect([sentLevels(book(5)), sentLevels(book(30)), sentLevels(book(30, 3 as 5))]).toEqual([
      5, 30, 30,
    ])
  })

  it('draws down to the last order, never fewer than five rows, and adds up what it draws', () => {
    expect(ladderOf(book(30, 3 as 5), 30).rows).toHaveLength(5)
    expect(ladderOf(book(30, 12 as 5), 30).rows).toHaveLength(12)
    expect(ladderOf(book(30), 5)).toMatchObject({ bid: 600, ask: 350, most: 140 })
  })

  it('says which side is larger in words', () => {
    expect(leanWords(600, 350, 5)).toBe('More is bid in these 5 levels: 1.7 times what is offered.')
    expect(leanWords(100, 200, 30)).toBe('More is offered in these 30 levels: 2 times what is bid.')
    expect(leanWords(100, 1_234_540, 30)).toContain(': 12,345 times what is bid.')
    expect(leanWords(102, 100, 5)).toBe('About as much is bid as offered in these 5 levels.')
    expect(leanWords(650, 0, 5)).toBe('Only bids in these 5 levels: nothing is offered.')
    expect(leanWords(0, 650, 5)).toBe('Only offers in these 5 levels: nothing is bid.')
    expect(leanWords(0, 0, 5)).toBe('Nothing is bid or offered in these 5 levels.')
  })
})

describe('the ladder', () => {
  it('shows five levels with the total and the larger side, and bars that say nothing alone', () => {
    show()
    expect(rows()).toHaveLength(5)
    expect(rows()[0]).toHaveTextContent('100100.00100.0550')
    expect(total()).toBe(
      'Bid 600Offered 350More is bid in these 5 levels: 1.7 times what is offered.'
    )
    const [bidQuantity] = within(rows()[4]).getAllByRole('cell')
    expect(bidQuantity.getAttribute('style')).toContain('100.0%') // 140, the largest of them all
  })

  it('offers 30 levels on NSE and NFO only', () => {
    const { onLevels, now } = show()
    fireEvent.click(screen.getByRole('button', { name: '30 levels', pressed: false }))
    expect(onLevels).toHaveBeenCalledWith(30)
    now({ exchange: 'BFO' })
    expect(screen.queryByRole('button')).toBeNull()
    expect(rows()).toHaveLength(5)
  })

  it('draws 30 as soon as they come', () => {
    const { now } = show({ levels: 30 })
    expect(screen.getByRole('status')).toHaveTextContent('Asking Upstox for 30 levels.')
    expect(rows()).toHaveLength(5) // what there is, meanwhile
    now({ levels: 30, book: book(30) })
    expect(screen.queryByRole('status')).toBeNull()
    expect(rows()).toHaveLength(30)
    expect(total()).toContain('in these 30 levels')
    now({ levels: 5, book: book(30) }) // back to five before the feed is
    expect(rows()).toHaveLength(5)
    expect(total()).toContain('in these 5 levels')
  })

  it('says so at once when the server answers five', () => {
    const { now } = show({ levels: 30 })
    now({ levels: 30, granted: 5 })
    expect(screen.getByRole('status')).toHaveTextContent('Upstox is sending 5 levels.')
    expect(rows()).toHaveLength(5)
  })

  it('says nothing of what Upstox sends without a frame since 30 were asked for', () => {
    const old = book(5)
    const { now } = show({ book: old })
    fireEvent.click(screen.getByRole('button', { name: '30 levels' }))
    now({ book: old, levels: 30, granted: 30 })
    act(() => vi.advanceTimersByTime(DEEP_WAIT_MS * 10)) // a quiet contract
    expect(screen.getByRole('status')).toHaveTextContent('Asking Upstox for 30 levels.')
    now({ book: book(5), levels: 30, granted: 30 }) // and then one, of five
    act(() => vi.advanceTimersByTime(DEEP_WAIT_MS))
    expect(screen.getByRole('status')).toHaveTextContent('Upstox is sending 5 levels.')
  })

  it('says neither while prices are not current, and waits afresh once they are', () => {
    const { now } = show({ levels: 30, grey: true, current: false })
    act(() => vi.advanceTimersByTime(DEEP_WAIT_MS * 2))
    expect(screen.queryByRole('status')).toBeNull()
    now({ levels: 30, grey: true, current: false, granted: 5 })
    expect(screen.queryByRole('status')).toBeNull()
    now({ grey: false, current: true })
    expect(screen.getByRole('status')).toHaveTextContent('Asking Upstox for 30 levels.')
  })

  it('says so when Upstox keeps sending five, and draws them', () => {
    const { now } = show({ levels: 30, granted: 30 })
    act(() => vi.advanceTimersByTime(DEEP_WAIT_MS - 1))
    now({ levels: 30, book: book(5) }) // a tick does not start the wait again
    expect(screen.getByRole('status')).toHaveTextContent('Asking Upstox for 30 levels.')
    act(() => vi.advanceTimersByTime(1))
    expect(screen.getByRole('status')).toHaveTextContent('Upstox is sending 5 levels.')
    expect(rows()).toHaveLength(5)
    now({ levels: 30, book: book(30) }) // a place came free
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('is grey, with no bars, while it is not current, and says why there is none', () => {
    const { now } = show({ grey: true })
    expect(screen.getByRole('table')).toHaveAttribute('data-stale', 'true')
    expect(within(rows()[0]).getAllByRole('cell')[0]).not.toHaveAttribute('style')
    now({ book: null })
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.getByText('Waiting for market depth.')).toBeVisible()
  })
})
