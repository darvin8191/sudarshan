/**
 * The positions as the Chain tab marks them (N15.4): each open product's signed quantity by
 * contract, and the read's own rule: the payoff re-reads every 45 s while a market is open, the
 * chain does not (no timer of its own; it reads on opening, after order events, a reconnect and
 * a return).
 */
import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import type { Position } from '@/types/trading'

const sync = vi.hoisted(() => ({ calls: [] as unknown[] }))
vi.mock('@/sudarshan/books/useBookSync', async (original) => ({
  ...(await original<typeof import('@/sudarshan/books/useBookSync')>()),
  useBookSync: (_read: unknown, options: unknown) => {
    sync.calls.push(options)
    return async () => {}
  },
}))
vi.mock('@/api/trading', () => ({
  tradingApi: { getPositions: vi.fn(async () => ({ status: 'success', data: [] })) },
}))

import { heldMarks, useHeldRows } from './useHeldRows'

const row = (symbol: string, quantity: number | string, product = 'NRML', exchange = 'NFO') =>
  ({
    symbol,
    exchange,
    product,
    quantity,
    average_price: 100,
    ltp: 0,
    pnl: 0,
    pnlpercent: 0,
  }) as unknown as Position

describe('heldMarks', () => {
  it('marks each open contract with its signed quantity, by its EXCHANGE:SYMBOL', () => {
    const marks = heldMarks([
      row('NIFTY17NOV2625900CE', 65),
      row('NIFTY17NOV2626000CE', -65),
      row('nifty17nov2625800pe', '130', 'MIS', 'nfo'),
    ])
    expect([...marks]).toEqual([
      ['NFO:NIFTY17NOV2625900CE', [{ quantity: 65, product: 'NRML' }]],
      ['NFO:NIFTY17NOV2626000CE', [{ quantity: -65, product: 'NRML' }]],
      ['NFO:NIFTY17NOV2625800PE', [{ quantity: 130, product: 'MIS' }]],
    ])
  })

  it('keeps each product apart, in name order, and adds rows of one product together', () => {
    const marks = heldMarks([
      row('NIFTY17NOV2625900CE', 65, 'NRML'),
      row('NIFTY17NOV2625900CE', -65, 'MIS'),
      row('NIFTY17NOV2625900CE', 65, 'NRML'),
    ])
    expect(marks.get('NFO:NIFTY17NOV2625900CE')).toEqual([
      { quantity: -65, product: 'MIS' },
      { quantity: 130, product: 'NRML' },
    ])
  })

  it('leaves out what is not held: a closed row, rows that net to nothing, a quantity that is not whole', () => {
    const marks = heldMarks([
      row('A', 0),
      row('B', 65, 'MIS'),
      row('B', -65, 'MIS'),
      row('C', 'NaN'),
      row('D', 32.5),
      row('E', ''),
    ])
    expect([...marks]).toEqual([])
    expect([...heldMarks(null)]).toEqual([])
  })
})

describe('useHeldRows', () => {
  it('lets the payoff re-read every 45 s, and the chain read without a timer', () => {
    sync.calls = []
    renderHook(() => useHeldRows({ apiKey: 'k', enabled: true, marketOpen: () => true }))
    renderHook(() =>
      useHeldRows({ apiKey: 'k', enabled: true, marketOpen: () => true, resync: false })
    )
    const [payoff, chain] = sync.calls as Array<Record<string, unknown>>
    expect(payoff).not.toHaveProperty('resyncMs')
    expect(chain).toHaveProperty('resyncMs', null)
    expect(chain).toHaveProperty('enabled', true)
  })

  // v0.25.0 held review F1: switched off and on again (a sheet closed and opened again), it kept
  // the first opening's rows, so the sheet said nothing while its own read was on its way.
  it('forgets its rows when switched off, and drops the answer of a read made before', async () => {
    const positions = vi.mocked(tradingApi.getPositions)
    const answers: Array<(value: unknown) => void> = []
    const slow = () =>
      positions.mockReturnValueOnce(
        new Promise((resolve) => {
          answers.push(resolve)
        }) as ReturnType<typeof tradingApi.getPositions>
      )
    const held = (quantity: number) => ({ status: 'success', data: [row('A', quantity)] })
    positions.mockResolvedValueOnce(held(65) as Awaited<ReturnType<typeof tradingApi.getPositions>>)
    const { result, rerender } = renderHook(
      ({ enabled }) => useHeldRows({ apiKey: 'k', enabled, marketOpen: () => true, resync: false }),
      { initialProps: { enabled: true } }
    )
    await waitFor(() => expect(result.current.rows).toHaveLength(1))

    rerender({ enabled: false })
    expect(result.current.rows).toBeNull()
    expect(result.current.failed).toBe(false)

    // Opened again, closed while its read is on its way, and opened once more.
    slow()
    rerender({ enabled: true })
    expect(result.current.rows).toBeNull()
    rerender({ enabled: false })
    slow()
    rerender({ enabled: true })
    // The earlier opening's read answers late: it is not this opening's.
    await act(async () => answers[0](held(130)))
    expect(result.current.rows).toBeNull()
    await act(async () => answers[1](held(-65)))
    expect(result.current.rows?.map((each) => each.quantity)).toEqual([-65])
  })

  it('opened again after a failed read says it is reading, not that the read failed', async () => {
    const positions = vi.mocked(tradingApi.getPositions)
    positions.mockRejectedValueOnce(new Error('no answer'))
    const { result, rerender } = renderHook(
      ({ enabled }) => useHeldRows({ apiKey: 'k', enabled, marketOpen: () => true, resync: false }),
      { initialProps: { enabled: true } }
    )
    await waitFor(() => expect(result.current.failed).toBe(true))
    rerender({ enabled: false })
    positions.mockReturnValueOnce(new Promise(() => {}))
    rerender({ enabled: true })
    expect(result.current).toMatchObject({ rows: null, failed: false })
  })
})
