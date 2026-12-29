/**
 * SUDARSHAN E35 (v0.29.2): a leg's size can be emptied in the strategy wizard, to type another. A
 * strategy is not saved with an empty one: it stood for one lot, or one share.
 */
import { beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { render, screen, userEvent, waitFor } from '@/test/test-utils'
import type { Leg, Strategy } from '@/types/strategy_module'

const { updateStrategy, toast } = vi.hoisted(() => ({
  updateStrategy: vi.fn(),
  toast: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
}))
vi.mock('@/api/strategy_module', async (original) => ({
  ...(await original<typeof import('@/api/strategy_module')>()),
  updateStrategy,
}))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

const { default: StrategyWizard } = await import('./Wizard')

const saved = (more: Partial<Strategy>, leg: Partial<Leg>) =>
  ({
    id: 7,
    name: 'Two lots',
    strategy_kind: 'batch',
    direction: 'both',
    strategy_type: 'positional',
    product: 'NRML',
    ...more,
    legs: [{ id: 1, position: 'B', ...leg }],
  }) as Strategy

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
})
beforeEach(() => {
  updateStrategy.mockReset().mockResolvedValue({ id: 7 })
  for (const each of Object.values(toast)) each.mockClear()
})

it.each([
  [
    'a batch leg',
    saved({ underlying: 'NIFTY', underlying_exchange: 'NSE_INDEX' }, {
      segment: 'futures',
      lots: 2,
      expiry: 'current_month',
    } as Partial<Leg>),
    'Leg 1: lots must be a whole number of at least 1',
    (legs: Leg[]) => legs[0].lots,
  ],
  [
    'a signal leg',
    saved(
      { strategy_kind: 'signal', product: 'MIS', underlying: 'SBIN', underlying_exchange: 'NSE' },
      { segment: 'cash', symbol: 'SBIN', exchange: 'NSE', side: 'both', qty: 2, qty_mode: 'units' }
    ),
    'Leg 1: quantity must be a whole number of at least 1',
    (legs: Leg[]) => legs[0].qty,
  ],
])('%s with an empty size is not saved, and with the next number it is', async (_name, editing, words, sizeOf) => {
  render(<StrategyWizard editing={editing} />)
  const sizes = screen
    .getAllByRole<HTMLInputElement>('spinbutton')
    .filter((each) => each.value === '2')
  expect(sizes).toHaveLength(1)
  const save = screen.getByRole('button', { name: 'Save changes' })
  await userEvent.click(sizes[0])
  await userEvent.keyboard('{Backspace}')
  await userEvent.click(save)
  expect(toast.error).toHaveBeenLastCalledWith(words)
  expect(updateStrategy).not.toHaveBeenCalled()

  await userEvent.click(sizes[0])
  await userEvent.keyboard('3')
  await userEvent.click(save)
  await waitFor(() => expect(updateStrategy).toHaveBeenCalledTimes(1))
  expect(sizeOf(updateStrategy.mock.calls[0][1].legs)).toBe(3)
})
