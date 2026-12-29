/**
 * M5.11 E35 (v0.29.2): every box that sets an order's size can be emptied, and is no size then. Each
 * put its 1 back as the last digit was erased, so 25 typed after it became 125. One look at each of
 * them, key by key; the ticket's own boxes are in `typedNumber.test.tsx`.
 */
import { type ReactElement, useState } from 'react'
import { beforeAll, expect, it, vi } from 'vitest'
import { QuantityField } from '@/components/flow/panels/OrderFields'
import { EditLegDialog } from '@/components/strategy-builder/EditLegDialog'
import { ManualLegBuilder } from '@/components/strategy-builder/ManualLegBuilder'
import { TemplateDialog } from '@/components/strategy-builder/TemplateDialog'
import { ExecuteBasketDialog } from '@/components/trading/ExecuteBasketDialog'
import type { StrategyLeg } from '@/lib/strategyMath'
import { STRATEGY_TEMPLATES } from '@/lib/strategyTemplates'
import { LegCard, SignalLegCard } from '@/pages/strategy/wizard/LegCards'
import { render, screen, userEvent } from '@/test/test-utils'
import type { OptionStrike } from '@/types/option-chain'
import type { Leg } from '@/types/strategy_module'

const LEG: StrategyLeg = {
  id: 'leg-a',
  segment: 'OPTION',
  side: 'BUY',
  lots: 1,
  lotSize: 25,
  expiry: '04AUG26',
  strike: 24000,
  optionType: 'CE',
  price: 100,
  iv: 12,
  active: true,
  symbol: 'NIFTY04AUG2624000CE',
  exchange: 'NFO',
  tickSize: 0.05,
  contractValid: true,
}
const CHAIN = [
  { strike: 100, ce: { symbol: 'CALL100', ltp: 5 } as OptionStrike['ce'], pe: null },
] as OptionStrike[]
const none = () => {}
const noContract = async () => null

function Batch() {
  const [leg, setLeg] = useState({ segment: 'cash', lots: 1 } as Leg)
  return (
    <LegCard
      leg={leg}
      tab="stocks_fno"
      index={0}
      expiry={{ date: null, isLoading: false, error: null }}
      onChange={setLeg}
      onRemove={none}
      onOpenStrikePicker={none}
      removable
    />
  )
}
function Signal() {
  const [leg, setLeg] = useState({ segment: 'cash', exchange: 'NSE', qty: 1 } as Leg)
  return (
    <SignalLegCard
      leg={leg}
      tab="stocks_fno"
      index={0}
      onChange={setLeg}
      onRemove={none}
      removable
    />
  )
}
function Flow() {
  const [quantity, setQuantity] = useState<string | number>(1)
  return <QuantityField value={quantity} onChange={setQuantity} />
}

const BOXES: Array<[where: string, screen: ReactElement, name?: string]> = [
  [
    'the basket',
    <ExecuteBasketDialog
      key="basket"
      open
      onOpenChange={none}
      exchange="NFO"
      strategyName="One leg"
      apiKey="test-api-key"
      legs={[LEG]}
    />,
    `Lots for ${LEG.symbol}`,
  ],
  [
    'the strategy builder',
    <ManualLegBuilder
      key="manual"
      expiries={['04AUG26']}
      futureExpiries={[]}
      chain={CHAIN}
      liveChain={null}
      selectedExpiry="04AUG26"
      atmStrike={100}
      resolveContract={noContract}
      onAdd={none}
    />,
    'Position lot quantity',
  ],
  [
    'a leg being edited',
    <EditLegDialog
      key="edit"
      open
      onOpenChange={none}
      leg={LEG}
      optionExpiries={['04AUG26']}
      futureExpiries={[]}
      chain={null}
      resolveContract={noContract}
      onSave={none}
      onDelete={none}
    />,
  ],
  [
    'a template',
    <TemplateDialog
      key="template"
      open
      onOpenChange={none}
      template={STRATEGY_TEMPLATES.find((each) => each.id === 'long_call') ?? null}
      expiry="04AUG26"
      expiries={['04AUG26']}
      onExpiryChange={none}
      chain={CHAIN}
      atmStrike={100}
      strikeStep={10}
      onConfirm={none}
    />,
    'Strategy lot quantity',
  ],
  ['a leg of a batch strategy', <Batch key="batch" />],
  ['a leg of a signal strategy', <Signal key="signal" />],
  ['an order in Flow', <Flow key="flow" />],
]

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
})

it.each(
  BOXES
)('%s: 1 erased and 25 typed is 25, and an empty box stays empty', async (_where, shown, name) => {
  render(shown)
  const sizes = name
    ? [screen.getByLabelText<HTMLInputElement>(name)]
    : screen.getAllByRole<HTMLInputElement>('spinbutton').filter((each) => each.value === '1')
  expect(sizes).toHaveLength(1)
  const [size] = sizes
  expect(size).toHaveValue(1)
  await userEvent.click(size)
  await userEvent.keyboard('{Backspace}')
  expect(size.value).toBe('')
  await userEvent.tab()
  expect(size.value).toBe('')
  await userEvent.click(size)
  await userEvent.keyboard('25')
  expect(size.value).toBe('25')
  await userEvent.tab()
  expect(size).toHaveValue(25)
})

it('a basket with an empty size is not sent, and the leg says so', async () => {
  render(BOXES[0][1])
  const lots = screen.getByLabelText<HTMLInputElement>(`Lots for ${LEG.symbol}`)
  const send = screen.getByRole('button', { name: /^Execute/ })
  expect(send).toBeEnabled()
  await userEvent.click(lots)
  await userEvent.keyboard('{Backspace}')
  expect(send).toBeDisabled()
  expect(screen.getByRole('alert')).toHaveTextContent('This leg has no size.')
  expect(lots).toBeInvalid()
  // A leg that is left out needs none.
  await userEvent.click(screen.getByRole('checkbox', { name: `Include ${LEG.symbol}` }))
  expect(screen.queryByRole('alert')).toBeNull()
  await userEvent.click(screen.getByRole('checkbox', { name: `Include ${LEG.symbol}` }))
  await userEvent.click(lots)
  await userEvent.keyboard('2')
  expect(screen.getByText('Qty: 50')).toBeInTheDocument()
  expect(send).toBeEnabled()
})

it('a template is not added with an empty size', async () => {
  render(BOXES[3][1])
  const add = screen.getByRole('button', { name: 'Add Strategy' })
  expect(add).toBeEnabled()
  await userEvent.click(screen.getByLabelText('Strategy lot quantity'))
  await userEvent.keyboard('{Backspace}')
  expect(add).toBeDisabled()
})
