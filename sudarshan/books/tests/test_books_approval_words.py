"""What the app says of one of its own orders that waits, held to one file with the page
(M6.9, v0.29.0: `vectors/approval_words.json`, and `waits.test.tsx`)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from sudarshan.books import approved, expected_mode, kept

VECTORS = json.loads((Path(__file__).parent / "vectors" / "approval_words.json").read_text())
CASES = VECTORS["cases"]
OURS = ("placed_in", "closes", "not_compared", "closing_legs")


def _order(case: dict) -> dict:
    return {**VECTORS["order"], **case.get("order", {})}


def _row(case: dict, status: str = "pending") -> dict:
    """One row as the Action Center's page gets it."""
    from services.action_center_service import parse_pending_order

    order = _order(case) if case.get("api_type") != "basketorder" else {"orders": [_order(case)]}
    if case["note"] is not None:
        order[kept.KEY] = case["note"]
    names = ("user_id", "created_at_ist", "approved_at", "approved_at_ist", "approved_by",
             "rejected_at_ist", "rejected_by", "rejected_reason", "broker_order_id", "broker_status")  # fmt: skip
    kept_row = SimpleNamespace(
        id=1,
        api_type=case.get("api_type", "placeorder"),
        order_data=json.dumps(order),
        status=status,
        **dict.fromkeys(names),
    )
    return parse_pending_order(kept_row)


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_page_is_told_what_an_approval_does(case):
    row = _row(case)
    assert {name: row[name] for name in OURS if name in row} == case["row"]
    assert kept.KEY not in row["raw_order_data"]
    # What the page's words are chosen by, beside our own.
    order, kind = _order(case), case.get("api_type", "placeorder")
    assert row["api_type"] == kind
    if kind != "basketorder":
        assert row["price_type"] == order["pricetype"]


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_words_and_the_approval_are_one_rule(case):
    """`shown` is `terms`: what is said beside an order is what its approval does with it."""
    kind, note = case.get("api_type", "placeorder"), case["note"]
    order = {**_order(case), **({kept.KEY: note} if note else {})}
    held_to = approved.terms(kind, *kept.taken(order))
    said = {
        approved.CLOSE: "closes", approved.NOT_COMPARED: "not_compared", approved.LEGS: "closing_legs",
    }.get(held_to)  # fmt: skip
    assert ({said} if said else set()) == set(case["row"]) - {"placed_in"}


@pytest.mark.parametrize(
    "case", [case for case in CASES if "told" in case], ids=lambda case: case["name"]
)
def test_the_page_that_placed_it_is_told_what_was_found(case):
    note = case["note"]
    does = next((each for each in (kept.CLOSES, kept.OPENS) if note.get(each)), kept.UNREAD)
    with expected_mode.expecting(note["decided_in"]):
        assert kept.noted(_order(case), does)[kept.KEY] == note
    assert kept.told(does) == case["told"]
