/** A position converted (M6.9): where it is offered, the quantity, the margin's words, the answers. */
import { AxiosError, type AxiosResponse } from 'axios'
import { describe, expect, it } from 'vitest'
import {
  CONVERT_LOST,
  CONVERT_NOT_SENT,
  keptProduct,
  leftWords,
  marginWords,
  readConversion,
  readQuantity,
  thrownConversion,
} from './convert'

const failed = (status: number | null, data?: unknown) =>
  new AxiosError(
    'test only',
    undefined,
    undefined,
    {},
    status === null ? undefined : ({ status, data } as AxiosResponse)
  )

describe('where it is offered', () => {
  it.each([
    ['NFO', 'MIS', 65, 'NRML'],
    ['BFO', 'MIS', -20, 'NRML'],
    ['NSE', 'MIS', 40, 'CNC'],
    ['BSE', 'mis', '40', 'CNC'],
    ['NSE', 'MIS', -40, null], // sold first: nothing to deliver
    ['NFO', 'NRML', 65, null],
    ['NSE', 'CNC', 40, null],
    ['NFO', 'MIS', 0, null], // closed
    ['MCX', 'MIS', 100, null],
    ['NSE_INDEX', 'MIS', 1, null],
  ])('%s %s %s: %s', (exchange, product, quantity, kept) => {
    expect(keptProduct({ exchange, product, quantity })).toBe(kept)
  })
})

describe('the quantity', () => {
  it.each([
    ['130', 130],
    ['65', 65],
    ['1,30', 130],
    [' 65 ', 65],
    ['0', null],
    ['66', null],
    ['195', null],
    ['-65', null],
    ['65.0', null],
    ['', null],
    ['all', null],
  ])('"%s" of 130 in lots of 65: %s', (typed, quantity) => {
    expect(readQuantity(typed, 130, 65)).toBe(quantity)
  })
})

describe('the margin', () => {
  const figures = { needed: 32_000, now: 6_400, available: 120_000 }
  it('says what it needs, what it needs now, how much more and what there is', () => {
    expect(marginWords('CNC', figures, false)).toEqual({
      text: 'As Delivery it needs ₹32,000.00. As MIS it needs ₹6,400.00, so about ₹25,600.00 more. Available ₹1,20,000.00.',
      short: false,
    })
  })
  it('says when that is more than is available', () => {
    expect(marginWords('CNC', { ...figures, available: 25_599 }, true)).toEqual({
      text: 'As Delivery it needs ₹32,000.00. As MIS it needs ₹6,400.00, so about ₹25,600.00 more. Available in the sandbox ₹25,599.00.',
      short: true,
    })
  })
  it('a figure that could not be read is never a zero', () => {
    expect(marginWords('NRML', { needed: null, now: 1, available: null }, false).text).toBe(
      'Margin as NRML not read. Available not read.'
    )
    expect(marginWords('NRML', { needed: 6_500, now: null, available: 1 }, false).text).toBe(
      'As NRML it needs ₹6,500.00. Available ₹1.00.'
    )
    expect(marginWords('NRML', { needed: 6_500, now: 6_500, available: 1 }, false)).toEqual({
      text: 'As NRML it needs ₹6,500.00. That is no more than it needs now. Available ₹1.00.',
      short: false,
    })
  })
})

describe('the answer', () => {
  const said = (outcome: string, more = {}) => ({
    status: 'success',
    outcome,
    message: 'In words.',
    left: [{ kind: 'stop', quantity: 65, trigger: 88 }],
    ...more,
  })
  it('done and taken carry the orders that stayed', () => {
    for (const outcome of ['converted', 'accepted'])
      expect(readConversion(said(outcome))).toEqual({
        outcome,
        message: 'In words.',
        left: [{ kind: 'stop', quantity: 65 }],
      })
  })
  it('an answer that is not the server’s own is never done and never refused', () => {
    for (const body of [null, '<html>', {}, { status: 'success' }, said('something new')])
      expect(readConversion(body).outcome).toBe('unconfirmed')
    expect(readConversion('<html>').message).toBe(CONVERT_LOST)
  })
  it('a refusal, an answer not confirmed, and no answer', () => {
    const refused = { status: 'error', outcome: 'refused', message: 'Margin is short.' }
    expect(thrownConversion(failed(409, refused), refused)).toEqual({
      outcome: 'refused',
      message: 'Margin is short.',
      left: [],
    })
    const unsure = {
      status: 'error',
      outcome: 'unconfirmed',
      not_confirmed: true,
      message: 'Check Positions.',
    }
    expect(thrownConversion(failed(502, unsure), unsure)).toEqual({
      outcome: 'unconfirmed',
      message: 'Check Positions.',
      left: [],
    })
    expect(thrownConversion(failed(null), undefined).message).toBe(CONVERT_LOST)
    expect(thrownConversion(failed(504, '<html>'), '<html>').message).toBe(CONVERT_LOST)
    expect(thrownConversion(failed(400, '<html>'), '<html>')).toEqual({
      outcome: 'refused',
      message: CONVERT_NOT_SENT,
      left: [],
    })
  })
  it('says what to do about the orders that stayed', () => {
    expect(leftWords([])).toBeNull()
    expect(leftWords([{ kind: 'stop', quantity: 65 }])).toBe(
      'Your stop is still an MIS order. Cancel it in Orders and place a new one.'
    )
    expect(
      leftWords([
        { kind: 'stop', quantity: 65 },
        { kind: 'target', quantity: 65 },
      ])
    ).toBe(
      'Your 2 MIS orders (stop and target) did not follow. Cancel them in Orders and place new ones.'
    )
  })
})
