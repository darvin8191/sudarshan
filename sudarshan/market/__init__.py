"""Market today (D24, M3.12): what FIIs and DIIs did, and what moves NIFTY, for `/market`.

``flows`` reads FII and DII figures from Upstox's market-information API inside OpenAlgo, with the
owner's daily access token and only when a phone asks for a session it does not hold yet
(``client``, ``mapping``). ``index_shares`` reads the typed lists: which shares an index holds and
what NSE last published each to weigh. Everything live on the page comes from ticks, on the phone.
Read-only and request-driven: no thread, timer, event loop or scheduler here, and nothing that
places, changes or cancels an order. Nothing is ever fetched from NSE.
"""
