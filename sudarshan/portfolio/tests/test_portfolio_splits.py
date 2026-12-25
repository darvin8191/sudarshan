"""The market alerts' purpose of the sealed API and its one op, ``splits`` (M10.2): the splits and
bonuses the nightly read keeps, so that a price alert set before one stops itself. On a temporary
store, on Wednesday 31 March 2027: no network, no wall-clock date."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from datetime import datetime

import httpx
import pytest
from test_portfolio_import_ops import FERNET, OWNER, Rig
from test_portfolio_purposes import FAM, JOURNAL, JRN
from test_portfolio_service import PEPPER, settings_for

from sudarshan.autologin.handoff import seal
from sudarshan.autologin.schedule import IST
from sudarshan.portfolio import store as store_module
from sudarshan.portfolio.core import kinds
from sudarshan.portfolio.service import Service
from sudarshan.vault import PORTFOLIO_ALERTS_API_INFO, PORTFOLIO_SCREENER_API_INFO, fernet_for

ALR = fernet_for(PEPPER, PORTFOLIO_ALERTS_API_INFO)
SCR = fernet_for(PEPPER, PORTFOLIO_SCREENER_API_INFO)
ALERTS = "sudarshan-alerts"
NOW = int(datetime(2027, 3, 31, 12, 0, tzinfo=IST).timestamp() * 1000)
READ_AT = NOW - 12 * 3_600_000
ONE, TWO = "INE000A01011", "INE000B01011"


@pytest.fixture(autouse=True)
def _stop_thread():
    yield
    store_module.stop()


def run(test, tmp_path, *more):
    async def go():
        rig = Rig(tmp_path)
        rig.now = NOW
        rig.svc.settings = dataclasses.replace(rig.svc.settings, insights=True)
        rig.svc.api.purposes += [
            ("family", FAM), ("journal", JRN), ("screener", SCR), ("alerts", ALR)]  # fmt: skip
        await rig.svc.api.start(0)
        try:
            await test(rig, *more)
        finally:
            await rig.svc.api.close()
            rig.svc.store.close()

    asyncio.run(go())


async def ask(rig, fernet, principal: str, op: str, **args) -> tuple[int, dict]:
    async with httpx.AsyncClient(trust_env=False) as client:
        answer = await client.post(
            f"http://127.0.0.1:{rig.svc.api.port}/v1/{op}",
            content=seal(fernet, op, principal=principal, args=args),
            headers={"Content-Type": "application/octet-stream"},
        )
    return answer.status_code, answer.json()


def keep(rig, *events) -> None:
    """What a night's read left: (isin, kind, ex-date, ratio, whether Upstox still lists it)."""

    def write(tx):
        for n, (isin, kind, day, ratio, listed) in enumerate(events):
            num, den = ratio or (None, None)
            tx.ca_event_put({"isin": isin, "kind": kind, "ex_day": day, "amount_u": None,
                             "ratio_num": num, "ratio_den": den, "details": None,
                             "raw_hash": f"hash {n}"}, READ_AT)  # fmt: skip
            if not listed:
                tx.ca_events_gone(isin, [], READ_AT)
        for isin in {event[0] for event in events}:
            tx.ca_read_put(isin, READ_AT, "ok", None)

    rig.svc.store.write(OWNER, write)


def test_it_lists_the_splits_and_bonuses_of_a_year_with_their_ratios(tmp_path):
    async def test(rig):
        keep(rig,
             (TWO, "bonus", 20270401, (1, 1), False),  # no longer listed by Upstox
             (ONE, "split", 20270331, (1, 2), True),
             (ONE, "dividend", 20270331, None, True),
             (TWO, "bonus", 20260601, None, True),  # a ratio Upstox left out
             (TWO, "split", 20260301, (10, 1), True),  # more than a year ago
             (TWO, "bonus", 20270429, (1, 10), True),
             (TWO, "split", 20270601, (1, 5), True))  # fmt: skip  # past the month ahead
        status, body = await ask(rig, ALR, ALERTS, "splits")
        assert (status, body["status"]) == (200, "success")
        assert body["data"] == {"as_of": READ_AT, "events": [
            {"isin": TWO, "kind": "bonus", "ex_day": 20260601, "ratio": None},
            {"isin": ONE, "kind": "split", "ex_day": 20270331, "ratio": "1:2"},
            {"isin": TWO, "kind": "bonus", "ex_day": 20270429, "ratio": "1:10"},
        ]}  # fmt: skip

    run(test, tmp_path)


def test_nothing_read_yet_is_an_empty_list(tmp_path):
    async def test(rig):
        assert (await ask(rig, ALR, ALERTS, "splits"))[1]["data"] == {"as_of": None, "events": []}

    run(test, tmp_path)


def test_the_alerts_purpose_opens_splits_only_and_no_other_purpose_opens_it(tmp_path, caplog):
    async def test(rig):
        assert kinds.ALERTS_OPS == ("splits",)
        with caplog.at_level(logging.WARNING, logger="sudarshan.portfolio"):
            for name in (n for n in kinds.SERVICE_OP_NAMES if n not in kinds.ALERTS_OPS):
                assert (await ask(rig, ALR, ALERTS, name, id=1))[0] == 403, name
        assert "refused the op tab_create under the alerts purpose" in caplog.text
        assert (await ask(rig, ALR, "owner", "splits"))[0] == 403  # the purpose's own principal
        for fernet, who in ((FERNET, "owner"), (FAM, "viewer:7"), (JRN, JOURNAL),
                            (SCR, "sudarshan-screener")):  # fmt: skip
            assert (await ask(rig, fernet, who, "splits"))[0] == 403, who

    run(test, tmp_path)


def test_it_waits_for_the_insights_switch(tmp_path):
    async def test(rig):
        rig.svc.settings = dataclasses.replace(rig.svc.settings, insights=False)
        status, body = await ask(rig, ALR, ALERTS, "splits")
        assert (status, body["code"]) == (501, "not_ready")

    run(test, tmp_path)


def test_the_service_holds_the_alerts_key(tmp_path):
    svc = Service(settings_for(tmp_path), FERNET, jobs={}, alerts_fernet=ALR)
    assert ("alerts", ALR) in svc.api.purposes
