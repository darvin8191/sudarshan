/**
 * Whether a book the page asked for has not come: its first read failed, or the server answered that
 * it could not read it. The scalping terminal drew both as an empty book, "No positions or trades
 * today", over positions that were open (M1.11, v0.28.0).
 *
 * True from the first attempt that failed and while it is read again, so the page never says "none"
 * in between. A later read that fails leaves what came before on the page, as every page does.
 */
interface BookRead {
  data: { status?: string } | undefined
  failureCount: number
  errorUpdateCount: number
}

export const bookUnread = ({ data, failureCount, errorUpdateCount }: BookRead): boolean =>
  data === undefined ? failureCount > 0 || errorUpdateCount > 0 : data.status !== 'success'
