/** What the trade sheet edits, with the figures typed by hand (nothing here is computed by the code under test). */
import { describe, expect, it } from 'vitest'
import { closedTrip, trip } from './fixtures'
import {
  buildUpdate,
  changedFields,
  checklistFor,
  dayInput,
  formOf,
  NO_ENTRIES,
  openedBefore,
  parseChecklist,
  parseDay,
  parsePriceU,
  parseRupees,
  priceInput,
  problemsOf,
  rebase,
  recentStrategies,
  riskText,
  rText,
  type SheetForm,
  serializeChecklist,
} from './sheetForm'

describe('the risk field', () => {
  it.each([
    ['500', 50000, true],
    ['1,250.50', 125050, true],
    ['₹ 75.5', 7550, true],
    ['0.01', 1, true],
    ['', null, true],
    ['0', null, false],
    ['-5', null, false],
    ['12.345', null, false],
    ['five hundred', null, false],
    ['1e3', null, false],
  ])('%j is %j paise (valid %j)', (text, paise, valid) => {
    expect(parseRupees(text)).toEqual({ paise, valid })
  })

  it('writes paise back as the field shows them', () => {
    expect(riskText(50000)).toBe('500')
    expect(riskText(125050)).toBe('1250.50')
    expect(riskText(105)).toBe('1.05')
    expect(riskText(null)).toBe('')
  })
})

describe('R as typed (vector M1: risk 500.00 each)', () => {
  it.each([
    [81250, '+1.63'], // 1.625 rounds away from zero
    [-32500, '−0.65'],
    [26000, '+0.52'],
    [0, '0.00'],
    [65000, '+1.30'],
    [-100000, '−2.00'],
  ])('net %i paise is R %s', (net, text) => {
    expect(rText(net, 50000)).toBe(text)
  })

  it('has no R without a risk or a net', () => {
    expect(rText(1000, null)).toBeNull()
    expect(rText(null, 5000)).toBeNull()
    expect(rText(1000, 0)).toBeNull()
  })
})

describe('the checklist the notes store', () => {
  it('round trips, and reads anything else as empty', () => {
    const items = [
      { rule: 'Waited for the retest', yes: true },
      { rule: 'Stop placed', yes: false },
    ]
    expect(parseChecklist(serializeChecklist(items))).toEqual(items)
    expect(serializeChecklist([])).toBe('')
    expect(parseChecklist('')).toEqual([])
    expect(parseChecklist('not json')).toEqual([])
    expect(parseChecklist('{"a":1}')).toEqual([])
    expect(parseChecklist('[1,{"rule":"","yes":true},{"rule":"A","yes":"y"}]')).toEqual([
      { rule: 'A', yes: false },
    ])
  })

  it('takes a playbook’s rules with the answers already given to the same words', () => {
    expect(
      checklistFor(
        ['A', 'B', 'C'],
        [
          { rule: 'B', yes: true },
          { rule: 'Gone', yes: true },
        ]
      )
    ).toEqual([
      { rule: 'A', yes: false },
      { rule: 'B', yes: true },
      { rule: 'C', yes: false },
    ])
  })
})

describe('what Save sends', () => {
  const t = closedTrip({
    id: 7,
    net_paise: 81250,
    close_day: 20261113,
    version: 3,
    strategy: 'ORB',
  })
  const note = {
    round_trip_id: 7,
    notes: 'First note',
    mistakes: [2, 1],
    checklist: '',
    mood: 'calm' as const,
    version: 3,
  }
  const start = formOf(t, note)

  it('is nothing when nothing changed', () => {
    expect(buildUpdate(t, start, { ...start })).toBeNull()
    expect(buildUpdate(t, start, { ...start, mistakes: [1, 2] })).toBeNull()
  })

  it('carries only what changed, with the version the sheet was opened at', () => {
    expect(buildUpdate(t, start, { ...start, notes: 'Second note' })).toEqual({
      id: 7,
      version: 3,
      notes: 'Second note',
    })
    expect(
      buildUpdate(t, start, {
        ...start,
        strategy: ' Gap fade ',
        risk: '500',
        mood: null,
        setupId: 4,
      })
    ).toEqual({
      id: 7,
      version: 3,
      strategy_override: 'Gap fade',
      risk_paise: 50000,
      mood: null,
      setup_id: 4,
    })
  })

  it('an emptied strategy clears the owner’s own label', () => {
    const own = formOf({ ...t, strategy_override: 'Mine' }, note)
    expect(
      buildUpdate({ ...t, strategy_override: 'Mine' }, own, { ...own, strategy: '  ' })
    ).toEqual({
      id: 7,
      version: 3,
      strategy_override: null,
    })
  })

  it('names a problem with its next step, and sends nothing a problem stands in front of', () => {
    expect(problemsOf(start)).toEqual([])
    const long = problemsOf({ ...start, strategy: 'x'.repeat(41) })
    expect(long).toEqual(['The strategy name can have up to 40 characters. Shorten it.'])
    expect(problemsOf({ ...start, risk: '12.345' })[0]).toMatch(/rupee amount above zero/)
    expect(problemsOf({ ...start, notes: 'n'.repeat(4001) })[0]).toMatch(/up to 4,000 characters/)
  })
})

describe('what the fills do not say (M14.1, M14.3)', () => {
  it.each([
    ['200.50', 2_005_000, true],
    ['25,873.4', 258_734_000, true],
    ['₹ 0.05', 500, true],
    ['84.3025', 843_025, true],
    ['', null, true],
    ['0', null, false],
    ['-5', null, false],
    ['1.23456', null, false],
    ['two hundred', null, false],
    ['1e3', null, false],
  ])('%j is %j as a price (valid %j)', (text, u, valid) => {
    expect(parsePriceU(text)).toEqual({ u, valid })
  })

  it('writes a price and a day back as their boxes show them', () => {
    expect(priceInput(2_005_000)).toBe('200.5')
    expect(priceInput(258_734_000)).toBe('25873.4')
    expect(priceInput(500)).toBe('0.05')
    expect(priceInput(1_000_000)).toBe('100')
    expect(priceInput(null)).toBe('')
    expect(dayInput(20260410)).toBe('2026-04-10')
    expect(dayInput(null)).toBe('')
    expect(parseDay('2026-04-10')).toBe(20260410)
    expect(parseDay('')).toBeNull()
    expect(parseDay('10/04/2026')).toBeNull()
  })

  const before = trip({ id: 9, status: 'unmatched', held_qty: 65, version: 2 })
  const start = formOf(before, null)

  it('asks for the opening only of a trade opened before the journal', () => {
    expect(openedBefore(before)).toBe(true)
    expect(openedBefore(trip({ id: 1, status: 'open' }))).toBe(false)
    // one whose closing was not seen opened in front of the journal: nothing to ask
    expect(openedBefore(trip({ id: 2, status: 'unmatched', held_qty: 0 }))).toBe(false)
  })

  it('sends the opening price and its day as one entry, and clears them as one', () => {
    const typed = { ...start, openedAt: '200.50', openedOn: '2026-04-10' }
    expect(buildUpdate(before, start, typed)).toEqual({
      id: 9,
      version: 2,
      own_open_u: 2_005_000,
      own_open_day: 20260410,
    })
    const kept = { ...before, own_open_u: 2_005_000, own_open_day: 20260410 }
    const saved = formOf(kept, null)
    expect([saved.openedAt, saved.openedOn]).toEqual(['200.5', '2026-04-10'])
    // the same price written another way is no change
    expect(buildUpdate(kept, saved, { ...saved, openedAt: '200.50' })).toBeNull()
    expect(buildUpdate(kept, saved, { ...saved, openedAt: '', openedOn: '' })).toEqual({
      id: 9,
      version: 2,
      own_open_u: null,
      own_open_day: null,
    })
  })

  it('says what to correct in an opening with one box filled, or a price that is none', () => {
    const one = 'An opening needs both its price and its day. Fill both boxes, or clear both.'
    expect(problemsOf({ ...start, openedAt: '200.50' })).toEqual([one])
    expect(problemsOf({ ...start, openedOn: '2026-04-10' })).toEqual([one])
    expect(problemsOf({ ...start, openedAt: '0', openedOn: '2026-04-10' })[0]).toMatch(
      /what one unit was opened at, above zero/
    )
    expect(problemsOf({ ...start, settled: 'near 25,900' })[0]).toMatch(/such as 25,873\.40/)
  })

  it('sends a settlement value alone, and starts from the one typed before', () => {
    const settlement = {
      underlying: 'NIFTY',
      day: 20261222,
      basis: 'half_hour' as const,
      left_qty: 65,
      server_u: 258_731_200,
      server_estimated: true,
      owner_u: null,
      others: 0,
      exercise_paise: null,
      delivery: false,
    }
    const expired = { ...trip({ id: 5, status: 'expired', version: 4 }), settlement }
    const form = formOf(expired, null)
    expect(form.settled).toBe('') // the server's estimate is never shown as something he typed
    expect(buildUpdate(expired, form, { ...form, settled: '25,873.40' })).toEqual({
      id: 5,
      version: 4,
      settle_level_u: 258_734_000,
    })
    const own = { ...expired, settlement: { ...settlement, owner_u: 258_734_000 } }
    const typed = formOf(own, null)
    expect(typed.settled).toBe('25873.4')
    expect(buildUpdate(own, typed, { ...typed, settled: '' })).toEqual({
      id: 5,
      version: 4,
      settle_level_u: null,
    })
  })
})

describe('the strategies offered', () => {
  it('are the last 8 used, newest first, each once, the owner’s label over the recorded', () => {
    const list = [
      ...Array.from({ length: 10 }, (_, n) =>
        trip({ id: n + 1, strategy: `S${n}`, opened_ms: 1000 + n })
      ),
      trip({ id: 50, strategy: 'S9', opened_ms: 500 }),
      trip({ id: 51, strategy: 'Recorded', strategy_override: 'Mine', opened_ms: 5000 }),
      trip({ id: 52, strategy: '', opened_ms: 6000 }),
    ]
    expect(recentStrategies(list)).toEqual(['Mine', 'S9', 'S8', 'S7', 'S6', 'S5', 'S4', 'S3'])
  })
})

describe('rebase (review M1)', () => {
  const base: SheetForm = {
    strategy: 'ORB',
    setupId: null,
    risk: '500',
    checklist: [],
    mistakes: [1],
    mood: 'calm',
    notes: 'First words.',
    ...NO_ENTRIES,
  }

  it('keeps what was typed where the other screen changed nothing, and takes its other changes', () => {
    const mine = { ...base, notes: 'First words. More.', risk: '750' }
    const theirs = { ...base, mood: 'tired' as const, mistakes: [1, 2] }
    const out = rebase(base, mine, theirs)
    expect(out.form).toEqual({ ...theirs, notes: 'First words. More.', risk: '750' })
    expect(out.typedNotes).toBeNull()
    expect(out.overlap).toEqual([])
  })

  it('shows the other screen’s value where both changed, names it, and hands back typed notes', () => {
    const mine = { ...base, notes: 'Mine.', mood: 'rushed' as const, strategy: 'Gap' }
    const theirs = { ...base, notes: 'Theirs.', mood: 'tired' as const, strategy: ' Gap ' }
    const out = rebase(base, mine, theirs)
    expect(out.form.notes).toBe('Theirs.')
    expect(out.form.mood).toBe('tired')
    expect(out.typedNotes).toBe('Mine.')
    // the same change on both screens is no overlap
    expect(out.overlap).toEqual(['the mood'])
    expect(changedFields(base, mine)).toEqual(['strategy', 'mood', 'notes'])
  })
})
