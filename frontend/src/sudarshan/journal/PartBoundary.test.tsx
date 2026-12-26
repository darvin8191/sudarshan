/** Try again on a part that could not be drawn: one press is enough (M1.11, review of v0.29.0). */
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PartBoundary, readAfresh } from './PartBoundary'

vi.mock('@/utils/errorReporter', () => ({ reportClientError: vi.fn() }))

const again = () => screen.getByRole('button', { name: 'Try again' })

beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {}) // React names the broken part itself
})
afterEach(() => {
  vi.restoreAllMocks()
})

describe('Try again', () => {
  it.each([
    'comes',
    'fails',
  ])('draws the part again once what it asked for %s, and asks once', async (ends) => {
    let rows: string[] | null = null
    const Part = () => <p>{(rows as string[]).length} rows</p>
    let settle = () => {}
    const onRetry = vi.fn(
      () =>
        new Promise<void>((resolve, reject) => {
          settle = ends === 'comes' ? resolve : () => reject(new Error('no answer'))
        })
    )
    render(
      <PartBoundary onRetry={onRetry}>
        <Part />
      </PartBoundary>
    )
    await userEvent.click(again())
    expect(again()).toBeDisabled() // it is being read: the sentence stays, and a press more asks nothing
    expect(screen.getByRole('alert')).toBeVisible()
    await userEvent.click(again())
    expect(onRetry).toHaveBeenCalledTimes(1)

    rows = ['one']
    await act(async () => settle())
    expect(screen.getByText('1 rows')).toBeVisible()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('lets go of the kept answer that broke the part, and only of what nothing else uses', async () => {
    const answers = { part: [null, ['one']], page: ['first', 'second'] }
    const asked = { part: 0, page: 0 }
    const useRead = <T,>(name: 'part' | 'page') =>
      useQuery({ queryKey: ['area', name], queryFn: async () => answers[name][asked[name]++] as T })
    const Page = () => <h1>{useRead<string>('page').data}</h1>
    const Part = () => {
      const { data, isPending } = useRead<string[] | null>('part')
      return isPending ? <p>Reading</p> : <p>{(data as string[]).length} rows</p>
    }
    const client = new QueryClient()
    render(
      <QueryClientProvider client={client}>
        <Page />
        <PartBoundary onRetry={() => readAfresh(client, ['area'])}>
          <Part />
        </PartBoundary>
      </QueryClientProvider>
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('1 rows')).toBeVisible()
    expect(await screen.findByRole('heading', { name: 'second' })).toBeVisible()
    expect(asked).toEqual({ part: 2, page: 2 })
  })
})
