"""The server's watch of the scalping terminal's stops, over one of `approvals_world.py`'s worlds.

One stop is set on the contract, saved and watched as in the app, and a price is given by hand. What the
owner is told and what the pages are sent is kept; nothing leaves the machine.
"""

from __future__ import annotations

import threading

from approvals_world import CONTRACT, KEY, LOT, PRICE

#: What is set on a long position, that the price of 100 hits, and what the owner reads of it.
KINDS = {
    "a stop": ({"initial_sl": 101.0, "current_sl": 101.0}, "stop", "was hit"),
    "a target": (
        {"initial_sl": 50.0, "current_sl": 50.0, "target": 99.0},
        "target",
        "was reached",
    ),
    "a trail": (
        {"initial_sl": 90.0, "current_sl": 102.0, "trailing_enabled": True, "trailing_step": 3.0},
        "trailing stop",
        "was hit",
    ),
}
WHERE = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML"}
STOP_KEY = f"NFO:{CONTRACT}:NRML"


class Feed:
    """A connected feed: what is subscribed on it, and the watch's calls registered on it."""

    alive = connected = True

    def __init__(self) -> None:
        self.on: set[str] = set()
        self.callbacks: dict[str, list] = {}
        self.says: list[dict] = []
        self.refuses: set[str] = set()

    def subscribe(self, symbols, mode="LTP") -> dict:
        """As the real client answers (services/websocket_client.py): it never raises, and names
        each symbol it took. ``says``: the answers of the next calls that take nothing."""
        if self.says:
            return self.says.pop(0)
        took = [each for each in symbols if each["symbol"] not in self.refuses]
        self.on |= {each["symbol"] for each in took}
        rows = [
            {**each, "mode": mode, "status": "success" if each in took else "error"}
            for each in symbols
        ]
        status = "success" if len(took) == len(symbols) else ("partial" if took else "error")
        return {"status": status, "subscriptions": rows, "mode": mode}

    def unsubscribe(self, symbols, mode="LTP") -> None:
        self.on -= {each["symbol"] for each in symbols}

    def register_callback(self, kind, call) -> None:
        self.callbacks.setdefault(kind, []).append(call)


class Looks:
    """The waits between two looks at a close that went out (``stop_done``): none of them lasts, and after
    ``left`` of them the app stops. ``between``: what happens in the next ones, one each."""

    def __init__(self, left: int = 3) -> None:
        self.left, self.waited, self.between = left, [], []

    def wait(self, seconds: float) -> bool:
        self.waited.append(seconds)
        if self.between:
            self.between.pop(0)()
        self.left -= 1
        return self.left < 0

    def is_set(self) -> bool:
        """Asked instead of ``wait`` under eventlet, where the waits are real (real_threading.wait_for)."""
        return False

    def set(self) -> None: ...
    def clear(self) -> None: ...


class Watch:
    """The server's watch with one stop set on the contract; a tick's exit runs before it returns."""

    def __init__(self, world, kind: str = "a stop", side: str = "BUY", **more):
        import extensions
        from database.scalping_db import get_active_sl_states, upsert_sl_state
        from services import scalping_risk_monitor_service as service
        from sudarshan.books import scalp_stops
        from sudarshan.guard import gate

        self.world, self.told, self.events, self.feed = world, [], [], Feed()
        self.looks = Looks()
        self.monitor, self.key = service.ScalpingRiskMonitor(), STOP_KEY
        patch = world.monkeypatch.setattr
        self.stop = {
            **WHERE, "mode": world.pipe, "side": side, "quantity": LOT, "entry_price": 98.0,
            **KINDS[kind][0], **more,
        }  # fmt: skip
        assert upsert_sl_state(self.stop)
        [saved] = get_active_sl_states(mode=world.pipe)
        for name, value in (
            ("_states", {self.key: saved}), ("_exit_inflight", set()), ("_last_exit_attempt", {}),
            ("_last_persist", {}), ("_last_emit", {}), ("_ws", self.feed), ("_subscribed", set()),
            ("_cleared", {}), ("_syncs_in_flight", {}), ("_sync_again", False),
            ("_unwatched_told", set()), ("_stops_read", True), ("_stopping", self.looks),
        ):  # fmt: skip
            patch(self.monitor, name, value)
        patch(service, "EXIT_RETRY_COOLDOWN_SEC", 0.0)
        patch(scalp_stops, "SETTLES_S", 0.0)  # set long ago, unless a test says otherwise
        patch(self.monitor, "_dispatch_exit", self.monitor._exit_and_after)
        patch(self.monitor, "_resolve_auth", lambda: (KEY, None, None))  # as it answers
        patch(self.monitor, "_emit_update", lambda *args, **kwargs: None)
        # Asked for from here on it runs at once, not on a thread of its own.
        patch(self.monitor, "request_sync", self.monitor.sync)
        patch(gate, "_tell_owner", self.told.append)
        patch(extensions, "emit_from_any_thread", lambda *event: self.events.append(event))

    def tick(self, price: float = PRICE) -> None:
        self.world.fresh()
        at = {"symbol": CONTRACT, "exchange": "NFO", "mode": "LTP", "data": {"ltp": price}}
        self.monitor._on_tick({"type": "market_data", **at})

    def saved(self) -> list[dict]:
        """The stops saved in the world's mode."""
        from database.scalping_db import get_active_sl_states

        return get_active_sl_states(mode=self.world.pipe)

    def set(self) -> bool:
        """Whether a stop is still set, in the database and in the watch: never in one alone."""
        saved = bool(self.saved())
        assert saved == (self.key in self.monitor._states)
        return saved

    def set_another(self, **more) -> dict:
        """He sets another stop on the same position, as the page's route saves it."""
        from database.scalping_db import upsert_sl_state
        from sudarshan.books import scalp_stops

        other = {**self.stop, "initial_sl": 97.0, "current_sl": 97.0, "target": 0.0, **more}
        with scalp_stops.ACTS.writing(other):
            saved = upsert_sl_state(other)
            scalp_stops.ACTS.note(saved)
        self.monitor.request_sync()
        return other

    def remove(self) -> None:
        """He removes the stop, as the page's route does: saved at once, watched until a sync."""
        from database.scalping_db import delete_sl_state
        from sudarshan.books import scalp_stops

        with scalp_stops.ACTS.writing(self.stop):
            assert delete_sl_state(CONTRACT, "NFO", "NRML", mode=self.world.pipe)
            scalp_stops.ACTS.note(self.stop, removed=True)


def together(*calls) -> list[BaseException]:
    """Run ``calls`` at the same moment, each on a thread of its own; what they raised."""
    ready, raised = threading.Barrier(len(calls)), []

    def run(call) -> None:
        try:
            ready.wait(30)
            call()
        except BaseException as error:  # the test's own assert says it
            raised.append(error)

    threads = [threading.Thread(target=run, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not any(thread.is_alive() for thread in threads)
    return raised


def waiting(world) -> list:
    return [order for _kind, order in world.waiting()]


def hold_and_watch(world, mode: str, kind: str = "a stop", held: int = LOT, **more) -> Watch:
    world.hold(held)
    world.sent_now()
    world.switch(world.pipe, mode)
    return Watch(world, kind, **more)
