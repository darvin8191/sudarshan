"""30 levels for one sheet, and nothing changed for anybody else (SUDARSHAN M18.2, M8.2).

Upstox streams a symbol in one mode a connection: `ltpc`, `full` (5 levels) or `full_d30` (30, for NSE
and NFO on Upstox Plus, at most 50 keys). The owner's screens share one connection, so a sheet that
asks for 30 levels moves the key under the watchlist row and the chart that show the same symbol.
Here protobuf frames in the mode Upstox holds the key in go through the real client, adapter, pool
and proxy to three screens and a sheet, and what the others are sent is compared field by field.

test_feed_model.py checks the modes themselves over random sequences of screens and reconnects.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_proxy_fanout import _bare_proxy, _Sub
from upstox_fakes import (
    USER,
    ClientSocket,
    UpstoxServer,
    build_adapter,
    map_symbols,
    pool_around,
    pooled,
)

from broker.upstox.streaming import MarketDataFeedV3_pb2 as pb
from broker.upstox.streaming.upstox_client import UpstoxWebSocketClient
from websocket_proxy import server as proxy_server
from websocket_proxy.base_adapter import BaseBrokerWebSocketAdapter

SHARE = {"symbol": "RELIANCE", "exchange": "NSE"}
SENSEX_CALL = {"symbol": "SENSEX31DEC2685000CE", "exchange": "BFO"}
KEYS = {("RELIANCE", "NSE"): "NSE_EQ|INE1", ("SENSEX31DEC2685000CE", "BFO"): "BSE_FO|7"}
KEY = KEYS[("RELIANCE", "NSE")]
ROW, QUOTE, CHART, SHEET = 1, 2, 3, 4  # the screens: LTP, Quote, Depth at 5, and the sheet

LTT = 1790584200000


@pytest.fixture(autouse=True)
def _instances():
    count = BaseBrokerWebSocketAdapter._instance_count
    yield
    BaseBrokerWebSocketAdapter._instance_count = count


def frame(mode: str, *, book: bool = True) -> pb.FeedResponse:
    """What Upstox sends for the share in `mode`; the best five levels are the same in every mode."""
    response = pb.FeedResponse(type=pb.live_feed, currentTs=LTT + 500)
    feed = response.feeds[KEY]
    feed.requestMode = {"ltpc": pb.ltpc, "full": pb.full_d5, "full_d30": pb.full_d30}[mode]
    ltpc = feed.ltpc if mode == "ltpc" else feed.fullFeed.marketFF.ltpc
    ltpc.ltp, ltpc.ltt, ltpc.ltq, ltpc.cp = 1424.0, LTT, 50, 1418.0
    if mode == "ltpc":
        return response
    market = feed.fullFeed.marketFF
    market.vtt, market.atp, market.tbq, market.tsq = 100250, 1419.35, 250000.0, 310000.0
    day = market.marketOHLC.ohlc.add()
    day.interval, day.open, day.high, day.low, day.close = "1d", 1415.0, 1432.5, 1408.0, 1424.0
    for level in range({"full": 5, "full_d30": 30}[mode] if book else 0):
        quote = market.marketLevel.bidAskQuote.add()
        quote.bidP, quote.bidQ = 1423.9 - level * 0.1, 100 + level
        quote.askP, quote.askQ = 1424.1 + level * 0.1, 200 + level
    return response


class Desk:
    """The owner's screens on one proxy, over one Upstox connection."""

    def __init__(self, monkeypatch) -> None:
        map_symbols(monkeypatch, KEYS)
        self.kept: list[dict] = []  # what OpenAlgo's own price store is given
        store = SimpleNamespace(process_market_data=self.kept.append)
        monkeypatch.setattr(proxy_server, "get_market_data_service", lambda: store)
        self.adapter = build_adapter()
        self.proxy = _bare_proxy()
        self.proxy.broker_adapters[USER] = pooled(self.adapter)
        for client_id in (ROW, QUOTE, CHART, SHEET):
            self.proxy.clients[client_id] = ClientSocket()
            self.proxy.user_mapping[client_id] = USER
            self.proxy.subscriptions[client_id] = set()

    async def ask(self, client_id: int, mode: str, depth: int = 5, what: dict = SHARE) -> dict:
        """Subscribe, and what the proxy answered."""
        request = {"symbols": [what], "mode": mode, "depth": depth}
        await self.proxy.subscribe_client(client_id, request)
        (answer,) = self.proxy.clients[client_id].sent.pop()["subscriptions"]
        return answer

    async def leave(self, client_id: int, mode: str) -> None:
        await self.proxy.unsubscribe_client(client_id, {"symbols": [SHARE], "mode": mode})
        self.proxy.clients[client_id].sent.clear()

    async def tick(self, *, book: bool = True) -> dict[int, dict]:
        """One frame, in the mode Upstox holds the key in: the last payload each screen was sent."""
        raw = frame(self.adapter.upstox.held[KEY], book=book).SerializeToString()
        self.adapter.published.clear()
        self.adapter._on_market_data(self.adapter.ws_client._decode_protobuf_to_dict(raw))
        self.proxy.running, self.proxy.socket = True, _Sub(self.proxy, self.adapter.published)
        await self.proxy.zmq_listener()
        sent = {}
        for client_id, socket in self.proxy.clients.items():
            if socket.sent:
                sent[client_id] = socket.sent[-1]["data"]
                socket.sent.clear()
        return sent


def test_a_30_level_sheet_changes_nothing_on_the_other_screens(monkeypatch) -> None:
    """Before, during and after the sheet the row, the quote and the chart are sent the same payload:
    the same price, the same fields and five levels, from frames in three different modes."""

    async def run() -> None:
        desk = Desk(monkeypatch)
        await desk.ask(ROW, "LTP")
        await desk.ask(QUOTE, "Quote")
        await desk.ask(CHART, "Depth")
        before = await desk.tick()
        assert set(before) == {ROW, QUOTE, CHART}
        assert before[CHART]["ltp"] == before[ROW]["ltp"] == 1424.0
        assert [len(before[CHART]["depth"][side]) for side in ("buy", "sell")] == [5, 5]

        assert (await desk.ask(SHEET, "Depth", 30))["depth"] == 30
        assert desk.adapter.upstox.held == {KEY: "full_d30"}
        during = await desk.tick()
        sheet = during.pop(SHEET)["depth"]
        assert [len(sheet["buy"]), len(sheet["sell"])] == [30, 30]
        assert sheet["buy"][29] == {"price": pytest.approx(1421.0), "quantity": 129, "orders": 0}
        assert during == before

        await desk.leave(SHEET, "Depth")
        assert desk.adapter.upstox.held == {KEY: "full"}  # let go of at once, the chart kept whole
        # The next frame reports a trade and no book: the last one known is sent on, now five deep.
        assert await desk.tick(book=False) == before
        assert await desk.tick() == before
        books = [kept["data"]["depth"] for kept in desk.kept if "depth" in kept["data"]]
        assert {len(book["buy"]) for book in books} == {5}

    asyncio.run(run())


@pytest.mark.parametrize(
    ("client_id", "mode", "left"),
    [(ROW, "LTP", "ltpc"), (QUOTE, "Quote", "full"), (None, "", None)],
)
def test_closing_the_only_depth_screen_leaves_the_mode_the_rest_need(
    monkeypatch, client_id, mode, left
) -> None:
    """The usual case on the phone: a watchlist row and its sheet, then the sheet closes."""

    async def run() -> None:
        desk = Desk(monkeypatch)
        if client_id:
            await desk.ask(client_id, mode)
        await desk.ask(SHEET, "Depth")
        await desk.ask(SHEET, "Depth", 30)  # the sheet opens on five levels, then its button
        assert desk.adapter.upstox.held == {KEY: "full_d30"}
        await desk.proxy.cleanup_client(SHEET)  # the phone goes to sleep with the sheet open
        assert desk.adapter.upstox.held == ({KEY: left} if left else {})
        assert not desk.proxy._deep_screens()

    asyncio.run(run())


def test_each_screen_is_told_the_levels_it_gets(monkeypatch) -> None:
    async def run() -> None:
        desk = Desk(monkeypatch)
        assert (await desk.ask(SHEET, "Depth", 30))["depth"] == 30
        # The chart shares the key, which stays as deep as the sheet needs, and is told its own five.
        assert (await desk.ask(CHART, "Depth"))["depth"] == 5
        assert desk.adapter.upstox.held == {KEY: "full_d30"}
        # BSE sends five levels only.
        assert (await desk.ask(SHEET, "Depth", 30, SENSEX_CALL))["depth"] == 5

    asyncio.run(run())


# ---- the limits -------------------------------------------------------------------------------


def _many(monkeypatch, count: int):
    """A pool over one connection, and `count` shares it can hold."""
    keys = {(f"S{i}", "NSE"): f"NSE_EQ|S{i}" for i in range(count)}
    map_symbols(monkeypatch, keys)
    adapter = build_adapter()
    return pool_around(adapter), adapter, [symbol for symbol, _exchange in keys]


def test_at_most_50_symbols_are_held_at_30_levels_and_the_next_gets_five(monkeypatch) -> None:
    pool, adapter, symbols = _many(monkeypatch, 51)
    for symbol in symbols:
        assert pool.subscribe(symbol, "NSE", 3, 5)["status"] == "success"
    granted = [pool.subscribe(symbol, "NSE", 3, 30)["actual_depth"] for symbol in symbols]
    assert granted == [30] * 50 + [5]
    held = list(adapter.upstox.held.values())
    assert (held.count("full_d30"), held.count("full")) == (50, 1)  # the 51st keeps its five
    assert pool.subscribe("S0", "NSE", 3, 5)["actual_depth"] == 5  # one closes
    assert pool.subscribe("S50", "NSE", 3, 30)["actual_depth"] == 30
    assert list(adapter.upstox.held.values()).count("full_d30") == 50


def test_30_levels_on_a_full_connection_cost_no_other_symbol_its_place(monkeypatch, caplog) -> None:
    """Upstox counts keys in mixed modes against a smaller cap (1,500) than one mode's own. The pool
    stops at MAX_SYMBOLS_PER_WEBSOCKET, so with the shipped setting a sheet never reaches it."""
    sample = (Path(__file__).resolve().parents[3] / ".sample.env").read_text(encoding="utf-8")
    shipped = int(re.search(r"^MAX_SYMBOLS_PER_WEBSOCKET\s*=\s*'(\d+)'", sample, re.M).group(1))
    assert shipped <= min(UpstoxWebSocketClient.MODE_COMBINED_LIMITS.values())

    pool, adapter, symbols = _many(monkeypatch, shipped)
    pool.max_symbols = shipped
    *early, late = symbols
    for i, symbol in enumerate(early):
        assert pool.subscribe(symbol, "NSE", 1 + i % 3)["status"] == "success"
    assert pool.subscribe("S2", "NSE", 3, 30)["actual_depth"] == 30
    assert pool.subscribe(late, "NSE", 1)["status"] == "success"  # with the sheet open
    assert len(adapter.upstox.held) == shipped and adapter.upstox.held["NSE_EQ|S2"] == "full_d30"
    assert "cap reached" not in caplog.text
    assert pool.subscribe("S2", "NSE", 3, 5)["actual_depth"] == 5
    assert adapter.upstox.held["NSE_EQ|S2"] == "full" and len(adapter.upstox.held) == shipped


# ---- what a closed connection says ------------------------------------------------------------


def _reconnect(adapter) -> None:
    adapter.running = True
    adapter.upstox.close_socket()
    adapter.ws_client._connected = False
    adapter._on_close()
    adapter.ws_client.ws = adapter.upstox = UpstoxServer()
    adapter.ws_client._reset_modes()
    adapter.ws_client._connected = adapter.connected = True
    adapter._on_connect()


@pytest.mark.parametrize(("open_sheet", "levels"), [(True, 5), (False, 30)])
def test_only_a_close_while_30_levels_are_asked_for_reads_as_a_refusal(
    monkeypatch, open_sheet, levels
) -> None:
    """A sheet closed before its first 30-level frame, then a dropped connection an hour later: that
    is not Upstox refusing 30 levels, and the next sheet gets them."""
    pool, adapter, _symbols = _many(monkeypatch, 2)
    assert pool.subscribe("S0", "NSE", 3, 30)["actual_depth"] == 30
    if not open_sheet:
        pool.unsubscribe("S0", "NSE", 3)
    _reconnect(adapter)
    assert adapter.upstox.held == ({"NSE_EQ|S0": "full"} if open_sheet else {})
    assert pool.subscribe("S1", "NSE", 3, 30)["actual_depth"] == levels


def test_another_brokers_adapter_is_not_asked_for_a_symbol_twice() -> None:
    """Only an adapter that says it can move a key's levels is asked again (CHANGES_DEPTH)."""

    class Other:
        asked = 0

        def subscribe(self, *_args) -> dict:
            self.asked += 1
            return {"status": "success"}

    adapter = Other()
    pool = pool_around(adapter)
    for depth in (5, 30, 30):
        assert pool.subscribe("RELIANCE", "NSE", 3, depth)["status"] == "success"
    assert adapter.asked == 1
