import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setTextSize } from '@/sudarshan/displaySize'
import { PickBar } from './PickBar'
import type { Pick } from './payoff'

const TWO: Pick[] = [
  { exchange: 'NFO', symbol: 'NIFTY17NOV2625900CE', side: 1, lots: 1 },
  { exchange: 'NFO', symbol: 'NIFTY17NOV2626000CE', side: -1, lots: 2 },
]

/** The narrow screen theme.css pairs with Larger text: under 360 px, read against 16 px. */
const NARROW_QUERY = '(width < 22.5rem)'

/** The screen's width as the bar asks it: under 360 px, or not. */
function screenWidth(narrow: boolean) {
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: narrow && query === NARROW_QUERY,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }) as unknown as MediaQueryList
  )
}

function show(picks: Pick[] = TWO) {
  const onChange = vi.fn()
  const onCombine = vi.fn()
  render(
    <MemoryRouter>
      <PickBar picks={picks} lotOf={() => 65} onChange={onChange} onCombine={onCombine} />
    </MemoryRouter>
  )
  return { onChange, onCombine }
}

const bar = () => document.querySelector('[data-picked-bar]') as HTMLElement
/** The chips' list, drawn or folded away. */
const chips = () => bar().querySelector('ul[aria-label="Picked legs"]') as HTMLElement

afterEach(() => {
  setTextSize('normal')
  vi.restoreAllMocks()
})

describe('the picked bar folds below 360 px with Larger text (v0.24.0 phone review L6)', () => {
  it('folds to one line there: the count, then Chart, Payoff and Clear, and no chip', () => {
    screenWidth(true)
    setTextSize('large')
    show()
    const count = screen.getByRole('button', { name: '2 legs picked' })
    expect(count).toHaveAttribute('aria-expanded', 'false')
    expect(count).toHaveAttribute('aria-controls', chips().id)
    expect(chips()).not.toBeVisible()
    expect(bar()).toHaveAttribute('data-folded', 'true')
    // One line, in this order; Chart says "Chart" and is named "Chart together".
    const line = count.parentElement as HTMLElement
    expect([...line.children].map((each) => each.textContent)).toEqual([
      '2 legs picked',
      'Chart together',
      'Payoff',
      'Clear',
    ])
    const chart = within(line).getByRole('button', { name: 'Chart together' })
    expect(chart.querySelector('.sr-only')).toHaveTextContent('together')
    // The line comes before the chips, so the count stays where it was tapped.
    expect(line.compareDocumentPosition(chips()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('a tap on the count shows the chips under the line, and another folds them away', () => {
    screenWidth(true)
    setTextSize('large')
    show()
    const count = screen.getByRole('button', { name: '2 legs picked' })
    fireEvent.click(count)
    expect(count).toHaveAttribute('aria-expanded', 'true')
    expect(chips()).toBeVisible()
    expect(bar()).not.toHaveAttribute('data-folded')
    expect(
      within(chips())
        .getAllByRole('button')
        .map((each) => each.textContent)
    ).toEqual(['Buy 1 x 25,900 CE, change side or lots', 'Sell 2 x 26,000 CE, change side or lots'])
    fireEvent.click(count)
    expect(count).toHaveAttribute('aria-expanded', 'false')
    expect(chips()).not.toBeVisible()
  })

  it('folded, its actions do what they always do', () => {
    screenWidth(true)
    setTextSize('large')
    const { onChange, onCombine } = show()
    fireEvent.click(screen.getByRole('button', { name: 'Chart together' }))
    expect(onCombine).toHaveBeenCalledWith([
      { exchange: 'NFO', symbol: 'NIFTY17NOV2625900CE', side: 1, ratio: 1 },
      { exchange: 'NFO', symbol: 'NIFTY17NOV2626000CE', side: -1, ratio: 2 },
    ])
    expect(screen.getByRole('link', { name: 'Payoff' })).toHaveAttribute(
      'href',
      '/options?view=payoff&legs=NFO%3ANIFTY17NOV2625900CE*1%2CNFO%3ANIFTY17NOV2626000CE*-2'
    )
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(onChange).toHaveBeenCalledWith([])
  })

  it('one leg reads "1 leg", with Payoff and Clear and no Chart', () => {
    screenWidth(true)
    setTextSize('large')
    show(TWO.slice(0, 1))
    expect(screen.getByRole('button', { name: '1 leg picked' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Chart together' })).toBeNull()
    expect(screen.getByRole('link', { name: 'Payoff' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Clear' })).toBeInTheDocument()
  })

  for (const [name, narrow, large] of [
    ['360 px or wider with Larger text', false, true],
    ['under 360 px with the usual text', true, false],
    ['360 px or wider with the usual text', false, false],
  ] as const)
    it(`${name}: the bar is drawn whole, as before, with no count`, () => {
      screenWidth(narrow)
      if (large) setTextSize('large')
      show()
      expect(screen.queryByRole('button', { name: /legs? picked/ })).toBeNull()
      expect(bar()).not.toHaveAttribute('data-folded')
      expect(chips()).toBeVisible()
      // The chips first, then Chart together, Payoff and Clear.
      expect(
        [
          ...bar().querySelectorAll('[data-pick-chip], :scope > div > button, :scope > div > a'),
        ].map((each) => each.textContent)
      ).toEqual([
        'Buy 1 x 25,900 CE, change side or lots',
        'Sell 2 x 26,000 CE, change side or lots',
        'Chart together',
        'Payoff',
        'Clear',
      ])
    })
})
