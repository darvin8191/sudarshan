import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useFlowWorkflowStore } from '@/stores/flowWorkflowStore'

vi.mock('@/api/flow', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/flow')>()
  return {
    ...actual,
    getIndexSymbolsLotSizes: vi.fn(async () => []),
    getWebhookInfo: vi.fn(async () => null),
  }
})

const { ConfigPanel } = await import('./ConfigPanel')

function renderSmartOrder(quantity: number) {
  useFlowWorkflowStore.setState({
    nodes: [
      {
        id: 'smart-order',
        type: 'smartOrder',
        position: { x: 0, y: 0 },
        data: {
          symbol: 'RELIANCE',
          exchange: 'NSE',
          action: 'BUY',
          quantity,
          positionSize: 0,
          product: 'MIS',
          priceType: 'MARKET',
        },
      },
    ],
    selectedNodeId: 'smart-order',
  })

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  })
  render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>
        <ConfigPanel />
      </QueryClientProvider>
    </MemoryRouter>
  )

  const field = screen.getByText('Quantity').parentElement?.querySelector('input')
  if (!field) throw new Error('SmartOrder quantity input was not rendered')
  return field
}

describe('SmartOrder quantity contract', () => {
  beforeEach(() => useFlowWorkflowStore.getState().resetWorkflow())

  it('renders and stores an explicit zero quantity', () => {
    const quantity = renderSmartOrder(0)

    expect(quantity).toHaveValue(0)
    expect(quantity).toHaveAttribute('min', '0')

    fireEvent.change(quantity, { target: { value: '2' } })
    fireEvent.change(quantity, { target: { value: '0' } })

    expect(useFlowWorkflowStore.getState().nodes[0].data.quantity).toBe(0)
  })
})

// SUDARSHAN E35 (v0.29.2): typed key by key, as in a browser: a box that drew its number back at
// each key lost the minus of a position to hold, and put its old number before the next digits.
describe('Flow keeps what is typed into its number boxes', () => {
  beforeEach(() => useFlowWorkflowStore.getState().resetWorkflow())
  const data = () => useFlowWorkflowStore.getState().nodes[0].data
  const boxOf = (label: string) => {
    const box = screen.getByText(label).parentElement?.querySelector('input')
    if (!box) throw new Error(`no box under ${label}`)
    return box
  }
  async function retype(box: HTMLInputElement, text: string) {
    await userEvent.tripleClick(box)
    await userEvent.keyboard(text === '' ? '{Backspace}' : text)
  }
  function panelOf(type: string, more: Record<string, unknown> = {}) {
    useFlowWorkflowStore.setState({
      nodes: [{ id: 'one', type, position: { x: 0, y: 0 }, data: { exchange: 'NFO', ...more } }],
      selectedNodeId: 'one',
    })
    render(
      <MemoryRouter>
        <QueryClientProvider client={new QueryClient()}>
          <ConfigPanel />
        </QueryClientProvider>
      </MemoryRouter>
    )
  }

  it('a position to hold of -65 is short, not 65 long', async () => {
    renderSmartOrder(1)
    const position = boxOf('Position Size')
    await retype(position, '-65')
    expect(data().positionSize).toBe(-65)
    expect(position).toHaveValue(-65)
    await retype(position, '')
    expect(position.value).toBe('')
    await userEvent.tab()
    expect(position).toHaveValue(0) // 0 is a position too: none
    expect(data().positionSize).toBe(0)
  })

  it('an emptied quantity or split size is no size, never 100 or 50', async () => {
    panelOf('splitOrder', { quantity: 130, splitSize: 65 })
    for (const [label, name] of [
      ['Total Quantity', 'quantity'],
      ['Split Size', 'splitSize'],
    ]) {
      await retype(boxOf(label), '')
      await userEvent.tab()
      expect(data()[name], name).toBe(0)
      expect(boxOf(label).value, label).toBe('')
      await retype(boxOf(label), '195')
      expect(data()[name], name).toBe(195)
    }
  })

  it('a wait of 5 is 5 after 1 was erased, not 15', async () => {
    panelOf('delay', { delayValue: 1, delayUnit: 'minutes' })
    const wait = boxOf('Wait Duration')
    await userEvent.click(wait)
    await userEvent.keyboard('{Backspace}5')
    expect(data().delayValue).toBe(5)
    await retype(wait, '')
    await userEvent.tab()
    expect(wait).toHaveValue(1)
  })
})

describe('custom options common pricing contract', () => {
  beforeEach(() => useFlowWorkflowStore.getState().resetWorkflow())

  it('explains inheritance and persists the common price fields', () => {
    useFlowWorkflowStore.setState({
      nodes: [
        {
          id: 'custom-options',
          type: 'optionsMultiOrder',
          position: { x: 0, y: 0 },
          data: {
            strategy: 'custom',
            underlying: 'NIFTY',
            exchange: 'NSE_INDEX',
            expiryType: 'current_week',
            legs: [],
            action: 'SELL',
            quantity: 1,
            product: 'MIS',
            priceType: 'SL',
            price: 100,
            triggerPrice: 99,
          },
        },
      ],
      selectedNodeId: 'custom-options',
    })
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: 0 } },
    })
    render(
      <MemoryRouter>
        <QueryClientProvider client={queryClient}>
          <ConfigPanel />
        </QueryClientProvider>
      </MemoryRouter>
    )

    expect(
      screen.getByText(/custom legs inherit these common product and price fields/i)
    ).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Price'), { target: { value: '101.5' } })
    fireEvent.change(screen.getByLabelText('Trigger Price'), { target: { value: '100.5' } })

    expect(useFlowWorkflowStore.getState().nodes[0].data.price).toBe(101.5)
    expect(useFlowWorkflowStore.getState().nodes[0].data.triggerPrice).toBe(100.5)
  })
})

describe('imported basket editing contract', () => {
  beforeEach(() => useFlowWorkflowStore.getState().resetWorkflow())

  it('preserves an imported list until the user explicitly converts it to CSV', () => {
    const importedOrders = [
      {
        symbol: 'SBIN',
        exchange: 'NSE',
        action: 'BUY',
        quantity: 2,
        product: 'CNC',
        pricetype: 'LIMIT',
        price: 100,
      },
      { symbol: 'INFY', exchange: 'NSE', action: 'SELL', quantity: 1 },
    ]
    useFlowWorkflowStore.setState({
      nodes: [
        {
          id: 'basket',
          type: 'basketOrder',
          position: { x: 0, y: 0 },
          data: {
            basketName: 'Imported',
            orders: importedOrders,
            product: 'MIS',
            priceType: 'MARKET',
          },
        },
      ],
      selectedNodeId: 'basket',
    })
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: 0 } },
    })
    render(
      <MemoryRouter>
        <QueryClientProvider client={queryClient}>
          <ConfigPanel />
        </QueryClientProvider>
      </MemoryRouter>
    )

    const textarea = screen
      .getByText('Orders (SYMBOL,EXCHANGE,ACTION,QTY)')
      .parentElement?.querySelector('textarea')
    if (!textarea) throw new Error('Basket orders textarea was not rendered')

    expect(textarea).toHaveValue(JSON.stringify(importedOrders, null, 2))
    expect(textarea).toHaveAttribute('readonly')
    expect(useFlowWorkflowStore.getState().nodes[0].data.orders).toEqual(importedOrders)

    fireEvent.click(screen.getByRole('button', { name: /convert imported orders to csv/i }))

    expect(useFlowWorkflowStore.getState().nodes[0].data.orders).toBe(
      'SBIN,NSE,BUY,2\nINFY,NSE,SELL,1'
    )
    expect(textarea).not.toHaveAttribute('readonly')
  })
})

describe('the options node strike offset', () => {
  beforeEach(() => useFlowWorkflowStore.getState().resetWorkflow())

  function renderOptionsOrder(offset: string) {
    useFlowWorkflowStore.setState({
      nodes: [
        {
          id: 'options-order',
          type: 'optionsOrder',
          position: { x: 0, y: 0 },
          data: {
            underlying: 'NIFTY',
            exchange: 'NSE_INDEX',
            expiryType: 'current_week',
            offset,
            optionType: 'PE',
            action: 'SELL',
            quantity: 1,
            priceType: 'MARKET',
          },
        },
      ],
      selectedNodeId: 'options-order',
    })

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: 0 } },
    })
    render(
      <MemoryRouter>
        <QueryClientProvider client={queryClient}>
          <ConfigPanel />
        </QueryClientProvider>
      </MemoryRouter>
    )

    const trigger = screen.getByText('Strike Offset').parentElement?.querySelector('button')
    if (!trigger) throw new Error('Strike Offset control was not rendered')
    return trigger
  }

  it('shows a far offset the node already stores', () => {
    /** This control listed six offsets - ATM, ITM1, ITM2, OTM1, OTM2, OTM3 -
     * directly beneath its own hint promising ITM1-ITM50 and OTM1-OTM50. An
     * imported OTM12 leg had nothing to render and the trigger came up empty. */
    expect(renderOptionsOrder('OTM12').textContent).toContain('OTM12')
  })

  it('offers out to the same window the strike picker uses', () => {
    /** The executor's full ITM50/OTM50, which is also the window the chain
     * endpoint returns, so every offset offered has a strike to show. */
    fireEvent.click(renderOptionsOrder('ATM'))
    const offered = screen.getAllByRole('option').map((option) => option.textContent)

    expect(offered).toContain('OTM12')
    expect(offered).toContain('OTM50')
    expect(offered).toContain('ITM50')
    expect(offered).not.toContain('OTM51')
  })
})

describe.each([
  { type: 'slackAlert', title: 'Slack Alert', page: 'Slack', limit: '4000' },
  { type: 'discordAlert', title: 'Discord Alert', page: 'Discord', limit: '2000' },
])('the $title node', ({ type, title, page, limit }) => {
  beforeEach(() => useFlowWorkflowStore.getState().resetWorkflow())

  it('edits its message and says where it posts', () => {
    useFlowWorkflowStore.setState({
      nodes: [
        {
          id: 'alert',
          type,
          position: { x: 0, y: 0 },
          data: { message: 'Workflow executed successfully' },
        },
      ],
      selectedNodeId: 'alert',
    })
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: 0 } },
    })
    render(
      <MemoryRouter>
        <QueryClientProvider client={queryClient}>
          <ConfigPanel />
        </QueryClientProvider>
      </MemoryRouter>
    )

    expect(screen.getByText(title)).toBeInTheDocument()
    const message = screen.getByDisplayValue('Workflow executed successfully')
    fireEvent.change(message, { target: { value: 'Bought {{quote.ltp}}' } })
    expect(useFlowWorkflowStore.getState().nodes[0].data.message).toBe('Bought {{quote.ltp}}')
    expect(
      screen.getByText(new RegExp(`saved on the ${page} page. ${page} must be turned on`))
    ).toBeInTheDocument()
    expect(
      screen.getByText(new RegExp(`over ${limit} characters are shortened`))
    ).toBeInTheDocument()
  })
})
