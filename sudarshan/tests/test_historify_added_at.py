"""When a symbol was put on Historify's own list, as its page gets it.

On Tue 29 Dec 2026 at 20:05 NIFTY was added and the page said "12/30/2026": the time left the API as
an HTTP date, "Tue, 29 Dec 2026 20:05:11 GMT", though the clock it was read from is the server's
own, and a browser in India put five and a half hours on it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask, jsonify

from database import historify_db


@pytest.fixture
def listed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> datetime:
    monkeypatch.setattr(historify_db, "HISTORIFY_DB_PATH", str(tmp_path / "historify.duckdb"))
    historify_db.init_database()
    before = datetime.now()
    assert historify_db.add_to_watchlist("NIFTY", "NSE_INDEX")[0]
    return before


def test_the_time_a_symbol_was_added_leaves_as_the_servers_own_clock(listed: datetime) -> None:
    app = Flask(__name__)
    with app.test_request_context():
        (row,) = jsonify(historify_db.get_watchlist()).get_json()
    assert row["symbol"] == "NIFTY" and row["exchange"] == "NSE_INDEX"
    assert "GMT" not in row["added_at"]
    # no zone is named, and it is this machine's clock at the moment of the call
    added = datetime.fromisoformat(row["added_at"])
    assert added.tzinfo is None
    assert abs(added - listed) < timedelta(minutes=1)


def test_a_list_with_nothing_on_it_is_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(historify_db, "HISTORIFY_DB_PATH", str(tmp_path / "historify.duckdb"))
    historify_db.init_database()
    assert historify_db.get_watchlist() == []
