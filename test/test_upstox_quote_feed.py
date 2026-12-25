"""Upstox V3 feed: merged quote fields, previous close, ltt and per-key mode.

Ticks are in the MessageToDict shape the client hands the adapter (int64 as
strings, proto3 defaults omitted), following upstox-api-docs/21a. Publish and
the websocket client are mocked.

SUDARSHAN: these cases came with upstream's rewrite of the Upstox adapter
(e2e31e91). The fork keeps its own adapter (M11.3 payload, M18.2 one mode per
key), whose field contract sudarshan/proxy/tests/test_upstox_feed_payloads.py
pins. Each case here runs against the fork's adapter where the two agree, with
the fork's names where only the names differ:
- a day field the adapter has not seen yet reads 0, never an intraday
  candle's figure (upstream leaves it out);
- a trade's quantity goes out with the tick that reports the trade and is 0
  on any other (upstream repeats it);
- a key is narrowed to its lower mode with change_mode, one mode per key.
Since v0.26.0 the book, the average price, the total quantities and open
interest are merged from earlier ticks as upstream's are, and ltt and
last_quantity are sent beside the fork's own names.
One case contradicts a fork decision and is replaced by a pointer: see
test_a_failed_mode_change_on_unsubscribe_is_reported at the end.
"""

import json
import logging
import threading
from unittest.mock import MagicMock, patch

import pytest

# websocket_proxy first: it imports the adapters in an order that avoids the
# broker package's import cycle.
import websocket_proxy  # noqa: F401
from broker.upstox.streaming import sudarshan_payload
from broker.upstox.streaming.upstox_adapter import UpstoxWebSocketAdapter

KEY = "NSE_FO|45450"


@pytest.fixture
def adapter():
    """Adapter without __init__: no broker session, no ZMQ socket, no websocket."""
    ad = UpstoxWebSocketAdapter.__new__(UpstoxWebSocketAdapter)
    ad.logger = logging.getLogger("test_upstox_quote_feed")
    ad.lock = threading.Lock()
    ad.subscriptions = {}
    ad.subscription_queue = []
    ad.batch_timer = None
    ad._batch_generation = 0
    ad._snapshots = {}
    # SUDARSHAN: the fork adapter's own state (M11.3, M18.2).
    ad._last_ltpc = {}
    ad._day_carry = sudarshan_payload.DayCarry()
    ad.market_status = {}
    ad.connected = True
    ad.running = True
    ad.batch_delay = 60
    ad._start_batch_timer = lambda: None
    ad._depth_downgrade_warned = False
    ad._d30_pending = False
    ad._d30_confirmed = False
    ad._d30_refused = False
    ad.ws_client = MagicMock()
    ad.ws_client._connected = True
    ad.ws_client.subscribe.return_value = True
    ad.ws_client.unsubscribe.return_value = True
    ad.published = []
    ad.publish_market_data = lambda topic, data: ad.published.append((topic, data))
    return ad


def _add_sub(ad, mode, symbol="NIFTY28NOV2423000CE", exchange="NFO"):
    ad.subscriptions[f"{symbol}_{exchange}_{mode}"] = {
        "symbol": symbol,
        "exchange": exchange,
        "mode": mode,
        "depth_level": 5,
        "token": "45450",
        "instrument_key": KEY,
    }


FULL_TICK = {
    "fullFeed": {
        "marketFF": {
            "ltpc": {"ltp": 219.3, "ltt": "1740729552723", "ltq": "75", "cp": 494.05},
            "marketLevel": {
                "bidAskQuote": [
                    {"bidQ": "150", "bidP": 219.25, "askQ": "75", "askP": 219.4},
                    {"bidQ": "300", "bidP": 219.2, "askQ": "225", "askP": 219.45},
                ]
            },
            "marketOHLC": {
                "ohlc": [
                    {
                        "interval": "1d",
                        "open": 480.0,
                        "high": 495.0,
                        "low": 210.0,
                        "close": 219.3,
                        "vol": "1234500",
                        "ts": "1740681000000",
                    },
                    {
                        "interval": "I1",
                        "open": 219.0,
                        "high": 219.5,
                        "low": 218.9,
                        "close": 219.3,
                        "vol": "4500",
                        "ts": "1740729480000",
                    },
                ]
            },
            "atp": 301.5,
            "vtt": "1234575",
            "oi": 98765.0,
            "tbq": 50000.0,
            "tsq": 60000.0,
        }
    }
}


def _feed(ad, tick, ts="1740729566039"):
    ad._on_market_data({"type": "live_feed", "feeds": {KEY: tick}, "currentTs": ts})
    return ad.published[-1][1]


def test_quote_close_is_previous_close_and_ltt_from_ltpc(adapter):
    _add_sub(adapter, 2)
    data = _feed(adapter, FULL_TICK)

    assert data["close"] == 494.05  # ltpc.cp, not today's candle close (= ltp)
    assert data["open"] == 480.0
    assert data["high"] == 495.0
    assert data["low"] == 210.0
    assert data["volume"] == 1234575  # vtt, volume traded today
    assert data["ltt"] == 1740729552723
    assert data["last_trade_time"] == 1740729552723
    assert data["last_quantity"] == 75
    assert data["last_trade_quantity"] == 75


def test_intraday_candle_never_stands_in_for_the_day_candle(adapter):
    _add_sub(adapter, 2)
    tick = {
        "fullFeed": {
            "marketFF": {
                "ltpc": {"ltp": 219.3, "ltt": "1740729552723", "cp": 494.05},
                "marketOHLC": {
                    "ohlc": [
                        {
                            "interval": "I1",
                            "open": 219.0,
                            "high": 219.5,
                            "low": 218.9,
                            "close": 219.3,
                            "vol": "4500",
                            "ts": "1740729480000",
                        }
                    ]
                },
            }
        }
    }
    data = _feed(adapter, tick)
    # SUDARSHAN: a day field not seen yet reads 0 in the fork's payload, never the intraday
    # candle's 219.0, 219.5, 218.9 or 4500.
    for key in ("open", "high", "low", "volume"):
        assert data.get(key, 0) == 0


def test_incremental_tick_keeps_merged_quote_fields(adapter):
    _add_sub(adapter, 2)
    _feed(adapter, FULL_TICK)
    # Next packet carries only a new trade.
    data = _feed(
        adapter,
        {
            "fullFeed": {
                "marketFF": {
                    "ltpc": {"ltp": 219.5, "ltt": "1740729553000", "ltq": "25", "cp": 494.05}
                }
            }
        },
    )

    assert data["ltp"] == 219.5
    assert data["open"] == 480.0
    assert data["average_price"] == 301.5
    assert data["total_buy_quantity"] == 50000
    assert data["total_sell_quantity"] == 60000
    assert data["volume"] == 1234575
    assert data["ltt"] == 1740729553000


def test_depth_payload_carries_quote_fields(adapter):
    _add_sub(adapter, 3)
    _feed(adapter, FULL_TICK)
    # A packet that only updates the book.
    data = _feed(
        adapter,
        {
            "fullFeed": {
                "marketFF": {
                    "marketLevel": {
                        "bidAskQuote": [{"bidQ": "10", "bidP": 219.3, "askQ": "20", "askP": 219.5}]
                    }
                }
            }
        },
    )

    assert data["ltp"] == 219.3
    assert data["close"] == 494.05
    assert data["open"] == 480.0
    assert data["volume"] == 1234575
    assert data["average_price"] == 301.5
    assert data["total_buy_quantity"] == 50000
    # SUDARSHAN: a level also says how many orders it holds (0 when Upstox does not say).
    best_bid, best_ask = data["depth"]["buy"][0], data["depth"]["sell"][0]
    assert (best_bid["price"], best_bid["quantity"]) == (219.3, 10)
    assert (best_ask["price"], best_ask["quantity"]) == (219.5, 20)


def test_ltpc_subscribe_does_not_downgrade_a_full_key(adapter):
    _add_sub(adapter, 2)
    _add_sub(adapter, 1)
    adapter.subscription_queue = list(adapter.subscriptions.values())
    adapter._process_batch_subscriptions()

    sent = [call.args for call in adapter.ws_client.subscribe.call_args_list]
    assert sent == [([KEY], "full")]


def test_unsubscribing_one_mode_keeps_the_key_for_the_other(adapter):
    _add_sub(adapter, 2)
    _add_sub(adapter, 1)
    token_info = {"token": "45450", "brexchange": "NSE_FO"}
    with patch(
        "broker.upstox.streaming.upstox_adapter.SymbolMapper.get_token_from_symbol",
        return_value=token_info,
    ):
        adapter.unsubscribe("NIFTY28NOV2423000CE", "NFO", 2)
        adapter.ws_client.unsubscribe.assert_not_called()
        # SUDARSHAN M18.2: narrowed in place, one mode per key, never dropped in between.
        adapter.ws_client.change_mode.assert_called_once_with([KEY], "ltpc")

        adapter.unsubscribe("NIFTY28NOV2423000CE", "NFO", 1)
        adapter.ws_client.unsubscribe.assert_called_once_with([KEY])
    assert adapter.subscriptions == {}


def test_client_moves_a_key_between_modes():
    from broker.upstox.streaming.upstox_client import UpstoxWebSocketClient

    client = UpstoxWebSocketClient.__new__(UpstoxWebSocketClient)
    client.logger = logging.getLogger("test_upstox_quote_feed")
    client._connected = True
    client.ws = MagicMock()
    client._subscriptions = set()
    client._keys_by_mode = {}
    client._modes_lock = threading.Lock()  # SUDARSHAN M18.2

    assert client.subscribe([KEY], "ltpc")
    assert client.subscribe([KEY], "full")
    assert client._keys_by_mode == {"full": {KEY}}
    # Back down to ltpc once the full subscriber leaves: must be sent, not deduplicated.
    assert client.subscribe([KEY], "ltpc")
    assert client.ws.send.call_count == 3
    assert client._keys_by_mode == {"ltpc": {KEY}}


# --- review follow-ups ---------------------------------------------------------


def _client():
    from broker.upstox.streaming.upstox_client import UpstoxWebSocketClient

    client = UpstoxWebSocketClient.__new__(UpstoxWebSocketClient)
    client.logger = logging.getLogger("test_upstox_quote_feed")
    client._connected = True
    client.ws = MagicMock()
    client._subscriptions = set()
    client._keys_by_mode = {}
    client._modes_lock = threading.Lock()  # SUDARSHAN M18.2
    return client


def test_an_emptied_mode_does_not_trigger_the_combined_cap():
    """Moving every key out of a mode must not leave the connection counted
    as multi-mode, which would cap later subscribes at the combined limit."""
    client = _client()
    assert client.subscribe([KEY], "ltpc")
    assert client.subscribe([KEY], "full")  # the only ltpc key moves to full
    assert client.subscribe([KEY], "ltpc")  # and back: full is now empty

    many = [f"NSE_EQ|K{i}" for i in range(client.DEFAULT_MODE_COMBINED_LIMIT + 10)]
    keys, dropped = client._enforce_key_limits(many, "ltpc")
    limit = client.MODE_KEY_LIMITS.get("ltpc", client.DEFAULT_MODE_KEY_LIMIT)
    assert len(keys) == min(len(many), limit - 1)
    assert dropped == len(many) - len(keys)


def test_a_failed_mode_change_on_unsubscribe_is_reported():
    """SUDARSHAN: upstream reports a failed mode change on unsubscribe as an error from the
    adapter and keeps the record for a retry. The fork decides this one level up: the pool
    keeps the higher mode owned and answers DOWNGRADE_FAILED
    (sudarshan/proxy/tests/test_upstox_feed_payloads.py,
    test_a_refused_downgrade_leaves_the_higher_mode_owned), and the adapter's own answer for a
    record already gone stays success, on purpose (M18.2). That test is the contract."""
    from pathlib import Path

    fork_tests = Path(__file__).resolve().parents[1] / "sudarshan" / "proxy" / "tests"
    source = (fork_tests / "test_upstox_feed_payloads.py").read_text(encoding="utf-8")
    assert "def test_a_refused_downgrade_leaves_the_higher_mode_owned(" in source


# --- 30-level depth -------------------------------------------------------------


def _subscribe(ad, symbol, exchange="NSE", mode=3, depth=30):
    with patch(
        "broker.upstox.streaming.upstox_adapter.SymbolMapper.get_token_from_symbol",
        return_value={"token": symbol, "brexchange": f"{exchange}_SEG"},
    ):
        return ad.subscribe(symbol, exchange, mode, depth)


def _levels(count):
    return [
        {"bidQ": "10", "bidP": 100.0 - i, "askQ": "20", "askP": 101.0 + i} for i in range(count)
    ]


@pytest.mark.parametrize("exchange", ["NSE", "NFO"])
def test_depth_30_uses_full_d30_and_publishes_30_levels(adapter, exchange):
    result = _subscribe(adapter, "SBIN", exchange)
    adapter._process_batch_subscriptions()

    key = f"{exchange}_SEG|SBIN"
    assert result["actual_depth"] == 30
    adapter.ws_client.subscribe.assert_called_once_with([key], "full_d30")

    tick = {
        "requestMode": "full_d30",
        "fullFeed": {"marketFF": {"marketLevel": {"bidAskQuote": _levels(30)}}},
    }
    adapter._on_market_data({"feeds": {key: tick}, "currentTs": "1"})
    depth = adapter.published[-1][1]["depth"]
    assert len(depth["buy"]) == 30
    assert len(depth["sell"]) == 30
    assert depth["buy"][29]["price"] == 71.0
    assert depth["sell"][29]["price"] == 130.0


@pytest.mark.parametrize(
    ("exchange", "depth"), [("NSE", 5), ("BSE", 30), ("BFO", 30), ("MCX", 30), ("CDS", 30)]
)
def test_other_depth_requests_stay_on_full(adapter, exchange, depth):
    result = _subscribe(adapter, "SBIN", exchange, depth=depth)
    adapter._process_batch_subscriptions()

    assert result["actual_depth"] == 5
    adapter.ws_client.subscribe.assert_called_once_with([f"{exchange}_SEG|SBIN"], "full")


def test_symbol_past_the_50th_gets_5_levels_until_one_is_freed(adapter):
    granted = [_subscribe(adapter, f"S{i}")["actual_depth"] for i in range(51)]
    assert granted == [30] * 50 + [5]

    with patch(
        "broker.upstox.streaming.upstox_adapter.SymbolMapper.get_token_from_symbol",
        return_value={"token": "S0", "brexchange": "NSE_SEG"},
    ):
        adapter.unsubscribe("S0", "NSE", 3)
    assert _subscribe(adapter, "S51")["actual_depth"] == 30


def test_leaving_depth_30_returns_the_key_to_full_for_quote(adapter):
    """SUDARSHAN: the fork narrows a key with change_mode (M18.2), where upstream subscribes
    it again in the lower mode."""
    _subscribe(adapter, "SBIN", mode=2)
    _subscribe(adapter, "SBIN")
    adapter.ws_client.mode_of.return_value = "full_d30"
    with patch(
        "broker.upstox.streaming.upstox_adapter.SymbolMapper.get_token_from_symbol",
        return_value={"token": "SBIN", "brexchange": "NSE_SEG"},
    ):
        adapter.unsubscribe("SBIN", "NSE", 3)
    adapter.ws_client.change_mode.assert_called_once_with(["NSE_SEG|SBIN"], "full")
    adapter.ws_client.unsubscribe.assert_not_called()


def test_a_close_before_any_30_level_tick_falls_back_to_full(adapter):
    """SUDARSHAN: the second close in a row, not the first, which can be the network (M18.2)."""
    _subscribe(adapter, "SBIN")
    adapter._process_batch_subscriptions()
    adapter._on_close()
    adapter._on_connect()
    adapter.ws_client.subscribe.assert_called_with(["NSE_SEG|SBIN"], "full_d30")
    adapter._on_close()
    adapter.ws_client.subscribe.reset_mock()

    adapter._on_connect()
    adapter.ws_client.subscribe.assert_called_once_with(["NSE_SEG|SBIN"], "full")
    assert _subscribe(adapter, "TCS")["actual_depth"] == 5


def test_our_own_disconnect_is_not_read_as_a_refusal(adapter):
    _subscribe(adapter, "SBIN")
    adapter._process_batch_subscriptions()
    adapter.running = False
    adapter._on_close()
    assert _subscribe(adapter, "TCS")["actual_depth"] == 30


def test_a_close_after_30_level_ticks_keeps_depth_30(adapter):
    _subscribe(adapter, "SBIN")
    adapter._process_batch_subscriptions()
    adapter._on_market_data({"feeds": {"NSE_SEG|SBIN": {"requestMode": "full_d30"}}})
    adapter._on_close()
    adapter.ws_client.subscribe.reset_mock()

    adapter._on_connect()
    adapter.ws_client.subscribe.assert_called_once_with(["NSE_SEG|SBIN"], "full_d30")


def test_client_sends_full_before_full_d30():
    client = _client()
    assert client.subscribe([KEY], "full_d30")
    sent = [json.loads(call.args[0])["data"]["mode"] for call in client.ws.send.call_args_list]
    assert sent == ["full", "full_d30"]
    assert client._keys_by_mode == {"full_d30": {KEY}}
