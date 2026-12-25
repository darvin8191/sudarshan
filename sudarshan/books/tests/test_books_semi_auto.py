"""Semi-Auto mode, read from the account's own row by OpenAlgo's own reader (M11.7, M5.20 N10.4).

Nothing here stands in for the mode: the account, its API key and its stored mode are rows of
OpenAlgo's tables, and the mode is switched with the function the app's switch calls. The first
version compared the mode with a word; the reader now answers with an enum, the comparison was
never true, and a Semi-Auto account's orders would have gone straight out while every test that
stood in for the mode stayed green.
"""

from __future__ import annotations

import leftover_world
import legs_world
import pytest
from leftover_table import CASES
from leftover_world import API_KEY, USER
from legs_world import LONG_CE, SHORT_CE, SPREAD, asked, leg

from sudarshan.books import approval, leftover_cancel, legs

PAIR = next(c for c in CASES if c.name.startswith("the target fills and closes the position"))


def mode_cache():
    """OpenAlgo's cache of the mode, asked for by its name as text: OpenAlgo's own check
    (test/test_order_mode_fails_closed.py) takes a file that names it in code for one that reads
    the mode past the order router."""
    from database import auth_db

    return vars(auth_db)["order_mode_cache"]


@pytest.fixture
def account(monkeypatch):
    """The account's row, and the switch the app's own page uses."""
    from database import action_center_db, auth_db

    auth_db.Base.metadata.create_all(auth_db.engine)
    action_center_db.init_db()
    auth_db.ApiKeys.query.filter_by(user_id=USER).delete()
    auth_db.db_session.commit()

    def forget() -> None:
        for cache in (auth_db.verified_api_key_cache, auth_db.invalid_api_key_cache,
                      mode_cache()):  # fmt: skip
            cache.clear()

    forget()
    auth_db.upsert_api_key(USER, API_KEY)

    def switch(mode: str) -> None:
        assert auth_db.update_order_mode(USER, mode)

    yield switch
    auth_db.ApiKeys.query.filter_by(user_id=USER).delete()
    auth_db.db_session.commit()
    auth_db.db_session.remove()
    forget()


def queued() -> list[str]:
    from database.action_center_db import PendingOrder, db_session

    db_session.remove()
    return [row.api_type for row in PendingOrder.query.filter_by(user_id=USER)]


def test_in_semi_auto_the_app_s_ticket_is_queued_and_a_set_sends_nothing(monkeypatch, account):
    from database.action_center_db import PendingOrder, db_session
    from services.place_order_service import place_order

    PendingOrder.query.filter_by(user_id=USER).delete()
    db_session.commit()
    upstox = legs_world.live(monkeypatch, mode=None)
    account("semi_auto")
    # One leg through the app's own door, as its ticket sends it: held for his approval.
    ok, said, _status = place_order({**leg(LONG_CE, "BUY"), "strategy": "Payoff"}, api_key=API_KEY)
    assert ok and said["mode"] == "semi_auto" and queued() == ["placeorder"]
    # The set cannot wait there, one leg on another: refused whole, nothing sent, nothing queued.
    answer, status = legs.place(USER, asked(SPREAD))
    assert (status, answer["message"]) == (409, legs.SEMI_AUTO_SAID)
    assert upstox.posts == [] and queued() == ["placeorder"]
    account("auto")
    answer, status = legs.place(USER, asked(SPREAD, "request-0002"))
    assert status == 200 and upstox.sent == [("BUY", LONG_CE), ("SELL", SHORT_CE)]
    PendingOrder.query.filter_by(user_id=USER).delete()
    db_session.commit()


def test_a_set_whose_account_turns_semi_auto_in_the_middle_sends_no_further_leg(
    monkeypatch, account
):
    """The switch lands while the first leg's order is at Upstox: before the next one's send."""
    upstox = legs_world.live(monkeypatch, mode=None)
    account("auto")
    upstox.on_post = lambda sent: account("semi_auto")
    answer, status = legs.place(USER, asked(SPREAD))
    assert status == 200 and upstox.sent == [("BUY", LONG_CE)]
    bought, sold = answer["legs"]
    assert (bought["state"], sold["state"]) == ("filled", "refused")
    assert sold["said"] == legs.NOT_AT_ONCE_SAID[approval.SEMI_AUTO]
    assert (answer["stopped"], answer["stopped_at"]) == ("refused", 1)


def test_an_order_left_working_is_not_cancelled_in_semi_auto(monkeypatch, account):
    upstox = leftover_world.live(monkeypatch, PAIR, mode=None)
    symbol, _token = leftover_world.CONTRACTS["NFO"]
    account("semi_auto")
    assert leftover_cancel.handle("live", "NFO", symbol)["state"] == "semi_auto"
    assert upstox.sent == []
    account("auto")
    assert leftover_cancel.handle("live", "NFO", symbol)["results"][0]["outcome"] == "cancelled"
    assert upstox.cancelled == ["S"]


def test_a_switch_to_semi_auto_landing_at_the_cancel_sends_no_cancel(monkeypatch, account):
    """After the books were read and the order claimed, right before the cancel is sent."""
    upstox = leftover_world.live(monkeypatch, PAIR, mode=None)
    symbol, _token = leftover_world.CONTRACTS["NFO"]
    account("auto")
    real = leftover_cancel.CLAIMS.take

    def landing(book, order_id):
        account("semi_auto")
        return real(book, order_id)

    monkeypatch.setattr(leftover_cancel.CLAIMS, "take", landing)
    answer = leftover_cancel.handle("live", "NFO", symbol)
    assert upstox.cancelled == [] and answer["results"][0]["outcome"] == "refused"


@pytest.mark.parametrize("how", ["neither word", "no row", "the read fails"])
def test_a_mode_that_cannot_be_read_is_never_taken_for_auto(monkeypatch, account, how):
    from sqlalchemy.exc import OperationalError

    from database import auth_db

    account("auto")
    assert approval.why_not_at_once(API_KEY) is None
    if how == "neither word":
        auth_db.ApiKeys.query.filter_by(user_id=USER).update({"order_mode": "sometimes"})
        auth_db.db_session.commit()
        mode_cache().clear()
    elif how == "no row":
        auth_db.ApiKeys.query.filter_by(user_id=USER).delete()
        auth_db.db_session.commit()
        mode_cache().clear()
    else:
        from services import order_router_service

        def broken(user_id):
            raise OperationalError("SELECT", {}, Exception("test only"))

        monkeypatch.setattr(order_router_service, "get_order_mode", broken)
    assert approval.why_not_at_once(API_KEY) == approval.UNREAD
    upstox = legs_world.live(monkeypatch, mode=None)
    answer, status = legs.place(USER, asked(SPREAD))
    assert (status, answer["message"]) == (409, legs.MODE_UNREAD_SAID) and upstox.posts == []


def test_both_features_read_the_mode_through_the_one_function():
    from pathlib import Path

    folder = Path(approval.__file__).parent
    for path in folder.glob("*.py"):
        code = path.read_text(encoding="utf-8")
        assert "get_order_mode" not in code, path.name
        if path.name != "approval.py":
            assert "OrderMode" not in code and '== "semi_auto"' not in code, path.name
