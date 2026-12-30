"""Everything the intake reads from, or hands to, the rest of the app (M12.1).

One object, so the intake itself stays a sequence of decisions and a test can stand a fake desk in
its place: no test here reaches Upstox, NSE, TradingView or Telegram. Every import of OpenAlgo's
order code is inside the method that needs it, so a request that is refused early (the flag off, a
link nobody made) imports none of it.

Nothing here starts a thread, a timer or a loop.
"""

from __future__ import annotations

import math
import os
import time
from datetime import UTC, datetime
from typing import Any

from utils.logging import get_logger

from . import hours

logger = get_logger(__name__)

SENDERS_ENV = "SUDARSHAN_AUTOMATION_SENDERS"
#: TradingView's published sender addresses ("About webhooks").
TRADINGVIEW = ("52.89.214.238", "34.212.75.30", "54.218.53.128", "52.32.178.7")
#: Said when the day's broker login is gone (or the API key is no longer the owner's).
NO_SESSION = "The app is not logged in to Upstox. Log in, then the next alert is handled."


def _figure(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _flat(now_ms: int) -> dict[str, Any]:
    return {
        "quantity": 0,
        "average_price": 0.0,
        "ltp": None,
        "pnl": None,
        "today_realized_pnl": 0.0,
        "priced_ms": now_ms,
    }


def sandbox_book_row(row: Any, now_ms: int) -> dict[str, Any]:
    """The sandbox's own row for the card (contract.HELD_BOOK). Pure.

    The day's P&L is worked out at the price the sandbox last wrote on the row (at a fill or
    when it priced its book), from the row's average, quantity and the day's booked part, so it
    holds however the row was last written; ``priced_ms`` is that write, read as UTC (the
    sandbox's SQLite clock), and never later than now. No row: flat."""
    if row is None:
        return _flat(now_ms)
    quantity = int(_figure(row.quantity) or 0)
    average = _figure(row.average_price) or 0.0
    ltp = _figure(row.ltp)
    ltp = ltp if ltp is not None and ltp > 0 else None
    booked = _figure(row.today_realized_pnl) or 0.0
    if quantity == 0:
        pnl: float | None = booked
    else:
        pnl = None if ltp is None else booked + (ltp - average) * quantity
    priced_ms = now_ms
    written = getattr(row, "updated_at", None)
    if isinstance(written, datetime):
        utc = written if written.tzinfo else written.replace(tzinfo=UTC)
        priced_ms = min(now_ms, int(utc.timestamp() * 1000))
    return {
        "quantity": quantity,
        "average_price": average,
        "ltp": ltp,
        "pnl": None if pnl is None else round(pnl, 2),
        "today_realized_pnl": booked,
        "priced_ms": priced_ms,
    }


def positions_book_row(
    rows: list[Any], exchange: str, symbol: str, product: str, now_ms: int
) -> dict[str, Any]:
    """Upstox's row for one contract and product, as OpenAlgo's position book maps it, read
    now (contract.HELD_BOOK). Pure. A contract the book does not list in that product is flat
    in it. Upstox's own P&L is the day's, realised and not, at its own last price."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        if (row.get("symbol"), row.get("exchange"), row.get("product")) != (
            symbol,
            exchange,
            product,
        ):
            continue
        ltp = _figure(row.get("ltp"))
        return {
            "quantity": int(_figure(row.get("quantity")) or 0),
            "average_price": _figure(row.get("average_price")) or 0.0,
            "ltp": ltp if ltp is not None and ltp > 0 else None,
            "pnl": _figure(row.get("pnl")),
            "today_realized_pnl": 0.0,
            "priced_ms": now_ms,
        }
    return _flat(now_ms)


def senders() -> frozenset[str]:
    """The addresses an alert may come from: TradingView's four, or the owner's own list in
    ``SUDARSHAN_AUTOMATION_SENDERS`` (commas) for the day TradingView changes them."""
    raw = os.environ.get(SENDERS_ENV, "").strip().strip("'\"")
    if not raw:
        return frozenset(TRADINGVIEW)
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def _login_ended(answer: tuple[bool, Any, int]) -> bool:
    """Whether a Live order did not go because the login is not today's (E62). Yesterday's token
    stays stored until somebody opens the app; Upstox answers a 401 to its every read, and the
    order service that the position could not be read. An order that may have gone, one Upstox
    refused for a reason of its own (a 400) and one a guard tells of itself keep their answer."""
    from sudarshan.books.outside_orders import login_ended
    from sudarshan.books.telegram_words import Told

    ok, body, status = answer
    if ok or isinstance(body, Told) or status not in (401, 403, 500):
        return False
    if isinstance(body, dict) and body.get("not_confirmed"):
        return False
    return login_ended()


class Desk:
    """The real readers and the one sender. Each method is one small piece of I/O."""

    # -- time -----------------------------------------------------------------------------------

    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)  # green under eventlet: the hub keeps running

    # -- the master contract (in memory inside OpenAlgo) ---------------------------------------

    def _master(self):
        from sudarshan.watchlists import master

        return master.shared()

    def master_loaded(self) -> bool:
        return self._master().loaded()

    def known(self, exchange: str, symbol: str) -> bool:
        return self._master().known(exchange, symbol)

    def _book(self):
        """The master's futures and options by underlying and exchange, or ``None`` while it is not
        loaded. One exchange at a time: a stock has futures and options on NSE and on BSE with
        different expiry days, and in the two lists read as one the last day of a month is the
        other exchange's, on which no contract of ours expires."""
        from sudarshan.watchlists.resolver import Book

        index = self._master().index()
        return None if index is None else Book(index)

    def future_expiries(self, underlying: str, exchange: str) -> list[str]:
        """The ISO expiry dates of an underlying's futures on NFO or BFO, soonest first."""
        book = self._book()
        return sorted(book.futures(underlying, exchange)) if book else []

    def option_expiries(self, underlying: str, exchange: str) -> list[str]:
        """The ISO expiry dates of an underlying's options on NFO or BFO, soonest first."""
        book = self._book()
        return sorted(book.options(underlying, exchange)) if book else []

    def strikes(self, underlying: str, expiry: str, exchange: str) -> list[float]:
        """The strikes listed for an underlying's options of one expiry on NFO or BFO."""
        book = self._book()
        rows = book.options(underlying, exchange).get(expiry, []) if book else []
        return sorted({row.strike for row in rows if row.strike is not None})

    def underlying_price(self, underlying: str, exchange: str) -> float | None:
        """The underlying's last price, for an option strategy's strike: the index's own for an
        index, the share's for a stock. ``None`` when it cannot be read: no strike is guessed.
        The read is cut off after a few seconds (the risk gate's own limit), because the alert
        holds its strategy's lock while it waits."""
        index = underlying in self.indices()
        cash = "BSE" if exchange == "BFO" else "NSE"
        try:
            from services.quotes_service import get_quotes
            from sudarshan.guard import readers

            with readers.limited():
                ok, answer, _status = get_quotes(
                    underlying, f"{cash}_INDEX" if index else cash, api_key=self.api_key()
                )
            price = float((answer.get("data") or {}).get("ltp")) if ok else 0.0
        except Exception:
            logger.exception("Automation: the underlying's last price could not be read")
            return None
        return price if price > 0 else None

    def lot_size(self, exchange: str, symbol: str) -> int | None:
        row = self._master().row(exchange, symbol)
        try:
            return int(getattr(row, "lotsize", None))
        except (TypeError, ValueError):
            return None

    def indices(self) -> frozenset[str]:
        from sudarshan.watchlists import sessions

        return sessions.index_underlyings()

    def closes(self, dates: list[str], exchange: str) -> dict[str, int]:
        from sudarshan.watchlists import sessions

        return sessions.closes(dates, exchange)

    def session(self, exchange: str, at_ms: int) -> hours.Session:
        """Whether an exchange trades at a moment, by OpenAlgo's market calendar: the hours the
        sandbox, the risk guard and the charts read, holidays and special sessions included. A
        calendar that cannot be read, or that has no dates for the year, is said so (``is_open``
        None), never taken as closed or as open."""
        from database import market_calendar_db as calendar

        def window_on(day):
            found = calendar.get_effective_session_window(day, exchange)
            return (int(found["start_ms"]), int(found["end_ms"])) if found else None

        def holiday_on(day):
            for row in calendar.get_holidays_by_year(day.year):
                if row["date"] == day.isoformat() and row["holiday_type"] == "TRADING_HOLIDAY":
                    return str(row.get("description") or "a holiday")
            return None

        try:
            year = hours.india(at_ms).year
            if not calendar.get_holidays_by_year(year):
                # Every year the calendar knows has its holidays. A year with no row at all is one
                # nobody entered (or one the calendar failed to read, which it answers the same
                # way): its default hours would make every holiday a trading day. Not read:
                # entries wait and an exit still goes, as for any calendar that cannot be read.
                logger.warning(f"Automation: the market calendar has no dates for {year}")
                return hours.Session(exchange, None, at_ms)
            return hours.session_at(exchange, at_ms, window_on, holiday_on)
        except Exception:
            logger.exception("Automation: the market calendar could not be read")
            return hours.Session(exchange, None, at_ms)
        finally:
            calendar.db_session.remove()

    def freeze_qty(self, underlying: str, exchange: str) -> int:
        from database.qty_freeze_db import get_freeze_qty

        return int(get_freeze_qty(underlying, exchange) or 0)

    # -- the app's switches ---------------------------------------------------------------------

    def app_in_analyze(self) -> bool:
        from database.settings_db import get_analyze_mode

        return bool(get_analyze_mode())

    def guard_stage(self) -> str:
        from sudarshan.guard import flag as guard_flag

        return guard_flag.stage()

    def owner(self) -> str | None:
        """The owner's OpenAlgo username."""
        from database.user_db import find_user_by_username

        admin = find_user_by_username()
        return None if admin is None else admin.username

    def api_key(self) -> str | None:
        """The owner's API key, read inside the process. Never stored, logged or sent anywhere but
        to the order service of this same process."""
        from database.auth_db import get_api_key_for_tradingview

        owner = self.owner()
        return get_api_key_for_tradingview(owner) if owner else None

    def semi_auto(self, api_key: str) -> bool | None:
        """Whether the app holds orders in the Action Center for a tap, or None when that could
        not be read. An order queued there is later sent wherever the app's mode then points, so
        a Sandbox strategy's order could reach Upstox: the intake does not use it."""
        from database.order_mode import OrderMode
        from services.order_router_service import order_mode_for_api_key

        mode = order_mode_for_api_key(api_key)
        if mode is OrderMode.AUTO:
            return False
        return True if mode is OrderMode.SEMI_AUTO else None

    def sender_banned(self) -> bool:
        """Whether an address alerts come from is on the app's ban list (put there by hand, or
        before the abuse trackers left these addresses alone). The page says so."""
        try:
            from database.traffic_db import IPBan

            return any(IPBan.is_ip_banned(address) for address in sorted(senders()))
        except Exception:
            logger.exception("Automation: the ban list could not be read")
            return False

    def kill_switch_on(self) -> bool:
        try:
            from sudarshan.guard import gate

            state = gate.GATE.state()
            return bool(state is not None and state.on)
        except Exception:
            logger.exception("Automation: the kill switch could not be read")
            return False

    def phrase_ok(self, typed: object, asked: str, surface: str) -> bool:
        """Whether ``typed`` is the owner's confirm phrase (the risk layer's own, read fresh). A
        wrong one goes to the risk layer's History, as its own routes write it: what was asked,
        never what was typed. An empty box is asked for again and not recorded."""
        from sudarshan.guard import killswitch
        from sudarshan.guard import store as risk_store

        try:
            expected = risk_store.STORE.settings(fresh=True).confirm_phrase
        except Exception:
            logger.exception("Automation: the confirm phrase could not be read")
            return False
        if killswitch.phrase_matches(typed, expected):
            return True
        if str(typed or "").strip():
            killswitch.note_phrase_refused(surface, self.owner() or "", asked)
        return False

    def trading_day(self, day) -> bool:
        """Whether the cash market traded on a date, by OpenAlgo's calendar. When the calendar
        cannot be read a weekday counts, which can only make the quiet line come a day early."""
        try:
            from database.market_calendar_db import is_market_holiday

            return not is_market_holiday(day, "NSE")
        except Exception:
            logger.exception("Automation: the market calendar could not be read")
            return day.weekday() < 5

    def others(self) -> list[dict[str, Any]]:
        """The other automation on this server, read only: each reader is tried on its own."""
        found: list[dict[str, Any]] = []
        owner = self.owner() or ""
        try:
            from database import strategy_module_db

            for row in strategy_module_db.list_strategies(owner):
                detail = "webhook locked" if row.get("webhook_locked") else "webhook open"
                detail += ", Live allowed" if row.get("live_enabled") else ", Sandbox only"
                found.append(
                    {
                        "kind": "strategy",
                        "name": str(row.get("name", "")),
                        "on": row.get("status") == "running",
                        "detail": detail,
                        "path": "/strategy",
                    }
                )
        except Exception:
            logger.exception("Automation: the strategy module's list could not be read")
        try:
            from database import flow_db

            for row in flow_db.get_all_workflows():
                if getattr(row, "webhook_enabled", False):
                    found.append(
                        {
                            "kind": "flow",
                            "name": str(row.name),
                            "on": bool(getattr(row, "is_active", False)),
                            "detail": "webhook on",
                            "path": "/flow",
                        }
                    )
        except Exception:
            logger.exception("Automation: the Flow list could not be read")
        try:
            from database import chartink_db

            for row in chartink_db.get_all_strategies():
                if getattr(row, "is_active", False):
                    found.append(
                        {
                            "kind": "chartink",
                            "name": str(row.name),
                            "on": True,
                            "detail": "active",
                            "path": "/chartink",
                        }
                    )
        except Exception:
            logger.exception("Automation: the Chartink list could not be read")
        try:
            import sys

            # Only when the app has loaded the Python strategy host: importing it here would
            # start its scheduler, and this is a read.
            host = sys.modules.get("blueprints.python_strategy")
            for config in list(getattr(host, "STRATEGY_CONFIGS", {}).values()):
                if config.get("is_running") or config.get("is_scheduled"):
                    found.append(
                        {
                            "kind": "python",
                            "name": str(config.get("name") or "Unnamed"),
                            "on": bool(config.get("is_running")),
                            "detail": "running" if config.get("is_running") else "scheduled",
                            "path": "/python",
                        }
                    )
        except Exception:
            logger.exception("Automation: the Python strategies could not be read")
        return found

    # -- the one sender -------------------------------------------------------------------------

    def broker_session(self, api_key: str) -> tuple[str | None, str | None]:
        """The owner's broker session for his API key: (token, broker), or (None, None) when the
        key is not his or the day's login is gone. Never stored, logged or sent anywhere but to
        the order service of this same process."""
        from database.auth_db import get_auth_token_broker

        found = get_auth_token_broker(api_key)
        token, broker = (found[0], found[1]) if found else (None, None)
        return (token, broker) if token and broker else (None, None)

    def held_quantity(
        self, exchange: str, symbol: str, product: str, api_key: str, analyze: bool
    ) -> int | None:
        """The signed quantity the account holds in one contract and product, in one pipe; or
        ``None`` when it cannot be read. Never a guess: an unread book is not "flat". This only
        reads; it is asked when an earlier alert's answer was never recorded (intake.settle).
        Shares sold out of the holdings are no position (E64): a Delivery strategy only buys.
        """
        quantity = self._signed_quantity(exchange, symbol, product, api_key, analyze)
        return 0 if self._only_sold(exchange, product, quantity, analyze) else quantity

    def sold_out_today(self, exchange: str, symbol: str, api_key: str, analyze: bool) -> bool:
        """Whether shares of it were sold out of the holdings today, so that the day's figure is
        below zero and what a Delivery strategy bought today cannot be told apart in it (E64)."""
        quantity = self._signed_quantity(exchange, symbol, "CNC", api_key, analyze)
        return self._only_sold(exchange, "CNC", quantity, analyze)

    @staticmethod
    def _only_sold(exchange: str, product: str, quantity: int | None, analyze: bool) -> bool:
        from sudarshan.books.cover import sold_at_upstox, sold_from_holdings

        return (sold_from_holdings if analyze else sold_at_upstox)(exchange, product, quantity)

    def _signed_quantity(
        self, exchange: str, symbol: str, product: str, api_key: str, analyze: bool
    ) -> int | None:
        """The figure of the book itself. The sandbox's own position row is the one its smart order
        reads. Upstox's is the positions rows corrected by the order book's fills
        (``sudarshan.books.fills``), read in that order, as an exit is sized: the row alone can show
        a fill a minute late."""
        try:
            if analyze:
                from database.sandbox_db import SandboxPositions
                from services.sandbox_service import get_user_id_from_apikey

                user_id = get_user_id_from_apikey(api_key)
                if not user_id:
                    return None
                row = SandboxPositions.query.filter_by(
                    user_id=user_id, symbol=symbol, exchange=exchange, product=product
                ).first()
                return int(row.quantity or 0) if row is not None else 0
            token, broker = self.broker_session(api_key)
            if token is None or broker != "upstox":
                return None
            import broker.upstox.api.order_api as upstox
            from broker.upstox.mapping.transform_data import map_product_type
            from sudarshan.books import exit_guard

            upstox._invalidate_position_cache(token)
            rows = upstox._position_rows(symbol, exchange, token)
            orders = upstox._read_order_rows(token, exit_guard.EXIT_ORDERS_READ_S)
            held = upstox._held_products(rows, symbol, exchange, orders)
            if held is None:
                return None
            found = held.get(map_product_type(product), 0)
            return None if found is None else int(found)
        except Exception:
            logger.exception("Automation: the position could not be read")
            return None

    def orders_working(self, order_ids: list[str], api_key: str, analyze: bool) -> list[str] | None:
        """Which of these orders of today can still fill, in the book they went to: those not yet
        complete, rejected or cancelled. ``None`` when the book could not be read or does not list
        one of them. Only reads, once for all of them; asked when a strategy is deleted."""
        from sudarshan.books import exit_guard

        try:
            if analyze:
                from database.sandbox_db import SandboxOrders

                rows = SandboxOrders.query.filter(SandboxOrders.orderid.in_(order_ids)).all()
                statuses = {row.orderid: row.order_status for row in rows}
            else:
                token, broker = self.broker_session(api_key)
                if token is None or broker != "upstox":
                    return None
                import broker.upstox.api.order_api as upstox

                book = upstox._read_order_rows(token, exit_guard.EXIT_ORDERS_READ_S)
                statuses = upstox._order_statuses(book) or {}
            if not all(statuses.get(each) for each in order_ids):
                return None
            return [each for each in order_ids if statuses[each] not in exit_guard.FINAL_STATUSES]
        except Exception:
            logger.exception("Automation: the status of an order could not be read")
            return None

    def holdings(self, api_key: str, analyze: bool) -> dict[tuple[str, str], int] | None:
        """The shares the account holds in delivery, by (exchange, symbol), in one pipe; or ``None``
        when they cannot be read. A Delivery (CNC) share is a position only on the day it is
        bought: from the next day it is a holding, which ``held_quantity`` does not see. Only
        reads: the sandbox's own holdings rows, or Upstox's through OpenAlgo's holdings service
        with the owner's session, cut off after ``exit_guard.EXIT_ORDERS_READ_S`` and never
        retried. Asked when a Delivery strategy is deleted, and when its exit finds no position."""
        try:
            if analyze:
                from database.sandbox_db import SandboxHoldings
                from services.sandbox_service import get_user_id_from_apikey

                user_id = get_user_id_from_apikey(api_key)
                if not user_id:
                    return None
                rows = SandboxHoldings.query.filter_by(user_id=user_id).all()
                return {(row.exchange, row.symbol): int(row.quantity or 0) for row in rows}
            token, broker = self.broker_session(api_key)
            if token is None or broker != "upstox":
                return None
            import broker.upstox.api.order_api as upstox
            from services.holdings_service import get_holdings
            from sudarshan.books import exit_guard

            limit = upstox._READ_LIMIT.set(exit_guard.EXIT_ORDERS_READ_S)
            try:
                ok, answer, _status = get_holdings(auth_token=token, broker=broker)
            finally:
                upstox._READ_LIMIT.reset(limit)
            listed = (answer.get("data") or {}).get("holdings") if ok else None
            if not isinstance(listed, list):
                return None
            found: dict[tuple[str, str], int] = {}
            for row in listed:
                key = (str(row.get("exchange") or ""), str(row.get("symbol") or ""))
                found[key] = found.get(key, 0) + int(_figure(row.get("quantity")) or 0)
            return found
        except Exception:
            logger.exception("Automation: the holdings could not be read")
            return None

    def held_book(
        self, mode: str, exchange: str, symbol: str, product: str
    ) -> dict[str, Any] | None:
        """The held contract's row in the book of the strategy's own mode, for the card's P&L
        line (M12.1, GA10.4); ``None`` when it cannot be read. Only reads, and only what a page
        read may: the sandbox's own row as last priced (no quote is fetched, nothing written),
        or Upstox's positions through OpenAlgo's position book with the owner's session, read
        once for the whole page however many Live strategies hold something (a desk lives for
        one request). The page moves the P&L with the ticks from there."""
        api_key = self.api_key()
        if not api_key:
            return None
        try:
            if mode == "sandbox":
                from database.sandbox_db import SandboxPositions
                from services.sandbox_service import get_user_id_from_apikey

                user_id = get_user_id_from_apikey(api_key)
                if not user_id:
                    return None
                row = SandboxPositions.query.filter_by(
                    user_id=user_id, symbol=symbol, exchange=exchange, product=product
                ).first()
                return sandbox_book_row(row, int(self.now() * 1000))
            read = self.__dict__.get("_positions_read")
            if read is None:
                read = self.__dict__["_positions_read"] = self._read_positions(api_key)
            if read is False:
                return None
            rows, read_ms = read
            return positions_book_row(rows, exchange, symbol, product, read_ms)
        except Exception:
            logger.exception("Automation: the held position's book could not be read")
            return None

    def _read_positions(self, api_key: str) -> tuple[list[Any], int] | bool:
        """Upstox's positions as OpenAlgo maps them, with when they were read; False when they
        could not be (kept, so the other strategies of the page do not ask again).

        Cut off after ``exit_guard.EXIT_ORDERS_READ_S`` and never retried, as an exit's order
        book read is (v0.16.0 review M1): the page's answers wait for this read, the answer to
        Stop included, and the shared client's own limit is 120 s with retries on a 429."""
        token, broker = self.broker_session(api_key)
        if token is None:
            return False
        import broker.upstox.api.order_api as upstox
        from services.positionbook_service import get_positionbook
        from sudarshan.books import exit_guard

        limit = upstox._READ_LIMIT.set(exit_guard.EXIT_ORDERS_READ_S)
        try:
            ok, answer, _status = get_positionbook(auth_token=token, broker=broker)
        except Exception:
            logger.exception("Automation: Upstox's positions could not be read")
            return False
        finally:
            upstox._READ_LIMIT.reset(limit)
        if not ok or not isinstance(answer, dict):
            return False
        return list(answer.get("data") or []), int(self.now() * 1000)

    def place(self, order: dict[str, Any], api_key: str, analyze: bool) -> tuple[bool, Any, int]:
        """One smart order, in the pipe the caller decided. Every claim, hold, sizing rule and the
        risk gate are the service's and stay there.

        The broker session is resolved here and handed over, which is the service's direct case:
        it never asks the order mode. Called with the API key alone, the service asks the order
        mode first, after the intake has decided, and in Semi-Auto queues the order for the
        Action Center with no mark of its pipe; an approval later sends it wherever the app's
        mode then points, so a Sandbox strategy's order could reach Upstox. The pipe is decided
        once, holding the strategy's lock, and nothing after that can move the order."""
        from services.place_smart_order_service import place_smart_order
        from sudarshan.books import add_sizing

        if analyze not in (True, False):
            raise ValueError("the intake's order has no pipe")
        token, broker = self.broker_session(api_key)
        if token is None or broker is None:
            return False, {"status": "error", "message": NO_SESSION}, 403
        # A7: an order of the intake's that only adds is sized from the fills, not from a
        # positions row that may not show the strategy's last fill yet. The mark is this call's
        # alone and no part of the order, so no event or log line carries it.
        with add_sizing.sized_from_fills():
            answer = place_smart_order(
                dict(order), api_key=api_key, auth_token=token, broker=broker, analyze=analyze
            )
        if not analyze and _login_ended(answer):
            return False, {"status": "error", "message": NO_SESSION}, 403
        return answer

    # -- telling the owner ----------------------------------------------------------------------

    def emit(self, event: dict[str, Any]) -> None:
        """One event to the owner's admitted screens. Never fails an alert."""
        try:
            from extensions import emit_from_any_thread
            from sudarshan.automation import contract

            # A broadcast reaches only the owner's admitted sockets (SIO1, extensions.py).
            emit_from_any_thread(contract.EVENT, event)
        except Exception:
            logger.exception("Automation: the live event could not be sent")

    def tell(self, strategy_id: int, reason: str, sentence: str) -> None:
        """A line for the owner's Telegram (telegram.py merges them per minute)."""
        from . import telegram

        telegram.NOTICES.tell(strategy_id, reason, sentence)
