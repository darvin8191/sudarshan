/**
 * SUDARSHAN M4.18: nothing of a chart is sent for devices while none can sign in to read it, and
 * nothing is lost when device sign-in is turned on again.
 */
import { renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ChartSyncAnswer, ChartSyncSummary } from '@/api/chartSync'
import { ChartSyncStore } from '@/lib/trading/chartSyncStore'
import { compareEverythingNextTime, useDeviceSyncAccount } from './deviceSync'

const ask = vi.hoisted(() => vi.fn())
vi.mock('@/api/chartSync', () => ({ getChartSyncSummary: ask }))

const said = (on: boolean | undefined): ChartSyncAnswer<ChartSyncSummary> => ({
  ok: true,
  data: {
    store_id: '7f3a9c01b2d4e6f8',
    revision: 4,
    saved_at: null,
    writer_id: null,
    devices_reading: false,
    ...(on === undefined ? {} : { device_sign_in: on }),
    pruned_contexts: {},
  },
})
const kept = () => new ChartSyncStore('owner', { indexedDB: null })

beforeEach(() => {
  localStorage.clear()
  ask.mockReset()
})
afterEach(() => localStorage.clear())

describe('whose charts are kept for devices', () => {
  it('nobody’s until the server has said that a device can sign in', async () => {
    let answer: (value: ChartSyncAnswer<ChartSyncSummary>) => void = () => {}
    ask.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const { result } = renderHook(() => useDeviceSyncAccount('owner'))
    expect(result.current).toBeNull()
    answer(said(true))
    await waitFor(() => expect(result.current).toBe('owner'))
    expect(ask).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['device sign-in is off', said(false)],
    ['the server does not say (an older one)', said(undefined)],
    ['the server could not answer', { ok: false as const, status: 500 }],
  ])('nobody’s when %s', async (_why, answer) => {
    ask.mockResolvedValue(answer)
    const { result } = renderHook(() => useDeviceSyncAccount('owner'))
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1))
    await Promise.resolve()
    expect(result.current).toBeNull()
  })

  it('does not ask before anybody is signed in', () => {
    renderHook(() => useDeviceSyncAccount(null))
    expect(ask).not.toHaveBeenCalled()
  })

  it('never carries one account’s answer to the next', async () => {
    ask.mockResolvedValueOnce(said(true)).mockReturnValue(new Promise(() => {}))
    const { result, rerender } = renderHook(({ who }) => useDeviceSyncAccount(who), {
      initialProps: { who: 'owner' },
    })
    await waitFor(() => expect(result.current).toBe('owner'))
    rerender({ who: 'someone-else' })
    expect(result.current).toBeNull()
  })
})

describe('what changed while it was off', () => {
  it('is found when it is on again: everything is compared with what was last sent', async () => {
    kept().setAck({ store_id: '7f3a9c01b2d4e6f8', revision: 4 })
    ask.mockResolvedValue(said(false))
    renderHook(() => useDeviceSyncAccount('owner'))
    await waitFor(() =>
      expect(kept().pending()).toEqual({
        store_id: '7f3a9c01b2d4e6f8',
        revision: 4,
        keys: 'all',
      })
    )
  })

  it('leaves no note in a browser that never saved here: its first save sends everything', () => {
    compareEverythingNextTime('owner')
    expect(kept().pending()).toBeNull()
    expect(localStorage.length).toBe(0)
  })
})
