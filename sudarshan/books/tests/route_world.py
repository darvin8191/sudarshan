"""Every route that sends, changes or cancels an order, asked as the app and as outside platforms
ask it, in each state an account can be in: Live or Analyze, Auto or Semi-Auto (v0.28.0, M6.9).

The routes, the services, the account's row, its order mode, the Live and Analyze toggle and the
Action Center's table are OpenAlgo's own. Stand-ins, which record what they were asked: the two
ends of the way, the Upstox module's calls and the sandbox's. Nothing opens a connection.

``ask`` answers what one request did: its status, its whole answer, what reached which end, and
what was left waiting in the Action Center. ``vectors/unnamed_requests.json`` holds that for every
route and state as v0.27.0 did it (``python route_world.py --write`` at that release wrote it), and
``vectors/named_requests_v0270.json`` the same for the three requests its own pages named a mode in.
"""

from __future__ import annotations

import json
import sys
from functools import cache
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__":  # the recording: the suite's own guards first (conftest.py)
    _ROOT = Path(__file__).resolve().parents[3]
    sys.path[:0] = [str(_ROOT), str(Path(__file__).resolve().parent)]
    import conftest  # noqa: F401

import restx_api  # noqa: F401 - first, as app.py does: services.place_order_service imports it back

OWNER = "account-owner"
KEY = "test-only-api-key-" + "0" * 46  # pragma: allowlist secret
TOKEN = "test-only-access-token"
X = "NIFTY29DEC2625900CE"
LOT = 65
UNNAMED = Path(__file__).parent / "vectors" / "unnamed_requests.json"
NAMED_THEN = UNNAMED.with_name("named_requests_v0270.json")

STATES = [(pipe, mode) for pipe in ("live", "analyze") for mode in ("auto", "semi_auto")]

_ORDER = {
    "strategy": "TradingView", "symbol": X, "exchange": "NFO", "action": "BUY", "quantity": LOT,
    "pricetype": "MARKET", "product": "MIS", "price": 0, "trigger_price": 0,
    "disclosed_quantity": 0,
}  # fmt: skip
_OPTION = {
    "strategy": "TradingView", "underlying": "NIFTY", "exchange": "NSE_INDEX",
    "expiry_date": "29DEC26", "offset": "ATM", "option_type": "CE", "action": "BUY",
    "quantity": LOT, "pricetype": "MARKET", "product": "MIS",
}  # fmt: skip
_GTT = {
    "strategy": "TradingView", "symbol": X, "exchange": "NFO", "trigger_type": "SINGLE",
    "action": "SELL", "product": "NRML", "quantity": LOT, "pricetype": "LIMIT", "price": 90,
    "triggerprice_sl": 91, "triggerprice_tg": 0,
}  # fmt: skip
_LEG = {"symbol": X, "exchange": "NFO", "quantity": LOT, "product": "MIS"}
_CHANGE = {
    "orderid": "261227000009", "symbol": X, "exchange": "NFO", "action": "SELL", "product": "MIS",
    "pricetype": "LIMIT", "quantity": LOT, "price": 101,
}  # fmt: skip
_OPTION_LEG = {"offset": "ATM", "option_type": "CE", "action": "BUY", "quantity": LOT}

#: route -> its body, without a mode. The app's own pages ask the first ones with a login and the
#: page's token; the rest take an API key in the body (the ticket and the baskets use two of them).
SESSION_ROUTES: dict[str, dict] = {
    "/close_position": {"symbol": X, "exchange": "NFO", "product": "MIS"},
    "/close_all_positions": {},
    "/cancel_order": {"orderid": "261227000009"},
    "/cancel_all_orders": {},
    "/modify_order": _CHANGE,
    "/cancel_gtt_order": {"trigger_id": "GTT-1"},
    "/modify_gtt_order": {"trigger_id": "GTT-1", **_GTT},
    "/scalping/api/order": {**_LEG, "action": "BUY", "lots": 1, "ltp": 100.5},
    "/scalping/api/close_leg": {**_LEG, "action": "SELL"},
    "/scalping/api/close_all": {},
    "/scalping/api/cancel_all": {},
}
KEY_ROUTES: dict[str, dict] = {
    "/api/v1/placeorder": _ORDER,
    "/api/v1/placesmartorder": {**_ORDER, "position_size": LOT},
    "/api/v1/basketorder": {
        "strategy": "TradingView",
        "orders": [{k: v for k, v in _ORDER.items() if k != "strategy"}],
    },
    "/api/v1/splitorder": {**_ORDER, "quantity": 2 * LOT, "splitsize": LOT},
    "/api/v1/optionsorder": _OPTION,
    "/api/v1/optionsmultiorder": {
        "strategy": "TradingView", "underlying": "NIFTY", "exchange": "NSE_INDEX",
        "expiry_date": "29DEC26", "legs": [_OPTION_LEG, {**_OPTION_LEG, "action": "SELL"}],
    },  # fmt: skip
    "/api/v1/modifyorder": {"strategy": "TradingView", **_CHANGE, "trigger_price": 0,
                            "disclosed_quantity": 0},
    "/api/v1/cancelorder": {"strategy": "TradingView", "orderid": "261227000009"},
    "/api/v1/cancelallorder": {"strategy": "TradingView"},
    "/api/v1/closeposition": {"strategy": "TradingView"},
    "/api/v1/placegttorder": _GTT,
    "/api/v1/modifygttorder": {"trigger_id": "GTT-1", **_GTT},
    "/api/v1/cancelgttorder": {"strategy": "TradingView", "trigger_id": "GTT-1"},
}  # fmt: skip
ROUTES = {**SESSION_ROUTES, **KEY_ROUTES}
#: The orders Semi-Auto keeps for approval, each approved in the Action Center as it was queued.
QUEUED = ("/scalping/api/order", "/api/v1/placeorder", "/api/v1/placesmartorder",
          "/api/v1/basketorder", "/api/v1/splitorder", "/api/v1/optionsorder",
          "/api/v1/optionsmultiorder", "/api/v1/placegttorder")  # fmt: skip
#: What v0.27.0's own pages name their mode in: Quick order's Buy, Exit and Exit half. A phone can
#: have that page open still when the server is on a later release.
PAGE_OF_V0270 = ("/api/v1/placeorder", "/close_position", "/scalping/api/close_leg")


class Routes:
    """The app with its order routes, one owner signed in to Upstox, and both ends recorded."""

    def __init__(self, monkeypatch):
        from leftover_world import no_outside

        from sudarshan.books import exit_guard

        no_outside(monkeypatch)
        monkeypatch.setattr(exit_guard, "EXITS", exit_guard.ExitsInFlight())
        self.monkeypatch = monkeypatch
        self.sent: list[list] = []  # [which end, the call, what it was asked]
        self.held = LOT  # what both ends hold of X in MIS, signed
        self.broker_says: dict[str, object] = {}  # a call -> its answer instead of the usual one
        self.on_send = lambda call: None  # runs as an order reaches either end
        self._account()
        self._ends()
        self.client = self._app().test_client()
        with self.client.session_transaction() as session:
            session["user"] = OWNER
            session["broker"] = "upstox"
            session["logged_in"] = True

    # -- the account ----------------------------------------------------------------------------
    def _account(self) -> None:
        from database import action_center_db, auth_db, settings_db
        from database.latency_db import init_latency_db

        init_latency_db()
        settings_db.init_db()
        for module in (auth_db, action_center_db):
            module.Base.metadata.create_all(module.engine)
        if auth_db.ApiKeys.query.filter_by(user_id=OWNER).first() is None:  # a slow hash: kept
            self.forget()
            auth_db.upsert_api_key(OWNER, KEY)
        auth_db.Auth.query.delete()
        auth_db.db_session.add(
            auth_db.Auth(name=OWNER, auth=auth_db.encrypt_token(TOKEN), broker="upstox")
        )
        auth_db.db_session.commit()
        for name in ("auth_cache", "feed_token_cache", "broker_cache"):
            vars(auth_db)[name].clear()
        self.rest()

    @classmethod
    def rest(cls) -> None:
        """The app Live and in Auto, nothing waiting: what each test starts from."""
        from database import action_center_db, auth_db, settings_db

        action_center_db.PendingOrder.query.delete()
        action_center_db.db_session.commit()
        settings_db.set_analyze_mode(False)
        auth_db.ApiKeys.query.filter_by(user_id=OWNER).update({"order_mode": "auto"})
        auth_db.db_session.commit()
        vars(auth_db)["order_mode_cache"].clear()
        for module in (auth_db, action_center_db, settings_db):
            module.db_session.remove()

    @classmethod
    def forget(cls) -> None:
        """No account and no contract at all: what the next file of tests starts from."""
        from database import auth_db

        cls._contract(listed=False)
        for model in (auth_db.Auth, auth_db.ApiKeys):
            model.query.delete()
        auth_db.db_session.commit()
        for name in ("auth_cache", "feed_token_cache", "broker_cache", "verified_api_key_cache",
                     "invalid_api_key_cache"):  # fmt: skip
            vars(auth_db)[name].clear()
        cls.rest()

    def switch(self, pipe: str | None = None, mode: str | None = None) -> None:
        """The two switches, with the functions the app's own pages call."""
        from database import auth_db, settings_db

        if pipe is not None:
            settings_db.set_analyze_mode(pipe == "analyze")
        if mode is not None:
            assert auth_db.update_order_mode(OWNER, mode)

    # -- the two ends ---------------------------------------------------------------------------
    def _note(self, end: str, call: str, asked: object) -> None:
        self.on_send(call)
        if isinstance(asked, dict):
            asked = {key: value for key, value in sorted(asked.items()) if key != "apikey"}
        self.sent.append([end, call, asked])

    def _number(self) -> str:
        return f"26122700{len(self.sent):04d}"

    def _ends(self) -> None:
        import broker.upstox.api.gtt_api as gtt_api
        import broker.upstox.api.order_api as order_api
        import services.option_symbol_service as option_symbols
        import services.options_multiorder_service as multi
        import services.order_router_service as router
        import services.place_options_order_service as options
        import services.quotes_service as quotes
        import services.sandbox_service as sandbox
        import utils.session as session_utils
        from sudarshan.books import surface_exits
        from utils.event_bus import bus

        patch = self.monkeypatch.setattr
        patch(bus, "publish", lambda event: None)
        patch(router, "emit_from_any_thread", lambda *args, **kwargs: None)
        patch("extensions.socketio.emit", lambda *args, **kwargs: None)
        patch("services.orderstatus_service.get_order_status",
              lambda **kwargs: (True, {"data": {"status": "open"}}, 200))  # fmt: skip
        patch(session_utils, "is_session_valid", lambda: True)
        patch("limiter.limiter.enabled", False)
        said = lambda call, usual: self.broker_says.get(call, usual)  # noqa: E731
        ok = SimpleNamespace(status=200)

        def place(data, auth):
            self._note("upstox", "place_order_api", data)
            order = self._number()
            answer = said("place_order_api", (ok, {"status": "success"}, order))
            if isinstance(answer, BaseException):
                raise answer
            return answer

        def smart(data, auth):
            self._note("upstox", "place_smartorder_api", data)
            return said("place_smartorder_api", (ok, {"status": "success"}, self._number()))

        def every(api_key, auth):
            self._note("upstox", "close_all_positions", None)
            return said("close_all_positions", ({"status": "success", "message": "ok"}, 200))

        def cancel(orderid, auth, keep_words=False):
            self._note("upstox", "cancel_order", orderid)
            return said("cancel_order", ({"status": "success", "orderid": orderid}, 200))

        def cancel_all(data, auth):
            self._note("upstox", "cancel_all_orders_api", None)
            return said("cancel_all_orders_api", (["261227000009"], [], [], {}))

        def modify(data, auth):
            self._note("upstox", "modify_order", data)
            return said("modify_order", ({"status": "success", "orderid": data["orderid"]}, 200))

        def gtt(name, answer):
            def call(data, auth):
                self._note("upstox", name, data)
                return said(name, answer)

            return call

        for name, call in (
            ("place_order_api", place), ("place_smartorder_api", smart),
            ("close_all_positions", every), ("cancel_order", cancel),
            ("cancel_all_orders_api", cancel_all), ("modify_order", modify),
        ):  # fmt: skip
            patch(order_api, name, call)
        patch(gtt_api, "place_gtt_order", gtt("place_gtt_order", (ok, {}, "GTT-1")))
        for name in ("modify_gtt_order", "cancel_gtt_order"):
            patch(gtt_api, name, gtt(name, ({"status": "success", "trigger_id": "GTT-1"}, 200)))

        def boxed(call, answer, at=0):
            def asked(*args, **kwargs):
                self._note("sandbox", call, args[at] if at is not None else None)
                body = answer() if callable(answer) else answer
                return True, {"status": "success", "mode": "analyze", **body}, 200

            return asked

        order = lambda: {"orderid": self._number()}  # noqa: E731
        for call, answer, at in (
            ("sandbox_place_order", order, 0), ("sandbox_place_smart_order", order, 0),
            ("sandbox_close_position", {"message": "Closed"}, 0),
            ("sandbox_cancel_order", {"orderid": "261227000009"}, 0),
            ("sandbox_modify_order", {"orderid": "261227000009"}, 0),
            ("sandbox_cancel_all_orders", {"canceled_orders": ["261227000009"],
                                           "failed_cancellations": []}, None),
            ("sandbox_place_gtt_order", {"trigger_id": "GTT-1"}, 0),
            ("sandbox_modify_gtt_order", {"trigger_id": "GTT-1"}, 1),
            ("sandbox_cancel_gtt_order", {"trigger_id": "GTT-1"}, 0),
        ):  # fmt: skip
            patch(sandbox, call, boxed(call, answer, at))

        # What is held, as each end's own books say it.
        def row():
            held = {"symbol": X, "exchange": "NFO", "product": "MIS", "quantity": self.held}
            return [{**held, "average_price": 100.0, "ltp": 101.0, "pnl": 0}]

        patch("services.positionbook_service.get_positionbook",
              lambda **kwargs: (True, {"status": "success", "data": row()}, 200))  # fmt: skip
        patch(surface_exits, "upstox_book",
              lambda *args: surface_exits.Book(statuses={}, held=self.held))  # fmt: skip
        patch(surface_exits, "upstox_books",
              lambda *args: [surface_exits.Book(statuses={}, held=self.held) for _ in args[2]])  # fmt: skip
        patch(surface_exits, "REFUSALS", surface_exits._Refusals())
        patch(sandbox, "sandbox_get_positions",
              lambda *args: (True, {"status": "success", "data": row()}, 200))  # fmt: skip
        patch(sandbox, "sandbox_get_orderbook",
              lambda *args: (True, {"status": "success", "data": {"orders": []}}, 200))  # fmt: skip

        contract = {"symbol": X, "exchange": "NFO", "underlying_ltp": 25900.0}
        found = lambda *args, **kwargs: (True, dict(contract), 200)  # noqa: E731
        for module in (option_symbols, options, multi):
            patch(module, "get_option_symbol", found)
        price = lambda *a, **k: (True, {"data": {"ltp": 100.0}}, 200)  # noqa: E731
        for module in (quotes, multi):
            patch(module, "get_quotes", price)
        patch(quotes, "get_multiquotes", lambda *a, **k: (True, {"results": []}, 200))
        patch("database.qty_freeze_db.get_freeze_qty_for_option", lambda *args: 1755)
        self._contract()

    @staticmethod
    def _contract(listed: bool = True) -> None:
        """The one contract in OpenAlgo's own instrument list, which the scalping routes ask, and
        in the scalping terminal's; ``listed`` False: in neither again."""
        from database import scalping_db
        from database import symbol as master

        master.init_db()
        scalping_db.init_db()
        master.SymToken.query.filter_by(symbol=X).delete()
        if listed:
            master.db_session.add(master.SymToken(
                symbol=X, brsymbol=X, name="NIFTY", exchange="NFO", brexchange="NSE_FO",
                token="NSE_FO|1001", expiry="29-DEC-26", strike=25900.0, lotsize=LOT,
                instrumenttype="CE", tick_size=0.05,
            ))  # fmt: skip
        master.db_session.commit()
        master.db_session.remove()
        for mode in ("live", "analyze"):
            scalping_db.clear_tracked_symbols(mode=mode)
            if listed:
                scalping_db.track_symbol(X, "NFO", "MIS", mode=mode)

    @staticmethod
    @cache
    def _app():
        from flask import Flask
        from flask_wtf.csrf import CSRFProtect

        import blueprints.orders as orders
        import blueprints.scalping as scalping

        app = Flask("sudarshan-route-world")
        app.secret_key = "test-only-secret-key-" + "2" * 32  # pragma: allowlist secret
        app.config.update(TESTING=False, WTF_CSRF_ENABLED=False, PROPAGATE_EXCEPTIONS=False)
        CSRFProtect(app)
        app.register_blueprint(orders.orders_bp)
        app.register_blueprint(scalping.scalping_bp)
        app.register_blueprint(restx_api.api_v1_bp)
        return app

    # -- asking ---------------------------------------------------------------------------------
    def waiting(self) -> list[list]:
        """What waits in the Action Center, oldest first: its kind, and the order as kept."""
        from database.action_center_db import PendingOrder, db_session

        db_session.remove()
        rows = PendingOrder.query.filter_by(user_id=OWNER, status="pending").order_by("id")
        return [[row.api_type, json.loads(row.order_data)] for row in rows]

    def post(self, path: str, **more):
        """The route's own body with ``more`` in it, posted; the response as it came."""
        body = {**ROUTES.get(path, {}), **more}
        if path.startswith("/api/v1/"):
            body["apikey"] = KEY
        return self.client.post(path, json=body)

    def ask(self, path: str, **more) -> dict:
        """What one request did. The answer is kept as the bytes that went out."""
        self.sent.clear()
        before = self.waiting()
        response = self.post(path, **more)
        return {
            "status": response.status_code,
            "answer": response.get_data(as_text=True).strip(),
            "sent": json.loads(json.dumps(self.sent, default=str)),
            "waiting": self.waiting()[len(before) :],
        }


def did(monkeypatch, what: str, pipe: str, mode: str, **more) -> dict:
    """What one route did in one state with no mode named, or with ``more`` in its body;
    ``approve <route>``: what the approval of the order that route left waiting did."""
    world = Routes(monkeypatch)
    try:
        world.switch(pipe, mode)
        if not what.startswith("approve "):
            return world.ask(what, **more)
        number = world.post(what.removeprefix("approve ")).get_json()["pending_order_id"]
        return world.ask(f"/action-center/approve/{number}")
    finally:
        world.rest()


#: Everything ``vectors/unnamed_requests.json`` holds: (what, Live or Analyze, the order mode).
CASES = [(route, *state) for route in ROUTES for state in STATES] + [
    (f"approve {route}", pipe, "semi_auto") for route in QUEUED for pipe in ("live", "analyze")
]


def record(monkeypatch) -> dict:
    """Every case: ``{route: {"live auto": {...}, ...}}``."""
    found: dict[str, dict] = {}
    for what, pipe, mode in CASES:
        found.setdefault(what, {})[f"{pipe} {mode}"] = did(monkeypatch, what, pipe, mode)
    return found


def _written() -> None:
    import pytest

    with pytest.MonkeyPatch.context() as monkeypatch:
        found = record(monkeypatch)
        named = {
            route: {f"{pipe} {mode}": did(monkeypatch, route, pipe, mode, expected_mode=pipe)
                    for pipe, mode in STATES}
            for route in PAGE_OF_V0270
        }  # fmt: skip
        Routes.forget()
    if "--write" in sys.argv:
        for path, each in ((UNNAMED, found), (NAMED_THEN, named)):
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(each, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    for route, states in found.items():
        for state, one in states.items():
            went = ", ".join(f"{end}:{call}" for end, call, _asked in one["sent"]) or "nothing"
            left = ", ".join(kind for kind, _order in one["waiting"]) or "-"
            print(f"{route:28} {state:18} {one['status']} sent={went} waiting={left}")
            print(f"{'':28} {one['answer'][:200]}")


if __name__ == "__main__":
    _written()
