import { describe, expect, it } from 'vitest'
import { serverDay, serverMoment } from './serverTime'

describe("the times on Historify's page", () => {
  it("writes the server's clock as it stands, on a device in any zone", () => {
    expect(serverDay('2026-12-29T20:05:11.123456')).toBe('29 Dec 2026')
    expect(serverMoment('2026-12-29T20:05:11.123456')).toBe('29 Dec 2026, 20:05')
    expect(serverDay('2026-12-29T23:59:59')).toBe('29 Dec 2026')
    expect(serverMoment('2027-01-01T00:00:00')).toBe('01 Jan 2027, 00:00')
  })

  it('puts a time that names its zone on the Indian clock', () => {
    expect(serverMoment('2026-12-30T09:05:00+05:30')).toBe('30 Dec 2026, 09:05')
    expect(serverMoment('2026-12-30T03:35:00+00:00')).toBe('30 Dec 2026, 09:05')
    expect(serverMoment('2026-12-30T03:35:00Z')).toBe('30 Dec 2026, 09:05')
  })

  it('writes nothing for a time it cannot read', () => {
    expect(serverDay('')).toBe('')
    expect(serverMoment('soon')).toBe('')
  })
})
