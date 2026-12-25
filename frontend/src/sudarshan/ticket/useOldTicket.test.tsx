import { act, renderHook } from '@testing-library/react'
import { createElement, type ReactNode, StrictMode } from 'react'
import { type InitialEntry, MemoryRouter, useLocation, useNavigate } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { type Sheet, useSheets } from '@/sudarshan/options/sheets'
import type { OrderRequest } from '@/sudarshan/watchlist/SymbolSheet'
import { useOverlay } from '@/sudarshan/watchlist/useOverlay'
import { useOldTicket } from './useOldTicket'

/** What a tap decided: Intraday, from a book with nothing held. */
const ORDER = {
  item: { symbol: 'NIFTY29DEC2625900CE', exchange: 'NFO' },
  action: 'SELL',
  contract: { lotSize: 65, tickSize: 0.05 },
  product: 'MIS',
} as unknown as OrderRequest

function at<T>(use: () => T, path: string, entries: InitialEntry[] = ['/dashboard', path]) {
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(
      StrictMode,
      null,
      createElement(MemoryRouter, { initialEntries: entries }, children)
    )
  const { result } = renderHook(
    () => ({ page: use(), location: useLocation(), navigate: useNavigate() }),
    { wrapper }
  )
  return {
    page: () => result.current.page,
    where: () => result.current.location.pathname + result.current.location.search,
    state: () => result.current.location.state,
    /** The browser's Back (-1) and Forward (1). */
    go: (by: number) => act(() => result.current.navigate(by)),
    act: (run: (page: T) => void) => act(() => run(result.current.page)),
  }
}

describe('a ticket opens only from a tap, never from Forward or Back (F3 of the v0.25.0 review)', () => {
  it('the option pages: Forward onto a closed ticket shows nothing and lands back on the page', () => {
    const sheets = at(() => useSheets(), '/options/NFO/NIFTY')
    sheets.act((page) => page.open({ sheet: 'ticket', order: ORDER }))
    expect(sheets.page().sheet).toEqual({ sheet: 'ticket', order: ORDER })
    sheets.go(-1)
    expect(sheets.page().sheet).toBeNull()
    sheets.go(1)
    expect(sheets.page().sheet).toBeNull()
    expect(sheets.state()).toBeNull()
    // Again, and again: the entry is left each time it is landed on.
    sheets.go(1)
    expect(sheets.page().sheet).toBeNull()
    expect(sheets.state()).toBeNull()
    // The page is where it was: one Back leaves it, and a tap opens a ticket as before.
    sheets.act((page) => page.open({ sheet: 'ticket', order: ORDER }))
    expect(sheets.page().sheet).toEqual({ sheet: 'ticket', order: ORDER })
    sheets.act((page) => page.close())
    expect(sheets.page().sheet).toBeNull()
    sheets.go(-1)
    expect(sheets.where()).toBe('/dashboard')
  })

  it('a payoff leg’s ticket the same, and a sheet that holds no order still comes back', () => {
    const sheets = at(() => useSheets(), '/options/NFO/NIFTY')
    sheets.act((page) => page.open({ sheet: 'payoffLeg', key: 'NFO:NIFTY29DEC2625900CE' }))
    sheets.go(-1)
    sheets.go(1)
    expect(sheets.page().sheet).toBeNull()
    expect(sheets.state()).toBeNull()
    const strike: Sheet = { sheet: 'strike', strike: 25_900, side: 'ce' }
    sheets.act((page) => page.open(strike))
    sheets.go(-1)
    sheets.go(1)
    expect(sheets.page().sheet).toEqual(strike)
  })

  it('the Watchlist: Forward onto a closed ticket leaves the list, and the row’s sheet still comes back', () => {
    const list = at(() => useOverlay(), '/watchlist')
    list.act((page) => page.open({ kind: 'item', itemId: 7 }))
    list.act((page) => page.swap({ kind: 'order', order: ORDER }))
    expect(list.page().overlay).toEqual({ kind: 'order', order: ORDER })
    list.act((page) => page.close())
    expect(list.page().overlay).toBeNull()
    list.go(1)
    expect(list.page().overlay).toBeNull()
    expect(list.where()).toBe('/watchlist')
    list.go(1)
    expect(list.where()).toBe('/watchlist')
    list.act((page) => page.open({ kind: 'item', itemId: 7 }))
    list.go(-1)
    list.go(1)
    expect(list.page().overlay).toEqual({ kind: 'item', itemId: 7 })
  })

  it('goes back once for each arrival, and never for a ticket a tap opened', () => {
    const close = vi.fn()
    const chart = at(() => {
      const location = useLocation()
      const navigate = useNavigate()
      const ticket = (location.state as { ticket?: boolean } | null)?.ticket === true
      const tap = () => navigate(location.pathname, { state: { ticket: true } })
      return { old: useOldTicket(ticket, close), tap }
    }, '/chart/NSE/SBIN')
    chart.act((page) => page.tap())
    expect(chart.state()).toEqual({ ticket: true })
    expect(chart.page().old).toBe(false)
    expect(close).not.toHaveBeenCalled()
    chart.go(-1)
    expect(close).not.toHaveBeenCalled()
    // This page's way out is a fake that goes nowhere: the entry stays, not drawn, asked for once.
    chart.go(1)
    expect(chart.page().old).toBe(true)
    expect(close).toHaveBeenCalledTimes(1)
    chart.go(-1)
    expect(chart.page().old).toBe(false)
    chart.go(1)
    expect(chart.page().old).toBe(true)
    expect(close).toHaveBeenCalledTimes(2)
  })
})
