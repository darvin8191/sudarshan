/**
 * The quick-order screen's entry in the menus (D22). The screen ships off, and off it buys
 * nothing: the entry says so, so nobody opens it expecting a Buy button. Pure, so the menu's own
 * hook stays a line.
 */
import type { NavItem } from '@/config/navigation'

/** `item` under the name it carries while its feature is off, when it has one and `off` is true. */
export function namedAsOff(item: NavItem, off: boolean): NavItem {
  return off && item.offLabel ? { ...item, label: item.offLabel } : item
}
