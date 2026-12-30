import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readDayRecord: vi.fn(async () => ({ state: 'off' })),
}))

import { readDayRecord } from './api'
import { chainOf, NOW, STOPS_AT } from './fixtures'
import { IvTab, skewWords, smilePoints } from './IvTab'
import { type ChainModel, chainModel } from './model'
import { smileScale } from './Smile'
import { around } from './window'

/** The i-th day from 1 Sep 2026, as the record writes a session. */
const daySession = (i: number) =>
  Number(
    new Date(Date.UTC(2026, 8, 1) + i * 86_400_000).toISOString().slice(0, 10).replaceAll('-', '')
  )

function modelOf(now = NOW + 1000, edit?: (chain: ReturnType<typeof chainOf>) => void): ChainModel {
  const chain = chainOf()
  edit?.(chain)
  const strikes = chain.strikes.map((each) => each.strike)
  return chainModel({
    snapshot: chain,
    lines: new Map(),
    followed: new Set(around(strikes, 25_900, 20)),
    now,
  })
}

describe('the IV tab', () => {
  it('says ATM IV, the skew with its sign and the expected move', () => {
    const model = modelOf()
    render(<IvTab model={model} dim={false} />)
    const facts = document.querySelector('[data-iv-facts]') as HTMLElement
    expect(facts).toHaveTextContent(`ATM IV${model.atmIv?.toFixed(1)}%`)
    expect(facts.textContent).toMatch(/Skew[+−]?\d+\.\d/)
    const move = model.expectedMove
    expect(facts.textContent).toContain(`±${move?.premium.toFixed(2)} (${move?.pct?.toFixed(2)}%)`)
  })

  it('no longer says IV rank is not built: the context card stands above the smile (N2.1)', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => ({ status: 'success', data: [] }),
      }))
    )
    const model = modelOf()
    render(
      <IvTab
        model={model}
        dim={false}
        vol={{
          apiKey: 'test-key',
          underlying: { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
          vix: undefined,
          feed: { connected: true, fallback: false, epoch: 1 },
          marketOpen: true,
          now: NOW,
        }}
      />
    )
    expect(screen.queryByText(/IV rank needs stored history/)).toBeNull()
    const context = document.querySelector('[data-vol-context]') as HTMLElement
    const smile = document.querySelector('[data-smile]') as SVGElement
    expect(context.compareDocumentPosition(smile) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    vi.unstubAllGlobals()
  })

  it("says NIFTY's own IV rank beside its ATM IV, read once, and nothing beside a share's (D9)", async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => ({ status: 'success', data: [] }),
      }))
    )
    const rows = Array.from({ length: 71 }, (_, i) => ({
      session: daySession(i),
      atm_iv: i === 70 ? 0.1342 : (10 + (i % 10)) / 100,
      near_iv: null,
      straddle: null,
      pcr: null,
      max_pain: null,
      vix: null,
      expiry: null,
      missed: {},
      worked_out: i < 60,
    }))
    vi.mocked(readDayRecord).mockResolvedValue({
      state: 'ok',
      record: {
        underlying: 'NIFTY',
        rows,
        iv_rank: null,
        iv_percentile: null,
        words: '',
        pcr_words: '',
      },
    })
    const vol = (symbol: string, exchange: string) => ({
      apiKey: 'test-key',
      underlying: { symbol, exchange },
      vix: undefined,
      feed: { connected: true, fallback: false, epoch: 1 },
      marketOpen: true,
      now: NOW,
    })
    vi.mocked(readDayRecord).mockClear()
    const model = modelOf()
    const view = render(<IvTab model={model} dim={false} vol={vol('NIFTY', 'NSE_INDEX')} />)
    const facts = document.querySelector('[data-iv-facts]') as HTMLElement
    expect(await screen.findByText(/^IV rank 38 at the \d+ \w+ record$/)).toBeInTheDocument()
    expect(facts).toHaveTextContent(`ATM IV${model.atmIv?.toFixed(1)}%IV rank 38 at the`)
    expect(document.querySelector('[data-recorded-iv]')).toHaveTextContent(
      '60 of them worked out from closing prices'
    )
    expect(readDayRecord).toHaveBeenCalledTimes(1)
    view.rerender(<IvTab model={model} dim={false} vol={vol('RELIANCE', 'NSE')} />)
    expect(facts).not.toHaveTextContent('IV rank')
    expect(readDayRecord).toHaveBeenCalledTimes(1)
    vi.mocked(readDayRecord).mockResolvedValue({ state: 'off' })
    vi.unstubAllGlobals()
  })

  it('draws the smile from the followed strikes only, the two lines told apart by dash and point shape', () => {
    const model = modelOf()
    render(<IvTab model={model} dim={false} />)
    const points = smilePoints(model)
    expect(points).toHaveLength(41)
    expect(points[0].strike).toBe(24_900)
    const smile = document.querySelector('[data-smile]') as SVGElement
    expect(smile).toHaveAttribute('aria-hidden', 'true')
    const call = smile.querySelector('[data-line="call"]') as SVGElement
    const put = smile.querySelector('[data-line="put"]') as SVGElement
    expect(call.getAttribute('points')?.split(' ')).toHaveLength(41)
    expect(call).not.toHaveAttribute('stroke-dasharray')
    expect(put).toHaveAttribute('stroke-dasharray')
    expect(smile.querySelectorAll('circle')).toHaveLength(41)
    expect(smile.querySelectorAll('rect')).toHaveLength(41)
    expect(smile.querySelector('[data-smile-atm]')).toHaveTextContent('ATM')
    expect(screen.getByText('Call IV')).toBeInTheDocument()
    expect(screen.getByText('Put IV')).toBeInTheDocument()
  })

  it('carries the same figures in a table for exact reading and for a screen reader', () => {
    const model = modelOf()
    render(<IvTab model={model} dim={false} />)
    const table = screen.getByRole('table', { name: 'Implied volatility by strike, in percent' })
    expect(table.querySelectorAll('[data-iv-strike]')).toHaveLength(41)
    const atm = table.querySelector('[data-iv-strike="25900"]') as HTMLElement
    const at = model.rows.find((row) => row.atm)
    expect(atm).toHaveTextContent(
      `25,900ATM${at?.ce?.greeks?.iv.toFixed(1)}${at?.pe?.greeks?.iv.toFixed(1)}`
    )
  })

  it('leaves out a leg whose IV cannot be worked out, with a dash in the table', () => {
    const model = modelOf(NOW + 1000, (chain) => {
      const at = chain.strikes.find((each) => each.strike === 26_000)
      if (at?.ce) Object.assign(at.ce, { ltp: 0, bid: 0, ask: 0 })
    })
    render(<IvTab model={model} dim={false} />)
    const smile = document.querySelector('[data-smile]') as SVGElement
    expect(smile.querySelectorAll('circle')).toHaveLength(40)
    expect(document.querySelector('[data-iv-strike="26000"]')).toHaveTextContent('not available')
  })

  it('says so when the contracts have stopped, and draws nothing', () => {
    render(<IvTab model={modelOf(STOPS_AT + 1000)} dim={false} />)
    expect(
      screen.getByText('These contracts have stopped trading, so there is no IV to work out.')
    ).toBeInTheDocument()
    expect(document.querySelector('[data-smile]')).toBeNull()
    expect(document.querySelector('[data-iv-facts]')).toHaveTextContent('ATM IV—not available')
  })

  it('says why there is no IV while the contracts still trade with their price fixed', () => {
    render(<IvTab model={modelOf(STOPS_AT - 5 * 60_000)} dim={false} />)
    expect(
      screen.getByText(
        'What these contracts settle at was fixed at 15:30, so there is no IV to work out.'
      )
    ).toBeInTheDocument()
  })

  it('signs the skew, and shows one that rounds to nothing without a sign', () => {
    expect([1.44, -0.76, 0.04, -0.04].map(skewWords)).toEqual(['+1.4', '−0.8', '0.0', '0.0'])
  })

  it('scales the drawing to the figures, with room for a flat smile', () => {
    expect(smileScale([])).toBeNull()
    expect(smileScale([{ strike: 1, call: 10, put: null }])).toBeNull()
    const flat = smileScale([
      { strike: 100, call: 12, put: 12 },
      { strike: 110, call: 12, put: null },
    ])
    expect(flat).toMatchObject({ low: 12, high: 13 })
    expect(flat?.x(100)).toBe(30)
    expect(flat?.x(110)).toBe(320)
    expect(flat?.y(13)).toBe(12)
  })
})
