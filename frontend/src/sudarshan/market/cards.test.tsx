/** The evening's cards while some of the day's figures are out and some are not (D24, review 2, 5). */
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { CashFigures, FlowAnswer, FoFigures, FoKind } from './api'
import { CashCard, CashHistory } from './CashCards'
import { FoCard } from './FoCard'

const EVENING = Date.parse('2026-12-23T19:30:00+05:30')
const [TODAY, BEFORE] = ['2026-12-23', '2026-12-22']
const cash = (fii: string, dii: string, sessions: [number, number] = [10, 10]): CashFigures => ({
  fii: { day: fii, bought: 10, sold: 30, net: -20 },
  dii: { day: dii, bought: 30, sold: 10, net: 20 },
  days: [{ day: fii, fii: -20, dii: 20 }],
  month: {
    month: '2026-12',
    fii: -20,
    dii: 20,
    fii_sessions: sessions[0],
    dii_sessions: sessions[1],
  },
})
const of = (kind: FoKind, day: string): FoFigures => ({
  kind,
  day,
  now: [{ name: 'all', long: 15, short: 85, share: 15 }],
  before: null,
})
const answer = <T,>(figures: T, awaited: string | null = TODAY) =>
  ({ state: 'ok', words: null, awaited, figures }) as FlowAnswer & { figures: T }
const none = () => {}

function drawFo(figures: FoFigures[]) {
  render(
    <FoCard
      answer={answer(figures) as FlowAnswer<'fo'>}
      now={EVENING}
      busy={false}
      onRetry={none}
    />
  )
  return screen.getByRole('region', { name: 'FII in futures and options' })
}
function drawCash(figures: CashFigures) {
  render(
    <CashCard
      answer={answer(figures) as FlowAnswer<'cash'>}
      now={EVENING}
      busy={false}
      onRetry={none}
    />
  )
  return screen.getByRole('region', { name: 'FII and DII, cash' })
}

describe('FII in futures and options in the evening', () => {
  it('names the day of each kind and what is missing, when one is a day behind the others', () => {
    const card = drawFo([
      of('index_futures', TODAY),
      of('stock_futures', TODAY),
      of('stock_options', BEFORE),
    ])
    expect(
      within(card).getByRole('heading', { name: /^Index futures\s*· Wed 23 Dec$/ })
    ).toBeVisible()
    expect(
      within(card).getByRole('heading', { name: /^Stock options\s*· Tue 22 Dec$/ })
    ).toBeVisible()
    expect(card).toHaveTextContent('Wed 23 Dec is not out yet for stock options.')
  })

  it('says the session is not out, and when it usually comes, while all kinds are of the day before', () => {
    const card = drawFo([of('index_futures', BEFORE), of('stock_options', BEFORE)])
    expect(card).toHaveTextContent('Tue 22 Dec') // once, beside the title
    expect(within(card).getByRole('heading', { name: 'Index futures' })).toBeVisible()
    expect(card).toHaveTextContent(
      'Wed 23 Dec is not out yet. These usually come an hour or two after the cash figures.'
    )
  })

  // The owner's page, 28 Dec 2026: "23.7% long" over "+0.2 from 23.4%" (E32).
  it.each([
    [23.66, 23.44, '23.7% long', /\+0\.3\s?from 23\.4% on Tue 22 Dec/],
    [23.44, 23.66, '23.4% long', /−0\.3\s?from 23\.7% on Tue 22 Dec/],
    [23.44, 23.36, '23.4% long', /The same as on Tue 22 Dec/],
    [23.46, 23.44, '23.5% long', /\+0\.1\s?from 23\.4% on Tue 22 Dec/],
    // Halves, which two ways of rounding write differently.
    [23.65, 23.44, '23.7% long', /\+0\.3\s?from 23\.4% on Tue 22 Dec/],
    [10.35, 10.2, '10.4% long', /\+0\.2\s?from 10\.2% on Tue 22 Dec/],
  ])('moves by what its two figures say: %d after %d', (now, before, long, moved) => {
    const side = (share: number) => ({ name: 'all', long: share, short: 100 - share, share })
    const figures = {
      ...of('index_futures', TODAY),
      now: [side(now)],
      before: { day: BEFORE, sides: [side(before)] },
    } as FoFigures
    const card = drawFo([figures])
    expect(card).toHaveTextContent(long)
    expect(card).toHaveTextContent(moved)
  })
})

describe('FII and DII, cash, in the evening', () => {
  it('says which side has not come when only one has', () => {
    const card = drawCash(cash(TODAY, BEFORE))
    expect(within(card).getByText('Wed 23 Dec')).toBeVisible()
    expect(within(card).getByText('Tue 22 Dec')).toBeVisible()
    expect(card).toHaveTextContent('Wed 23 Dec is not out yet for DII.')
  })

  it('names no side when neither has come', () => {
    expect(drawCash(cash(BEFORE, BEFORE))).toHaveTextContent('Wed 23 Dec is not out yet. The')
  })

  it.each([
    [[11, 10], 'so far, FII 11 and DII 10 sessions'],
    [[10, 10], 'so far, 10 sessions'],
    [[1, 1], 'so far, 1 session'],
  ] as Array<
    [[number, number], string]
  >)('counts the sessions behind each sum: %j', (sessions, words) => {
    render(
      <CashHistory
        cash={cash(TODAY, BEFORE, sessions)}
        months={null}
        monthsNote={null}
        busy={false}
        onRetry={null}
      />
    )
    expect(screen.getByText(words)).toBeVisible()
  })
})
