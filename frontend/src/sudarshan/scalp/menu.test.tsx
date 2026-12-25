import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { profileMenuItems } from '@/config/navigation'
import { useNavGroups } from '@/hooks/useNavGroups'
import { useProfileMenuItems } from '@/hooks/useProfileMenuItems'
import { useBrokerStore } from '@/stores/brokerStore'
import { namedAsOff } from './menu'
import { changeSettings } from './setting'

const entry = () => profileMenuItems.find((item) => item.href === '/quick-order')
const HREF = '/quick-order'

beforeEach(() => {
  localStorage.clear()
  useBrokerStore.setState({ isLoaded: true, fetchCapabilities: vi.fn() } as never)
  changeSettings({ reach: 'off' })
})

describe('the quick-order entry in the menus', () => {
  it('carries the name it has while the screen is off', () => {
    expect(entry()).toMatchObject({ label: 'Quick order', offLabel: 'Quick order (off)' })
  })

  it('takes that name only while off, and only when it has one', () => {
    const item = entry()
    if (!item) throw new Error('no entry')
    expect(namedAsOff(item, true).label).toBe('Quick order (off)')
    expect(namedAsOff(item, false)).toBe(item)
    const plain = profileMenuItems.find((each) => each.href === '/risk')
    expect(plain && namedAsOff(plain, true)).toBe(plain)
  })

  it('says off in the profile menu as it ships, and stops saying so once it is turned on', () => {
    const menu = renderHook(() => useProfileMenuItems())
    const label = () => menu.result.current.find((item) => item.href === HREF)?.label
    expect(label()).toBe('Quick order (off)')
    act(() => changeSettings({ reach: 'analyze' }))
    expect(label()).toBe('Quick order')
    act(() => changeSettings({ reach: 'off' }))
    expect(label()).toBe('Quick order (off)')
  })

  it('says the same in the side rail and the phone menu', () => {
    const groups = renderHook(() => useNavGroups())
    const label = () =>
      groups.result.current.flatMap((group) => group.items).find((item) => item.href === HREF)
        ?.label
    expect(label()).toBe('Quick order (off)')
    act(() => changeSettings({ reach: 'on' }))
    expect(label()).toBe('Quick order')
  })

  it('renames no other entry', () => {
    const menu = renderHook(() => useProfileMenuItems())
    const others = menu.result.current.filter((item) => item.href !== HREF)
    for (const item of others)
      expect(item.label).toBe(profileMenuItems.find((each) => each.href === item.href)?.label)
  })
})
