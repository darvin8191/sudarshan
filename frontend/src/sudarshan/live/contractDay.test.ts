import { describe, expect, it } from 'vitest'
import { contractDay } from './contractDay'

describe('the day a contract ends on (E78)', () => {
  it.each([
    ['GOLDM05JAN27FUT', 270105],
    ['GOLDM26FEB2799000CE', 270226],
    ['NIFTY05JAN2725300PE', 270105],
    ['VEDL25APR24292.5CE', 240425],
    ['USDINR29DEC26FUT', 261229],
  ])('is read from %s', (symbol, day) => {
    expect(contractDay(symbol)).toBe(day)
  })

  it.each([
    'RELIANCE',
    'NIFTY',
    'BAJFINANCE',
    'NIFTYFUT',
    'X12ANF27FUT',
    '',
  ])('is 0 for %s', (symbol) => {
    expect(contractDay(symbol)).toBe(0)
  })

  it('puts contracts by date, whatever their letters', () => {
    const found = ['04JUN27', '05APR27', '05FEB27', '05JAN27', '05MAR27'].map(
      (day) => `GOLDM${day}FUT`
    )
    const inOrder = found.sort((a, b) => contractDay(a) - contractDay(b))
    expect(inOrder[0]).toBe('GOLDM05JAN27FUT')
    expect(inOrder.at(-1)).toBe('GOLDM04JUN27FUT')
  })
})
