import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  asksFirst,
  changeSettings,
  DEFAULTS,
  parseSettings,
  reaches,
  reloadSettingsForTests,
  STORAGE_KEY,
  setAsksFirst,
  settingsNow,
} from './setting'

/** Mon 16 Nov 2026, 10:42 in India. */
const NOW = Date.UTC(2026, 10, 16, 5, 12, 0)
const HOUR = 3_600_000

beforeEach(() => {
  localStorage.clear()
  reloadSettingsForTests()
})

describe('as it ships', () => {
  it('is off, asks before each order, and buys at a limit', () => {
    expect(settingsNow()).toEqual(DEFAULTS)
    expect(settingsNow().reach).toBe('off')
    expect(reaches(settingsNow(), 'live')).toBe(false)
    expect(reaches(settingsNow(), 'analyzer')).toBe(false)
    expect(asksFirst(settingsNow(), 'live', NOW)).toBe(true)
    expect(asksFirst(settingsNow(), 'analyzer', NOW)).toBe(true)
    expect(settingsNow().kind).toBe('LIMIT')
  })

  it('falls back to off and asking on anything it cannot read', () => {
    for (const raw of [null, '', '{', '[]', '"on"', '{"reach":"yes","onePress":"all"}'])
      expect(parseSettings(raw), String(raw)).toEqual(DEFAULTS)
    const odd = '{"reach":true,"onePress":{"live":"always"},"step":-4,"sides":9,"index":"SBIN"}'
    expect(parseSettings(odd)).toEqual(DEFAULTS)
  })
})

describe('where it may buy', () => {
  it('buys in Analyze mode only until Live is allowed too', () => {
    changeSettings({ reach: 'analyze' })
    expect(reaches(settingsNow(), 'analyzer')).toBe(true)
    expect(reaches(settingsNow(), 'live')).toBe(false)
    changeSettings({ reach: 'on' })
    expect(reaches(settingsNow(), 'live')).toBe(true)
  })

  it('is kept on the phone, and followed when another tab changes it', () => {
    changeSettings({ reach: 'analyze', step: 1, index: 'BANKNIFTY' })
    reloadSettingsForTests()
    expect(settingsNow()).toMatchObject({ reach: 'analyze', step: 1, index: 'BANKNIFTY' })
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ reach: 'off' }))
    window.dispatchEvent(new StorageEvent('storage', { key: STORAGE_KEY }))
    expect(settingsNow().reach).toBe('off')
  })

  it('lasts for the visit where storage is refused', () => {
    const refused = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('refused')
    })
    changeSettings({ reach: 'analyze' })
    expect(settingsNow().reach).toBe('analyze')
    refused.mockRestore()
  })
})

describe('"Ask before each order"', () => {
  beforeEach(() => changeSettings({ reach: 'on' }))

  it('cannot be turned off while the screen itself is off', () => {
    changeSettings({ reach: 'off' })
    setAsksFirst('live', false, NOW)
    expect(asksFirst(settingsNow(), 'live', NOW)).toBe(true)
  })

  it('is turned off for one mode, and never carries over from Analyze to Live', () => {
    setAsksFirst('analyzer', false, NOW)
    expect(asksFirst(settingsNow(), 'analyzer', NOW)).toBe(false)
    expect(asksFirst(settingsNow(), 'live', NOW)).toBe(true)
  })

  it('is on again the next day in India, not at midnight elsewhere', () => {
    setAsksFirst('live', false, NOW)
    expect(asksFirst(settingsNow(), 'live', NOW + 13 * HOUR)).toBe(false) // 23:42 in India
    expect(asksFirst(settingsNow(), 'live', NOW + 13.5 * HOUR)).toBe(true) // 00:12 the next day
  })

  it('is on again when it is turned on, in that mode alone, and when the screen is switched off', () => {
    setAsksFirst('live', false, NOW)
    setAsksFirst('analyzer', false, NOW)
    setAsksFirst('live', true, NOW)
    expect(asksFirst(settingsNow(), 'live', NOW)).toBe(true)
    expect(asksFirst(settingsNow(), 'analyzer', NOW)).toBe(false)
    setAsksFirst('live', false, NOW)
    changeSettings({ reach: 'off' })
    changeSettings({ reach: 'on' })
    expect(asksFirst(settingsNow(), 'live', NOW)).toBe(true)
  })
})
