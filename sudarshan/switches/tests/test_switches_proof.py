"""D25: a restarted service says the new state on its /health, where the helper looks for it.

The helper puts a change back when the service does not say it. So the place it looks in
(``Switch.proof``) is held here to each service's own code: the real settings reader with the real
name of the setting, the real service object and its real health document, on and off. A field that
moved would otherwise undo every change of that switch, on the server only.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from sudarshan.switches.root import helper


def key() -> Fernet:
    return Fernet(Fernet.generate_key())


def portfolio(env, folder):
    from sudarshan.portfolio.config import Settings
    from sudarshan.portfolio.service import Service

    env["SUDARSHAN_PORTFOLIO_STATE_DIR"] = str(folder)
    return Service(Settings.from_env(env), key()).health()


def journal(env, folder):
    from sudarshan.journal.config import Settings
    from sudarshan.journal.service import Service

    env["SUDARSHAN_JOURNAL_STATE_DIR"] = str(folder)
    return Service(Settings.from_env(env), {}).health()


def screener(env, folder):
    from sudarshan.screener.config import Settings
    from sudarshan.screener.service import Service

    env["SUDARSHAN_SCREENER_STATE_DIR"] = str(folder)
    return Service(Settings.from_env(env), key()).health()


def signals(env, folder):
    """Switched on it says ``not_set_up`` until its letterbox is there: the switch itself is on."""
    from sudarshan.signals.config import Settings
    from sudarshan.signals.service import Service

    env["SUDARSHAN_SIGNALS_STATE_DIR"] = str(folder)
    return Service(Settings.from_env(env), {}).health()


def feed(env, folder):
    from sudarshan.feed.config import Settings
    from sudarshan.feed.service import FeedService

    env["SUDARSHAN_FEED_STATE_DIR"] = str(folder)
    return FeedService(Settings.from_env(env)).health()


def push(env, folder):
    from sudarshan.push.owner.config import Settings
    from sudarshan.push.owner.service import Service

    env["SUDARSHAN_PUSH_STATE_DIR"] = str(folder)
    service = Service(Settings.from_env(env), {"api": key(), "inbox": key()})
    if service.settings.enabled:  # its start made the signing key and opened its record
        service.sender = SimpleNamespace(stats={})
    return service.health()


def family(env, folder):
    from sudarshan.family import health
    from sudarshan.family.config import Settings
    from sudarshan.family.service import FamilyService

    keys = SimpleNamespace(admin=key(), nudge=key())
    return health.document(FamilyService(Settings.from_env(env), keys), {})


def alerts(env, folder):
    from sudarshan.alerts.market.api import OffDesk
    from sudarshan.alerts.market.config import market_on
    from sudarshan.alerts.market.desk import OwnerDesk

    if not market_on(env):  # what service.py puts behind the same listener
        return OffDesk().health()
    runtime = SimpleNamespace(
        state="running",
        book=SimpleNamespace(alerts=list, modes=dict),
        chains=SimpleNamespace(unjudged_minutes=dict),
        ivs=SimpleNamespace(unjudged_minutes=dict),
        config=SimpleNamespace(iv_unit=None),
        others_health=lambda: None,  # M10.2: no alert on MCX or currency
    )
    return OwnerDesk(runtime).health()


def flow(env, folder):
    from sudarshan.flow.config import Settings
    from sudarshan.flow.service import Service

    env["SUDARSHAN_FLOW_STATE_DIR"] = str(folder)
    service = Service(Settings.from_env(env), {"api": key(), "push": key()})
    if service.settings.enabled:  # its start opened its record and looked up the day's instruments
        service.engine.set_day(date(2026, 12, 23), {}, {})
    return service.health()


SERVICES = {"portfolio": portfolio, "journal": journal, "screener": screener, "signals": signals,
            "feed": feed, "push": push, "family": family, "alerts": alerts, "flow": flow}  # fmt: skip
PROVED = {name: entry for name, entry in helper.SWITCHES.items() if entry.proof}


def test_every_service_that_says_a_state_is_held_here():
    assert {entry.proof[0] for entry in PROVED.values()} == set(SERVICES)


@pytest.mark.parametrize("to", [helper.ON, helper.OFF])
@pytest.mark.parametrize("name", sorted(PROVED))
def test_the_service_says_the_state_where_the_helper_looks(tmp_path, monkeypatch, name, to):
    for variable in list(helper.os.environ):
        if variable.startswith("SUDARSHAN_"):
            monkeypatch.delenv(variable)
    entry = PROVED[name]
    service, path = entry.proof
    document = SERVICES[service]({entry.key: to}, tmp_path)
    assert helper._field(document, path) == to
