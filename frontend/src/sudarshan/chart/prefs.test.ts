import { afterEach, describe, expect, it } from 'vitest'
import {
  CHART_STYLES,
  chartPath,
  comboPath,
  DEFAULT_INSTRUMENT,
  DEFAULT_INTERVAL,
  DEFAULT_PINNED,
  DEFAULT_STYLE,
  intervalLabel,
  intervalName,
  isCalendarInterval,
  isInterval,
  MAX_PINNED,
  normalizeInterval,
  readComboAddress,
  readInterval,
  readLastInstrument,
  readPinned,
  readStudies,
  readStyle,
  saveInterval,
  saveLastInstrument,
  savePinned,
  saveStudies,
  saveStyle,
  togglePin,
} from './prefs'

const refusing = {
  getItem(): string | null {
    throw new Error('storage is blocked')
  },
  setItem(): void {
    throw new Error('storage is blocked')
  },
}

afterEach(() => {
  localStorage.clear()
})

describe('a timeframe', () => {
  it('is what a broker names one: minutes, hours, seconds, a day, a week or a month', () => {
    for (const ok of ['1m', '2m', '15m', '30m', '1h', '4h', '30s', 'D', 'W', 'M'])
      expect(isInterval(ok)).toBe(true)
    for (const bad of ['', '0m', '1d', '1D', 'm', '5', '15 m', 5, null, '1000m'])
      expect(isInterval(bad)).toBe(false)
  })

  it("reads an older build's 1D as the broker's D", () => {
    expect(normalizeInterval('1D')).toBe('D')
    expect(normalizeInterval('W')).toBe('W')
    expect(normalizeInterval('day')).toBeNull()
  })

  it('has a short chip and words, a month never told from a minute by case alone in words', () => {
    expect(['1m', '15m', '1h', 'D', 'W', 'M'].map(intervalLabel)).toEqual([
      '1m',
      '15m',
      '1h',
      '1D',
      '1W',
      '1M',
    ])
    expect(['1m', '15m', '1h', '2h', '30s', 'D', 'W', 'M'].map(intervalName)).toEqual([
      '1 minute',
      '15 minutes',
      '1 hour',
      '2 hours',
      '30 seconds',
      '1 day',
      '1 week',
      '1 month',
    ])
    expect(isCalendarInterval('D')).toBe(true)
    expect(isCalendarInterval('1h')).toBe(false)
  })
})

describe('the timeframe last chosen', () => {
  it('is remembered on this device, any the broker offers', () => {
    expect(readInterval()).toBe(DEFAULT_INTERVAL)
    saveInterval('2h')
    expect(readInterval()).toBe('2h')
  })

  it("takes an older build's 1D, and falls back on anything else or on blocked storage", () => {
    localStorage.setItem('sudarshan-chart-interval', '1D')
    expect(readInterval()).toBe('D')
    localStorage.setItem('sudarshan-chart-interval', 'two hours')
    expect(readInterval()).toBe(DEFAULT_INTERVAL)
    expect(readInterval(refusing)).toBe(DEFAULT_INTERVAL)
    expect(() => saveInterval('1m', refusing)).not.toThrow()
  })
})

describe('the pinned timeframes', () => {
  it('start as the six the phone chart always offered, short to long', () => {
    expect(readPinned()).toEqual(['1m', '3m', '5m', '15m', '1h', 'D'])
    expect(DEFAULT_PINNED).toHaveLength(MAX_PINNED)
  })

  it('are kept short to long, each once, six at most, whatever was saved', () => {
    savePinned(['D', '5m', '5m', '1D', '2h'])
    expect(readPinned()).toEqual(['5m', '2h', 'D'])
    localStorage.setItem(
      'sudarshan-chart-pinned',
      JSON.stringify(['1m', '2m', '3m', '5m', '10m', '15m', '30m', 'nonsense'])
    )
    expect(readPinned()).toEqual(['1m', '2m', '3m', '5m', '10m', '15m'])
  })

  it('fall back to the six for a damaged entry, an empty one, or blocked storage', () => {
    localStorage.setItem('sudarshan-chart-pinned', 'not json')
    expect(readPinned()).toEqual([...DEFAULT_PINNED])
    localStorage.setItem('sudarshan-chart-pinned', '["junk"]')
    expect(readPinned()).toEqual([...DEFAULT_PINNED])
    expect(readPinned(refusing)).toEqual([...DEFAULT_PINNED])
    expect(() => savePinned(['1m'], refusing)).not.toThrow()
  })

  it('take a pin in its place by length, and give one up', () => {
    expect(togglePin(['1m', 'D'], '1h')).toEqual({ pinned: ['1m', '1h', 'D'] })
    expect(togglePin(['1m', '1h', 'D'], '1h')).toEqual({ pinned: ['1m', 'D'] })
  })

  it('refuse a seventh, and refuse to give up the last', () => {
    expect(togglePin([...DEFAULT_PINNED], '2h')).toEqual({
      pinned: [...DEFAULT_PINNED],
      refused: 'full',
    })
    expect(togglePin(['5m'], '5m')).toEqual({ pinned: ['5m'], refused: 'last' })
  })
})

describe('the chart style', () => {
  it('offers five, candles first, Heikin Ashi through the engine transform', () => {
    expect(CHART_STYLES.map((style) => style.label)).toEqual([
      'Candles',
      'Hollow candles',
      'Bars',
      'Line',
      'Heikin Ashi',
    ])
    expect(CHART_STYLES.find((style) => style.value === 'heikin-ashi')).toMatchObject({
      series: 'candlestick',
      transform: 'heikin-ashi',
    })
  })

  it('is one choice for every instrument on this phone, read defensively', () => {
    expect(readStyle()).toBe(DEFAULT_STYLE)
    saveStyle('heikin-ashi')
    expect(readStyle()).toBe('heikin-ashi')
    localStorage.setItem('sudarshan-chart-style', 'renko')
    expect(readStyle()).toBe(DEFAULT_STYLE)
    expect(readStyle(refusing)).toBe(DEFAULT_STYLE)
    expect(() => saveStyle('line', refusing)).not.toThrow()
  })
})

describe('the indicator set', () => {
  it("is one set for every instrument, kept in order with each study's settings", () => {
    expect(readStudies()).toEqual([])
    const set = [
      { id: 'ema', settings: { length: 21 } },
      { id: 'rsi', settings: {} },
    ]
    saveStudies(set)
    expect(readStudies()).toEqual(set)
  })

  it('keeps three at most and drops what is not a study, or a damaged entry', () => {
    localStorage.setItem(
      'sudarshan-chart-studies',
      JSON.stringify([
        { id: 'ema', settings: {} },
        { id: '', settings: {} },
        { id: 'sma' },
        { id: 'rsi', settings: [] },
        'macd',
        ...['a', 'b', 'c', 'd', 'e'].map((id) => ({ id, settings: {} })),
      ])
    )
    expect(readStudies().map((entry) => entry.id)).toEqual(['ema', 'a', 'b'])
    localStorage.setItem('sudarshan-chart-studies', 'not json')
    expect(readStudies()).toEqual([])
    expect(readStudies(refusing)).toEqual([])
    expect(() => saveStudies([], refusing)).not.toThrow()
  })
})

describe('the last instrument', () => {
  it('opens NIFTY on a phone that has opened nothing yet', () => {
    expect(readLastInstrument()).toEqual(DEFAULT_INSTRUMENT)
  })

  it('remembers the last instrument opened', () => {
    saveLastInstrument('SBIN', 'NSE')
    expect(readLastInstrument()).toEqual({ symbol: 'SBIN', exchange: 'NSE' })
  })

  it('ignores a damaged entry and blocked storage', () => {
    localStorage.setItem('sudarshan-chart-last', '{"symbol":"","exchange":"NSE"}')
    expect(readLastInstrument()).toEqual(DEFAULT_INSTRUMENT)
    localStorage.setItem('sudarshan-chart-last', 'not json')
    expect(readLastInstrument()).toEqual(DEFAULT_INSTRUMENT)
    expect(readLastInstrument(refusing)).toEqual(DEFAULT_INSTRUMENT)
    expect(() => saveLastInstrument('SBIN', 'NSE', refusing)).not.toThrow()
  })
})

describe('chartPath', () => {
  it('puts the exchange first and escapes what a symbol may contain', () => {
    expect(chartPath('NIFTY', 'NSE_INDEX')).toBe('/chart/NSE_INDEX/NIFTY')
    expect(chartPath('M&M', 'NSE')).toBe('/chart/NSE/M%26M')
    expect(chartPath('NIFTY 50', 'NSE_INDEX')).toBe('/chart/NSE_INDEX/NIFTY%2050')
  })
})

describe("a combination's address (N1.3)", () => {
  const straddle = 'NFO:NIFTY02DEC2625900CE*1,NFO:NIFTY02DEC2625900PE*1'

  it('reads two legs bought once each, and the timeframe', () => {
    expect(readComboAddress(straddle, '15m')).toEqual({
      combination: {
        legs: [
          { exchange: 'NFO', symbol: 'NIFTY02DEC2625900CE', side: 1, ratio: 1 },
          { exchange: 'NFO', symbol: 'NIFTY02DEC2625900PE', side: 1, ratio: 1 },
        ],
      },
      interval: '15m',
    })
  })

  it('reads a sold leg by its minus, a leg with no ratio as one bought, and 5m when no timeframe is read', () => {
    const found = readComboAddress('NFO:NIFTY02DEC2625900CE*2, nfo:NIFTY02DEC2626000CE*-1', 'x')
    expect(found).toEqual({
      combination: {
        legs: [
          { exchange: 'NFO', symbol: 'NIFTY02DEC2625900CE', side: 1, ratio: 2 },
          { exchange: 'NFO', symbol: 'NIFTY02DEC2626000CE', side: -1, ratio: 1 },
        ],
      },
      interval: '5m',
    })
    expect(readComboAddress('NFO:M&M24NOV263000CE,NFO:M&M24NOV263000PE')).toMatchObject({
      combination: { legs: [{ symbol: 'M&M24NOV263000CE', ratio: 1, side: 1 }, {}] },
    })
  })

  it("says what it cannot read, the combination's own refusals included", () => {
    expect(readComboAddress(null)).toEqual({ problem: 'This link names no legs.' })
    expect(readComboAddress('NIFTY02DEC2625900CE,NFO:NIFTY02DEC2625900PE')).toEqual({
      problem: 'This link\'s leg "NIFTY02DEC2625900CE" could not be read.',
    })
    expect(readComboAddress('NSE:NIFTY02DEC2625900CE,NSE:NIFTY02DEC2625900PE')).toEqual({
      problem: 'NSE is not an exchange an option combination trades on.',
    })
    expect(readComboAddress('NFO:NIFTY02DEC2625900CE*0,NFO:NIFTY02DEC2625900PE')).toEqual({
      problem: 'A ratio is a whole number from 1 to 5.',
    })
    expect(readComboAddress('NFO:NIFTY02DEC2625900CE*1.5,NFO:NIFTY02DEC2625900PE')).toEqual({
      problem: 'A ratio is a whole number from 1 to 5.',
    })
    expect(readComboAddress('NFO:NIFTY02DEC2625900CE')).toEqual({
      problem: 'A combination has two legs at least.',
    })
    expect(readComboAddress('NFO:NIFTY02DEC2625900CE,NFO:BANKNIFTY30DEC2652000PE')).toEqual({
      problem: "A combination is of one underlying's contracts.",
    })
  })

  it('writes the address it reads back, a sold leg with its minus and a symbol with & kept whole', () => {
    const found = readComboAddress('NFO:M&M24NOV263000CE*2,NFO:M&M24NOV263100CE*-1', '1m')
    if ('problem' in found) throw new Error(found.problem)
    const path = comboPath(found.combination, found.interval)
    expect(path).toBe('/chart?legs=NFO:M%26M24NOV263000CE*2,NFO:M%26M24NOV263100CE*-1&tf=1m')
    const query = new URLSearchParams(path.split('?')[1])
    expect(readComboAddress(query.get('legs'), query.get('tf'))).toEqual(found)
  })
})

describe('options under an index chart (N13.2)', () => {
  it('is on until it is turned off on this phone, and on where the setting cannot be read', async () => {
    const { readAtmStrip, saveAtmStrip } = await import('./prefs')
    const kept = new Map<string, string>()
    const storage = {
      getItem: (key: string) => kept.get(key) ?? null,
      setItem: (key: string, value: string) => void kept.set(key, value),
    } as unknown as Storage
    expect(readAtmStrip(storage)).toBe(true)
    saveAtmStrip(false, storage)
    expect(kept.get('sudarshan-chart-atm-strip')).toBe('off')
    expect(readAtmStrip(storage)).toBe(false)
    saveAtmStrip(true, storage)
    expect(readAtmStrip(storage)).toBe(true)
    const broken = {
      getItem: () => {
        throw new Error('blocked')
      },
    } as unknown as Storage
    expect(readAtmStrip(broken)).toBe(true)
    expect(readAtmStrip(null)).toBe(true)
  })
})
