import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { rowSignature } from './ChainRow'
import { type ChainContext, ChainTab } from './ChainTab'
import { chainOf, NOW } from './fixtures'
import { type ChainModel, chainModel } from './model'
import { around } from './window'

function modelOf(edit?: (chain: ReturnType<typeof chainOf>) => void): ChainModel {
  const chain = chainOf()
  edit?.(chain)
  const strikes = chain.strikes.map((each) => each.strike)
  return chainModel({
    snapshot: chain,
    lines: new Map(),
    followed: new Set(around(strikes, 25_900, 20)),
    now: NOW + 1000,
  })
}

/** What the bar over the rows says (N15.3): NIFTY at 25,912.35, up 0.42%, real-time. */
const CONTEXT: ChainContext = {
  underlying: 'NIFTY',
  expiry: '2026-11-17',
  spot: { ltp: 25_912.35, change: 108.45, changePct: 0.42 },
  line: { kind: 'live' },
  now: NOW,
}

function show(model = modelOf(), props: Partial<Parameters<typeof ChainTab>[0]> = {}) {
  const onOpen = vi.fn()
  const view = render(
    <MemoryRouter>
      <ChainTab
        model={model}
        chainKey="NFO:NIFTY:2026-11-17"
        context={CONTEXT}
        directions={new Map()}
        dim={false}
        onOpen={onOpen}
        {...props}
      />
    </MemoryRouter>
  )
  return { ...view, onOpen }
}

const bar = () => document.querySelector('[data-chain-bar]') as HTMLElement

const rows = () => [...document.querySelectorAll<HTMLElement>('[data-strike]')]
const row = (strike: number) => document.querySelector(`[data-strike="${strike}"]`) as HTMLElement

vi.setConfig({ testTimeout: 30_000 })

describe("the Chain tab's bar (N15.3)", () => {
  it('heads the rows with the spot, its change by sign and arrow, the expiry, the state and the sides', () => {
    show()
    expect(bar()).toHaveTextContent('NIFTY 25,912.35')
    expect(bar()).toHaveTextContent('+0.42%')
    expect(bar().querySelector('[data-direction="up"]')).not.toBeNull()
    expect(bar().querySelector('[data-chain-expiry]')).toHaveTextContent('Expiry 17 Nov · 1d')
    expect(within(bar()).getByText('Real-time')).toBeInTheDocument()
    const heads = bar().querySelector('p[aria-hidden="true"]') as HTMLElement
    expect([...heads.children].map((each) => each.textContent)).toEqual(['CALL', 'STRIKE', 'PUT'])
    // It sticks, and before the rows: the heading of the list, wherever the list stands.
    expect(bar().className).toContain('sticky')
    expect(
      bar().compareDocumentPosition(row(25_900)) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  it('stands below the picked legs, never between them and the rows', () => {
    show(modelOf(), {
      onCombine: vi.fn(),
      picks: 'NFO:NIFTY17NOV2625900CE*1,NFO:NIFTY17NOV2626000CE*1',
      onPicks: vi.fn(),
    })
    const picked = document.querySelector('[data-picked-bar]') as HTMLElement
    expect(picked.compareDocumentPosition(bar()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(
      bar().compareDocumentPosition(row(25_900)) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  it('says when the figures are not current, greys the spot and its change, and never says Real-time', () => {
    show(modelOf(), {
      dim: true,
      context: {
        ...CONTEXT,
        spot: { ltp: 25_912.35, change: -20.5, changePct: -0.08 },
        line: { kind: 'delayed', at: NOW - 120_000, stale: true },
      },
    })
    expect(bar()).toHaveTextContent('Stale · updated 2m ago')
    expect(within(bar()).queryByText('Real-time')).toBeNull()
    expect((bar().querySelector('[data-chain-spot]') as HTMLElement).className).toContain(
      'var(--stale)'
    )
    const change = within(bar()).getByText('−0.08%')
    expect(change.className).toContain('var(--stale)')
    expect(change.className).not.toContain('var(--down)')
    expect(change.querySelector('[data-direction="down"]')).not.toBeNull()
  })

  it('says no price yet in words where the spot has none', () => {
    show(modelOf(), {
      context: { ...CONTEXT, spot: { ltp: null, change: null, changePct: null } },
    })
    expect(bar().querySelector('[data-chain-spot]')).toHaveTextContent('not available')
    expect(bar().querySelector('[data-direction]')).toBeNull()
  })
})

describe('the Chain tab', () => {
  it('draws ten strikes either side of the money, then the window, then the far strikes with their time', () => {
    show()
    expect(rows().map((each) => Number(each.dataset.strike))).toEqual(
      Array.from({ length: 21 }, (_, i) => 25_400 + i * 50)
    )
    fireEvent.click(screen.getByText('Show more strikes'))
    expect(rows()).toHaveLength(41)
    expect(document.querySelectorAll('[data-wing]')).toHaveLength(0)
    fireEvent.click(screen.getByText('Show 20 far strikes (not real-time)'))
    expect(rows()).toHaveLength(61)
    expect(document.querySelectorAll('[data-wing]')).toHaveLength(20)
    expect(screen.getByText('Far strikes are as of 10:42:05 · not real-time')).toBeInTheDocument()
    expect(within(row(24_500)).getByText('not real-time')).toBeInTheDocument()
    expect(screen.queryByText(/^Show /)).toBeNull()
  }, 20_000)

  it('marks the at-the-money row with the word and the side in the money with words, not colour alone', () => {
    show()
    expect(within(row(25_900)).getByText('ATM')).toBeInTheDocument()
    expect(row(25_900)).toHaveAttribute('data-atm', 'true')
    expect(rows().filter((each) => each.dataset.atm)).toHaveLength(1)
    const itmCall = within(row(25_800)).getByRole('button', { name: /25,800 call, in the money/ })
    expect(itmCall).toHaveAttribute('data-itm', 'true')
    expect(within(row(25_800)).getByRole('button', { name: /25,800 put/ })).not.toHaveAttribute(
      'data-itm'
    )
    expect(
      within(row(26_000)).getByRole('button', { name: /26,000 put, in the money/ })
    ).toBeInTheDocument()
  })

  it('shows the change with its sign and arrow in the Price view, and the IV in the middle', () => {
    show()
    const call = within(row(25_900)).getByRole('button', { name: /25,900 call/ })
    expect(call.textContent).toMatch(/\+4\.00 · \+\d+\.\d%/)
    expect(call.querySelector('[data-direction="up"]')).not.toBeNull()
    const put = within(row(25_900)).getByRole('button', { name: /25,900 put/ })
    expect(put.textContent).toMatch(/−3\.00 · −\d+\.\d%/)
    expect(put.querySelector('[data-direction="down"]')).not.toBeNull()
    expect(row(25_900).textContent).toMatch(/IV \d+\.\d/)
  })

  it('shows open interest in lakh, its change with a sign, the build-up words and the strike’s PCR in the OI view', () => {
    show()
    fireEvent.click(screen.getByRole('button', { name: 'OI' }))
    expect(screen.getByRole('button', { name: 'OI' })).toHaveAttribute('aria-pressed', 'true')
    const call = within(row(25_900)).getByRole('button', { name: /25,900 call/ })
    expect(call.textContent).toMatch(/open interest\d+(\.\d L|,\d{3})/)
    expect(call.textContent).toContain('+1,300')
    expect(call.textContent).toContain('Long build-up')
    expect(call.querySelector('[data-oi-bar]')).not.toBeNull()
    const put = within(row(25_900)).getByRole('button', { name: /25,900 put/ })
    expect(put.textContent).toContain('−975')
    expect(put.textContent).toContain('Long unwinding')
    expect(row(25_900).textContent).toMatch(/PCR \d\.\d\d/)
  })

  it('shows delta and theta in the Greeks view, and a dash where there is nothing to work out', () => {
    show(
      modelOf((chain) => {
        const at = chain.strikes.find((each) => each.strike === 25_950)
        if (at?.ce) Object.assign(at.ce, { ltp: 0, bid: 0, ask: 0 })
      })
    )
    fireEvent.click(screen.getByRole('button', { name: 'Greeks' }))
    const call = within(row(25_900)).getByRole('button', { name: /25,900 call/ })
    expect(call.textContent).toMatch(/delta 0\.\d\d · Θtheta −\d/)
    const empty = within(row(25_950)).getByRole('button', { name: /25,950 call/ })
    expect(within(empty).getAllByText('not available').length).toBeGreaterThanOrEqual(2)
  })

  it('says a side is not listed where the chain has only the other', () => {
    show(
      modelOf((chain) => {
        delete chain.strikes.find((each) => each.strike === 25_850)?.pe
      })
    )
    expect(within(row(25_850)).getByText('25,850 put is not listed')).toBeInTheDocument()
    expect(within(row(25_850)).getAllByRole('button')).toHaveLength(1)
  })

  it('opens the strike sheet on the side tapped', () => {
    const { onOpen } = show()
    fireEvent.click(within(row(25_950)).getByRole('button', { name: /25,950 put/ }))
    expect(onOpen).toHaveBeenCalledWith(25_950, 'pe')
    fireEvent.click(within(row(25_900)).getByRole('button', { name: /25,900 call/ }))
    expect(onOpen).toHaveBeenLastCalledWith(25_900, 'ce')
  })

  it('keeps one meaning for an arrow: the premium carries none, the day’s change carries its own (review L2)', () => {
    const model = modelOf()
    const key = model.rows.find((each) => each.strike === 25_900)?.ce?.key ?? ''
    // The last tick was down; whatever the day's change says, the premium shows no arrow of its own.
    show(model, { directions: new Map([[key, 'down']]) })
    const price = row(25_900).querySelector('[data-leg="CE"] [data-tick]') as HTMLElement
    expect(price).toHaveAttribute('data-tick', 'down')
    expect(price.querySelector('[data-direction]')).toBeNull()
    expect(price.className).toContain('--text-primary')
    expect(price.className).not.toMatch(/--(up|down)\)/)
    // Every arrow left in the cell sits in the line that states the change it stands for.
    const cell = row(25_900).querySelector('[data-leg="CE"]') as HTMLElement
    for (const arrow of cell.querySelectorAll('[data-direction]'))
      expect(arrow.parentElement?.textContent ?? '').toMatch(/[+\u2212-]/)
    expect(document.querySelector('[class*="animate-"]')).toBeNull()
  })

  it('greys every figure when the feed is not current: no up or down ink for an old move', () => {
    show(modelOf(), { dim: true })
    expect(document.querySelector('[class*="--up)"], [class*="--down)"]')).toBeNull()
  })

  it('does not move the list when the money walks: the rows drawn are the chain’s first', () => {
    const { rerender } = show()
    const walked = { ...modelOf(), atm: 26_300 }
    rerender(
      <MemoryRouter>
        <ChainTab
          model={walked}
          chainKey="NFO:NIFTY:2026-11-17"
          context={CONTEXT}
          directions={new Map()}
          dim={false}
          onOpen={() => {}}
        />
      </MemoryRouter>
    )
    expect(Number(rows()[0].dataset.strike)).toBe(25_400)
    rerender(
      <MemoryRouter>
        <ChainTab
          model={walked}
          chainKey="NFO:NIFTY:2026-11-24"
          context={CONTEXT}
          directions={new Map()}
          dim={false}
          onOpen={() => {}}
        />
      </MemoryRouter>
    )
    expect(Number(rows()[10].dataset.strike)).toBe(26_300)
  })

  it('gives a row one signature for what it draws: the same figures, the same text', () => {
    const model = modelOf()
    const at = model.rows[30]
    const extra = { ceTick: null, peTick: null, grey: false, maxOi: 10, itm: null }
    expect(rowSignature(at, 'price', extra)).toBe(
      rowSignature({ ...at, ce: at.ce && { ...at.ce } }, 'price', extra)
    )
    expect(rowSignature(at, 'price', extra)).not.toBe(
      rowSignature(
        { ...at, ce: at.ce && { ...at.ce, ltp: (at.ce.ltp ?? 0) + 0.05 } },
        'price',
        extra
      )
    )
    // Open interest moving does not redraw a row that is not showing it.
    const moved = { ...at, ce: at.ce && { ...at.ce, oi: 1 } }
    expect(rowSignature(at, 'price', extra)).toBe(rowSignature(moved, 'price', extra))
    expect(rowSignature(at, 'oi', extra)).not.toBe(rowSignature(moved, 'oi', extra))
  })

  it('makes the strike a button that opens its straddle, and plain text where a side is missing', () => {
    const onStraddle = vi.fn()
    show(
      modelOf((chain) => {
        const at = chain.strikes.find((each) => each.strike === 25_950)
        if (at) delete at.pe
      }),
      { onStraddle }
    )
    const strike = within(row(25_900)).getByRole('button', { name: /^Straddle at 25,900/ })
    expect(strike.getBoundingClientRect).toBeDefined()
    expect(strike.className).toContain('min-h-16')
    fireEvent.click(strike)
    expect(onStraddle).toHaveBeenCalledWith(25_900)
    expect(within(row(25_950)).queryByRole('button', { name: /Straddle at/ })).toBeNull()
  })

  it('leaves the strike plain text when nothing opens a straddle', () => {
    show()
    expect(screen.queryByRole('button', { name: /Straddle at/ })).toBeNull()
  })
})

describe('the Chain tab marks the legs held (N15.4)', () => {
  const spread = new Map([
    ['NFO:NIFTY17NOV2625900CE', [{ quantity: 65, product: 'NRML' }]],
    ['NFO:NIFTY17NOV2626000CE', [{ quantity: -65, product: 'NRML' }]],
  ])

  it('says +65 LONG and −65 SHORT on the legs held, in the side’s ink, and in the side’s name', () => {
    show(modelOf(), { heldLegs: spread })
    const long = within(row(25_900)).getByRole('button', {
      name: /^25,900 call, in the money\d.*, held long 65$/,
    })
    const longMark = long.querySelector('[data-held]') as HTMLElement
    expect(longMark).toHaveTextContent('+65 LONG')
    expect(longMark.className).toContain('var(--buy-solid)')
    const short = within(row(26_000)).getByRole('button', {
      name: /^26,000 call\d.*, held short 65$/,
    })
    const shortMark = short.querySelector('[data-held]') as HTMLElement
    expect(shortMark).toHaveTextContent('−65 SHORT')
    expect(shortMark.className).toContain('var(--sell-solid)')
    // Read once: the marks are drawn for the eye, the words are in the side's name.
    expect(longMark.closest('[aria-hidden="true"]')).not.toBeNull()
    expect(document.querySelectorAll('[data-held]')).toHaveLength(2)
    expect(
      within(row(25_900)).getByRole('button', { name: /25,900 put/ })
    ).not.toHaveAccessibleName(/held/)
  })

  it('names the product where a leg is held in two', () => {
    show(modelOf(), {
      heldLegs: new Map([
        [
          'NFO:NIFTY17NOV2625900PE',
          [
            { quantity: -130, product: 'MIS' },
            { quantity: 65, product: 'NRML' },
          ],
        ],
      ]),
    })
    const marks = [...row(25_900).querySelectorAll('[data-held]')].map((each) => each.textContent)
    expect(marks).toEqual(['−130 SHORT · MIS', '+65 LONG · NRML'])
    expect(within(row(25_900)).getByRole('button', { name: /25,900 put/ })).toHaveAccessibleName(
      /^25,900 put\d.*, held short 130 MIS, held long 65 NRML$/
    )
  })

  it('draws a row again when what is held on it changes, and only then', () => {
    const view = show(modelOf(), { heldLegs: spread })
    expect(row(25_900).querySelector('[data-held]')).not.toBeNull()
    view.rerender(
      <MemoryRouter>
        <ChainTab
          model={modelOf()}
          chainKey="NFO:NIFTY:2026-11-17"
          context={CONTEXT}
          directions={new Map()}
          dim={false}
          onOpen={view.onOpen}
          heldLegs={new Map()}
        />
      </MemoryRouter>
    )
    expect(document.querySelectorAll('[data-held]')).toHaveLength(0)
  })

  it('says when the positions could not be read, so a held strike may not be marked', () => {
    show(modelOf(), { heldUnread: true })
    expect(document.querySelector('[data-held-note]')).toHaveTextContent(
      'Your positions could not be read, so a strike you hold may not be marked. Check Positions.'
    )
  })
})
