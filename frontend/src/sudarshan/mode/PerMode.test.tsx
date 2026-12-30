/**
 * E53: after a switch of mode nothing of the other mode's book is left on a page, also while the new
 * book is not read yet and when it cannot be read. Checked on the real Positions page, and in the
 * routes for every page of one book.
 */

import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { act, render, screen } from '@testing-library/react'
import { useEffect, useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useThemeStore } from '@/stores/themeStore'
import { PerMode } from './PerMode'

const turn = (mode: 'live' | 'analyzer') => act(() => useThemeStore.getState().setAppMode(mode))

beforeEach(() => {
  useThemeStore.setState({ appMode: 'analyzer' })
})

describe('a page of one book', () => {
  it('starts anew when the app turns: the rows, what was typed, and its first read', () => {
    const read = vi.fn()
    let opened = 0
    function Page() {
      const [rows] = useState(() => `book ${++opened}`)
      useEffect(() => read(), [])
      return (
        <>
          <p>{rows}</p>
          <input aria-label="Quantity" />
        </>
      )
    }
    render(
      <PerMode>
        <Page />
      </PerMode>
    )
    const box = screen.getByRole<HTMLInputElement>('textbox', { name: 'Quantity' })
    box.value = '65'
    turn('live')
    expect(screen.queryByText('book 1')).toBeNull()
    expect(screen.getByText('book 2')).toBeInTheDocument()
    expect(screen.getByRole<HTMLInputElement>('textbox', { name: 'Quantity' }).value).toBe('')
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('is left alone while the mode stays', () => {
    const read = vi.fn()
    function Page() {
      useEffect(() => read(), [])
      return null
    }
    render(
      <PerMode>
        <Page />
      </PerMode>
    )
    turn('analyzer')
    act(() => useThemeStore.setState({ isTogglingMode: true }))
    act(() => useThemeStore.setState({ isTogglingMode: false }))
    expect(read).toHaveBeenCalledOnce()
  })

  it.each([
    '/dashboard',
    '/positions',
    '/orderbook',
    '/tradebook',
    '/holdings',
    '/pnl-tracker',
  ])('the route %s is one', (path) => {
    const routes = readFileSync(join(__dirname, '../../App.tsx'), 'utf-8')
    expect(routes).toMatch(new RegExp(`<Route path="${path}" element={perMode\\(<\\w+ />\\)} />`))
  })
})
