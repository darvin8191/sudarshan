/** The server watch on the System page (M5.20): no line until its setting is on. */
import { describe, expect, it } from 'vitest'
import type { CheckLevel } from '@/api/system'
import { lineOf } from '@/sudarshan/system/words'

const line = (level: CheckLevel, facts: Record<string, string> = {}) =>
  lineOf({ name: 'service_bracket', level, facts })

describe('the server watch on the System page', () => {
  it('has no line while it is switched off, as it ships', () => {
    expect(line('fine', { view: 'off' })).toBeNull()
    expect(line('off', { view: 'off' })).toBeNull()
    expect(line('off')).toBeNull()
  })

  it('says it answers, and says when it does not', () => {
    expect(line('fine', { view: 'on' })).toMatchObject({ label: 'Server watch', group: 'services' })
    expect(line('failing', { minutes: '4' })?.detail).toContain('Not answering for 4 minutes')
  })
})
