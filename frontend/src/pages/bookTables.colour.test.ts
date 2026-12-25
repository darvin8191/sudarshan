import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { sideVariant } from '@/components/books-b/bookStyles'
import { badgeVariants } from '@/components/ui/badge'
import { signedMoney } from '@/sudarshan/books/tableColours'

/**
 * SUDARSHAN B8 (M6.6, M1.18): the books' wide tables colour gains and losses, buy and sell and
 * every status from the D look's tokens, never from a fixed palette, and never by colour alone:
 * a side has its word, a P&L its sign and arrow, a status its word.
 */
const FILES = [
  'pages/OrderBook.tsx',
  'pages/TradeBook.tsx',
  'pages/Positions.tsx',
  'pages/Holdings.tsx',
  'components/trading/GttTab.tsx',
  'components/trading/dock/cells.tsx',
  'components/books-b/bookStyles.ts',
  'sudarshan/books/LiveFigures.tsx',
]

const RAW =
  /\b(?:text|bg|border|from|to|via|fill|stroke|ring|divide|outline|decoration)-(?:red|green|emerald|rose|lime|amber|yellow|orange|blue|purple|cyan|teal|indigo|slate|gray|violet|pink)-\d{2,3}\b/g
const source = (file: string) => readFileSync(join(process.cwd(), 'src', file), 'utf8')

describe("the books' wide tables colour from the tokens (B8)", () => {
  for (const file of FILES) {
    it(`${file} has no palette colour of its own`, () => {
      expect(source(file).match(RAW) ?? []).toEqual([])
    })
  }

  it("a side is its token's tint and ink, and the pages write its word", () => {
    expect([sideVariant('BUY'), sideVariant('SELL')]).toEqual(['buy', 'sell'])
    expect(badgeVariants({ variant: 'buy' })).toContain('bg-buy-soft text-buy')
    expect(badgeVariants({ variant: 'sell' })).toContain('bg-sell-soft text-sell')
    // The badge that takes the side's colour also renders the side's word.
    expect(source('pages/OrderBook.tsx')).toMatch(
      /sideVariant\(order\.action\)[\s\S]{0,200}\{order\.action\}/
    )
    expect(source('pages/TradeBook.tsx')).toMatch(
      /sideVariant\(trade\.action\)[\s\S]{0,200}\{trade\.action\}/
    )
    expect(source('components/trading/GttTab.tsx')).toContain('<SideTag action={leg.action')
    expect(source('components/trading/dock/cells.tsx')).toMatch(
      /function SideTag[\s\S]{0,300}\{action\}/
    )
  })

  it('a money figure carries its sign and an arrow, and its colour follows the sign', () => {
    const rupees = (value: number) =>
      `₹${Math.abs(value).toFixed(2)}`.replace('₹', value < 0 ? '-₹' : '₹')
    expect(signedMoney(1240, rupees)).toBe('+₹1240.00')
    expect(signedMoney(-96.4, rupees)).toBe('-₹96.40')
    expect(signedMoney(0, rupees)).toBe('₹0.00')
    for (const file of ['pages/Positions.tsx', 'pages/Holdings.tsx']) {
      expect(source(file)).toContain('<PnlFigure')
    }
    const figure = /function PnlFigure[\s\S]*?\n\}\n/.exec(
      source('sudarshan/books/LiveFigures.tsx')
    )
    expect(figure?.[0]).toContain('TREND_TEXT[direction]')
    expect(figure?.[0]).toContain('<TrendArrow direction={direction}')
    expect(figure?.[0]).toContain('signedMoney(value, format)')
  })

  it("a GTT's status is a dot in its tone beside its word", () => {
    const tab = source('components/trading/GttTab.tsx')
    const tones = [...tab.matchAll(/^ {2}\w+: '(status-\w+)',$/gm)].map(([, tone]) => tone)
    expect(tones).toContain('status-done')
    expect(tones).toContain('status-failed')
    expect(tab).toMatch(/variant=\{statusVariant\}[\s\S]{0,80}\{g\.status\}/)
  })
})
