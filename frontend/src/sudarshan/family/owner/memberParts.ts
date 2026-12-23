// SUDARSHAN v0.26.0: what the owner can switch on for one member beyond the books and the lists,
// in the order the member's sheet shows it. One row is one switch: a share of its kind and ref
// for that member alone (sudarshan/family/contract.py, `MEMBER_KINDS`), off until the owner turns
// it on. Nothing here is on by default, and nothing here is ever given to a role or to everyone.
import { CHAIN_INDICES, LIMITS, type ShareKind, type ShareLevel } from '../types'

export interface MemberPart {
  kind: ShareKind
  ref: string
  name: string
  /** What the member gets, said while it is off and while it is on. */
  line: string
  /** One of several of a kind, drawn together as small buttons under one heading (`GROUPS`). */
  short?: string
  /** What the switch gives while it is on: `view` unless it says less. */
  level?: ShareLevel
  /** A second switch under it, there while it is on: the same share at a level that gives more. */
  more?: { level: ShareLevel; name: string; line: string; hidden: string }
}

/** The kinds with a switch for each thing they can show: their heading and what it gives. */
export const GROUPS: Partial<Record<ShareKind, { title: string; line: string }>> = {
  chain: {
    title: 'Option chains',
    line: 'The strikes nearest the index: price, open interest and its change, and the put-call ratio. Nothing on it can be bought or sold.',
  },
}

export const MEMBER_PARTS: readonly MemberPart[] = [
  {
    kind: 'own_list',
    ref: 'own',
    name: 'A list of their own',
    line: `Up to ${LIMITS.own_symbols} shares or indices they choose. Names and prices only.`,
  },
  {
    kind: 'chart',
    ref: 'prices',
    name: 'Price charts',
    line: 'Of the indices, your lists and the symbols they already see. View only; none of your orders or positions is on it.',
  },
  {
    kind: 'journal',
    ref: 'trades',
    name: 'Journal and day report',
    line: 'How many trades you closed, by day, and how many won and lost. Never a symbol, a price, a note or a strategy.',
    level: 'restricted',
    more: {
      level: 'view',
      name: 'With the money',
      line: "Your net and charges, and each day's net.",
      hidden:
        'Their profit and loss is hidden above, so they see no money, and not what won or lost.',
    },
  },
  {
    kind: 'regime',
    ref: 'market',
    name: "TRINETRA's market reading",
    line: 'One card on their Dashboard: how it reads NIFTY and BANKNIFTY, and when. Never a score, a level or a reason. Nothing shows while the TRINETRA view is switched off.',
  },
  ...CHAIN_INDICES.map((index) => ({
    kind: 'chain' as const,
    ref: index,
    name: `Option chain of ${index}`,
    line: '',
    short: index,
  })),
]

export const PARTS_TITLE = 'Also show them'
export const PARTS_NOTE =
  'Off until you switch it on, for this member only. Each switch works at once.'
export const PARTS_UNREAD = 'What is switched on for them could not be read just now.'
