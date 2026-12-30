import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import { ChartSettingsSheet } from './ChartSettingsSheet'

const wake = { supported: false, on: false, refused: false, setOn: () => {} }
const show = (flow?: string | null) =>
  render(
    <MemoryRouter>
      <ChartSettingsSheet
        open
        onOpenChange={() => {}}
        wake={wake}
        drag={null}
        strip={null}
        flow={flow}
        terminal="/trading"
      />
    </MemoryRouter>
  )

/** The way from the phone chart to the instrument's order flow (M4.19). */
describe("the chart's settings", () => {
  it("lead to the instrument's order flow", () => {
    show('/order-flow?symbol=SBIN&exchange=NSE')
    expect(screen.getByRole('link', { name: 'Order flow' })).toHaveAttribute(
      'href',
      '/order-flow?symbol=SBIN&exchange=NSE'
    )
  })

  it('leave it out where order flow does not follow the instrument', () => {
    show(null)
    expect(screen.queryByRole('link', { name: 'Order flow' })).toBeNull()
    expect(screen.getByRole('link', { name: 'Open in full terminal' })).toBeInTheDocument()
  })
})
