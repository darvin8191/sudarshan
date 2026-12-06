"""M10.9, M20.4 (N8.3): the owner's night hours for TRINETRA's messages on Telegram.

``SUDARSHAN_ALERTS_NIGHT_HOURS`` in alerts.env, such as ``22:30-07:00``; none unless set (decision
E1). A value that cannot be read is named on /health and means none: it never stops the service,
so order alerts, which never pass the signals desk, are never held back by it. The desk's own
holding (an item at 23:10 waits to 07:00, one at 06:59 waits a minute, an act alert never waits)
is in ``test_alerts_signals_desk.py``; the end of a night across midnight in
``test_alerts_signals_words.py``.
"""

from __future__ import annotations

import asyncio

import pytest
from alerts_fakes import wait_until

from sudarshan.alerts import service as service_module
from sudarshan.alerts.config import NIGHT_HOURS, Settings, night_hours_setting
from sudarshan.alerts.health import health_document
from sudarshan.alerts.market.api import MarketApi, OffDesk
from sudarshan.alerts.service import AlertService
from sudarshan.alerts.signals_desk import night_words
from sudarshan.vault import ALERTS_API_INFO, fernet_for

NIGHT = (22 * 60 + 30, 7 * 60)
WORDS = "Night hours 22:30 to 07:00: TRINETRA's messages that can wait are sent at 07:00."


@pytest.mark.parametrize(
    ("raw", "hours"),
    [
        ("22:30-07:00", NIGHT),
        (" 22:30 - 07:00 ", NIGHT),
        ("7:00-9:30", (420, 570)),
        ("00:00-06:00", (0, 360)),
        ("12:00-14:00", (720, 840)),
    ],
)
def test_a_night_is_two_times_of_day(raw, hours):
    assert night_hours_setting(raw) == (hours, None)


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_unset_or_empty_is_no_night_hours_and_no_problem(raw):
    assert night_hours_setting(raw) == (None, None)


@pytest.mark.parametrize("raw", ["25:00-07:00", "22:60-07:00", "22:30", "22:30-", "late-early",
                                 "22.30-07.00", "22:30-07:00-08:00", "٢٢:30-07:00"])  # fmt: skip
def test_a_value_that_is_not_two_times_is_refused_in_words(raw):
    hours, problem = night_hours_setting(raw)
    assert hours is None
    assert problem.startswith(f"{NIGHT_HOURS}={raw.strip()} is not two times of day")
    assert "sent at any hour" in problem and "restart sudarshan-alerts" in problem


def test_the_same_time_twice_is_refused_in_words():
    hours, problem = night_hours_setting("07:00-07:00")
    assert hours is None
    assert problem == (
        f"{NIGHT_HOURS}=07:00-07:00 starts and ends at the same time, so no night hours are kept: "
        "TRINETRA's messages are sent at any hour. Give two different times, such as "
        "22:30-07:00, in alerts.env and restart sudarshan-alerts."
    )


def test_a_value_that_cannot_be_read_never_stops_the_service(caplog):
    settings = Settings.from_env({NIGHT_HOURS: "25:00-07:00"})
    assert settings.enabled is True  # order alerts on, as without the line
    assert settings.night_hours is None and "25:00-07:00" in settings.night_hours_problem
    assert "25:00-07:00 is not two times of day" in caplog.text  # said once, at start
    assert Settings.from_env({}).night_hours is None  # unset: none (decision E1)
    assert Settings.from_env({NIGHT_HOURS: "22:30-07:00"}).night_hours == NIGHT


def test_the_words_on_health():
    assert night_words(NIGHT) == WORDS
    assert night_words(None) == "No night hours: TRINETRA's messages are sent at any hour."
    assert night_words((0, 6 * 60 + 5)) == (
        "Night hours 00:00 to 06:05: TRINETRA's messages that can wait are sent at 06:05."
    )
    _, problem = night_hours_setting("07:00-07:00")
    assert night_words(None, problem) == problem


def test_health_names_the_night_hours(settings_for):
    def page(**env):
        return health_document(AlertService(settings_for(**env), owner_reader=lambda: None))

    assert page(SUDARSHAN_ALERTS_NIGHT_HOURS="22:30-07:00")["night_hours"] == WORDS
    assert page()["night_hours"] == "No night hours: TRINETRA's messages are sent at any hour."
    named = page(SUDARSHAN_ALERTS_NIGHT_HOURS="25:00-07:00")["night_hours"]
    assert named.startswith(f"{NIGHT_HOURS}=25:00-07:00 is not two times of day")


def test_the_running_service_hands_its_night_hours_to_the_signals_desk(settings_for, fast):
    async def scenario():
        svc = AlertService(settings_for(SUDARSHAN_ALERTS_NIGHT_HOURS="22:30-07:00"),
                           owner_reader=lambda: None)  # fmt: skip
        api = MarketApi(OffDesk(), fernet_for("p" * 48, ALERTS_API_INFO))  # fake pepper
        api.base_health = lambda: health_document(svc)
        task = asyncio.create_task(service_module._serve(svc, None, api, 0))
        try:
            await wait_until(lambda: svc.signals is not None)
            assert svc.signals.night_hours == NIGHT
        finally:
            svc.stop("test")
            await asyncio.wait_for(task, 10)

    asyncio.run(scenario())
