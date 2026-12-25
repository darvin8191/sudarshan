/**
 * An Exit half ends when half is left (D22). The app's exit hold (`books/sent.ts`) knows an exit
 * that closes the whole position: it lets go when the book shows the position flat, and takes any
 * nearer quantity as the exit still working, held for 15 s more. For a half that is the end of it,
 * and the rest must be ready to go at once. So the screen remembers what each half leaves, and
 * tells the hold of a row that has come down to it as of one that is done.
 *
 * Kept for the visit only: after a reload the hold runs its own clock out, which costs a wait and
 * nothing else.
 */

interface Half {
  /** The signed quantity the position had. */
  was: number
  /** What the half leaves, unsigned. */
  left: number
  sentAt: number
}

export interface HoldRow {
  id: string
  quantity: number
}

const halves = new Map<string, Half>()
const keyOf = (sandbox: boolean, id: string): string => `${sandbox ? 'sandbox' : 'live'}:${id}`

/** A half of the position `id` is about to go: `quantity` of its signed `was`. */
export function noteHalf(
  sandbox: boolean,
  id: string,
  { was, quantity }: { was: number; quantity: number },
  now = Date.now()
): void {
  halves.set(keyOf(sandbox, id), { was, left: Math.abs(was) - quantity, sentAt: now })
}

/** It was refused, or a whole exit goes instead. */
export function forgetHalf(sandbox: boolean, id: string): void {
  halves.delete(keyOf(sandbox, id))
}

/** Whether what holds this position is a half of it. */
export function isHalf(sandbox: boolean, id: string): boolean {
  return halves.has(keyOf(sandbox, id))
}

/**
 * A positions book asked for at `bookAt`, as the exit hold should read it: a row that has come
 * down to what its half leaves reads as done (0), and that half is forgotten. Every other row as
 * it is, and a book asked for before a half says nothing of it.
 */
export function bookForHolds(
  sandbox: boolean,
  rows: readonly HoldRow[],
  bookAt: number
): HoldRow[] {
  return rows.map((row) => {
    const half = halves.get(keyOf(sandbox, row.id))
    if (!half || bookAt < half.sentAt) return row
    const sameWay = Math.sign(row.quantity) === Math.sign(half.was)
    if (sameWay && Math.abs(row.quantity) > half.left) return row
    halves.delete(keyOf(sandbox, row.id))
    return { ...row, quantity: 0 }
  })
}

/** Tests only. */
export function resetHalvesForTests(): void {
  halves.clear()
}
