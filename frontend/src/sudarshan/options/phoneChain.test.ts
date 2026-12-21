/** The wide chain's address on a phone (v0.25.0): the phone chain opens, the wide table on purpose stays. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fakeScreen } from '@/test/screenWidth'
import { phoneChainPath, phoneWidthNow, wideChainPath } from './phoneChain'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('phoneChainPath', () => {
  it('opens the phone chain on the underlying a link names, from either exchange word', () => {
    expect(phoneChainPath('?exchange=NFO&underlying=NIFTY')).toBe('/options/NFO/NIFTY')
    expect(phoneChainPath('?exchange=BFO&underlying=SENSEX')).toBe('/options/BFO/SENSEX')
    expect(phoneChainPath('?exchange=nse&underlying=reliance')).toBe('/options/NFO/RELIANCE')
    expect(phoneChainPath('exchange=NFO&underlying=M%26M')).toBe('/options/NFO/M%26M')
  })

  it('opens the chain last used when the address names no underlying it can take', () => {
    expect(phoneChainPath('')).toBe('/options')
    expect(phoneChainPath('?exchange=NFO')).toBe('/options')
    expect(phoneChainPath('?underlying=NIFTY')).toBe('/options')
    expect(phoneChainPath('?exchange=NFO&underlying=NO%20SUCH')).toBe('/options')
  })

  it('stays on the wide table when it was asked for on purpose, or the phone has no chain for it', () => {
    expect(phoneChainPath('?wide=1')).toBeNull()
    expect(phoneChainPath('?exchange=NFO&underlying=NIFTY&wide=1')).toBeNull()
    expect(phoneChainPath('?exchange=MCX&underlying=CRUDEOIL')).toBeNull()
    expect(phoneChainPath('?exchange=CDS&underlying=USDINR')).toBeNull()
  })
})

describe('wideChainPath', () => {
  it('asks for the wide table on purpose, on the same underlying when it is known', () => {
    expect(wideChainPath('NFO', 'NIFTY')).toBe('/optionchain?exchange=NFO&underlying=NIFTY&wide=1')
    expect(wideChainPath('MCX', 'CRUDEOIL')).toBe(
      '/optionchain?exchange=MCX&underlying=CRUDEOIL&wide=1'
    )
    expect(wideChainPath(null, null)).toBe('/optionchain?wide=1')
    // The underlying sheet's "MCX options" link (phone review M3) stays on the wide table.
    expect(phoneChainPath(wideChainPath(null, null).split('?')[1])).toBeNull()
    // What it makes is never sent back to the phone chain.
    expect(phoneChainPath(wideChainPath('NFO', 'NIFTY').split('?')[1])).toBeNull()
  })

  // v0.25.0 phone review 2, L1: the "MCX options" link opened the wide table on NFO NIFTY, MCX
  // then to be picked on a 36 px list. It names the exchange alone.
  it('names an exchange alone, and that too stays on the wide table', () => {
    expect(wideChainPath('MCX', null)).toBe('/optionchain?exchange=MCX&wide=1')
    expect(phoneChainPath(wideChainPath('MCX', null).split('?')[1])).toBeNull()
    // Without the word that asks for the wide table, MCX still stays: the phone chain has none.
    expect(phoneChainPath('?exchange=MCX')).toBeNull()
  })
})

describe('phoneWidthNow', () => {
  it('answers the app’s phone layout, and no where the browser cannot say', () => {
    expect(phoneWidthNow()).toBe(false)
    fakeScreen('phone')
    expect(phoneWidthNow()).toBe(true)
    // v0.25.0 phone review M4: a phone on its side is a phone, a tablet is not.
    vi.restoreAllMocks()
    fakeScreen('sideways')
    expect(phoneWidthNow()).toBe(true)
    vi.restoreAllMocks()
    fakeScreen('tablet')
    expect(phoneWidthNow()).toBe(false)
    vi.restoreAllMocks()
    vi.spyOn(window, 'matchMedia').mockImplementation(() => {
      throw new Error('not here')
    })
    expect(phoneWidthNow()).toBe(false)
  })
})
