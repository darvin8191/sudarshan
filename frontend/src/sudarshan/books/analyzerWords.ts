/**
 * What a cancel in the analyzer's request log (/analyzer) was for (v0.26.0). The request names only
 * the order's number, so the row read "OrderID: 26122100000042". The log usually still holds the
 * order's own request, whose answer gave that number: the row then says what the order was, as every
 * other row does ("NIFTY29DEC2625900CE (65)"). An older order keeps its number, with no code word.
 */
export interface LoggedRequest {
  symbol?: string
  quantity?: string | number
  orderid?: string
  response_data?: Record<string, unknown>
}

export function cancelledOrder(
  request: Pick<LoggedRequest, 'orderid'>,
  requests: readonly LoggedRequest[]
): string {
  const id = String(request.orderid ?? '').trim()
  // The server's own word for a cancel that named none (blueprints/analyzer.py).
  if (!id || id === 'Unknown') return 'One order'
  const placed = requests.find(
    (each) => each.symbol && String(each.response_data?.orderid ?? '').trim() === id
  )
  if (!placed) return `Order ${id}`
  return `${placed.symbol}${placed.quantity ? ` (${placed.quantity})` : ''}`
}
