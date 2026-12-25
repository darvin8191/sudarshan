"""Seats what the owner switches on for one member in the data plane (v0.27.0): the switches
themselves (``switches.py``) and each part they open, with its viewer routes, what its rows let the
socket follow, and its line in /health.

Every part follows the same rules, so that a new one cannot forget them:

* its route asks ``Switches.need`` first, on every request, and answers ``not_shared`` while the
  owner has not switched it on for that member;
* what it shows comes through a door that already exists (OpenAlgo's internal route, the portfolio,
  the price feed), whose own side checked and cut it first; the part then takes the fields it knows
  and applies the member's mask again;
* a socket follows a part's symbols only while the part is switched on (``Dialect.recheck`` runs
  after every change), inside the feed's capacity rules.
"""

from __future__ import annotations

from typing import Any

from . import chain, chart, goals, household, journal, ownlist, regime, scans
from .partread import READS_A_MINUTE, Pace
from .switches import Switches


def install(plane: Any, service: Any) -> None:
    """Seat the switches and the parts. Called once, after the socket's dialect and the shared
    lists (``books.install``)."""
    dialect, viewer = plane.dialect, service.viewer
    switches = plane.switches = Switches(service.store, clock=service.clock)
    viewer.switches = switches  # ``/me`` says which parts are on
    plane.parts["switches"] = switches.run

    # One pace for every read a member's screens cost OpenAlgo through ``partread``: each member's
    # own count, so that no member's phone can use up what another's needs.
    pace = Pace(READS_A_MINUTE, "part_busy")

    own = ownlist.OwnLists(service.store, plane.internal, plane.symbols, switches,
                           clock=service.clock, pace=pace)  # fmt: skip
    own.dialect = dialect
    dialect.sources.append(own)
    dialect.last.append(own)  # its symbols are claimed after everyone else's
    viewer._own_list = own.route_own_list
    viewer._own_add = own.route_own_add
    viewer._own_remove = own.route_own_remove
    viewer._symbols = own.route_symbols
    plane.reports["own_lists"] = own.health
    plane.own = own

    charts = chart.Charts(http=plane.http, feed_url=service.settings.feed_url,
                          etc_dir=service.settings.etc_dir, symbols=plane.symbols, dialect=dialect,
                          market=plane.market, switches=switches, clock=service.clock,
                          client=plane.internal, pace=pace)  # fmt: skip
    viewer._chart = charts.route
    plane.closers.append(charts.close)
    plane.reports["charts"] = charts.health
    plane.charts = charts

    chains = chain.Chains(client=plane.internal, symbols=plane.symbols, dialect=dialect,
                          feed=plane.feed, charts=charts, switches=switches,
                          clock=service.clock)  # fmt: skip
    dialect.sources.append(chains)
    dialect.last.insert(0, chains)  # a chain's legs take no place from a list the owner shared
    plane.feed.mode_of = chains.mode_of
    viewer._chain = chains.route
    plane.reports["chains"] = chains.health
    plane.chains = chains
    _heard(plane.feed, charts, chains)

    shared = scans.Scans(client=plane.internal, symbols=plane.symbols, dialect=dialect,
                         switches=switches, clock=service.clock, pace=pace)  # fmt: skip
    dialect.sources.append(shared)
    dialect.last.insert(1, shared)  # nor do a scan's rows; a member's own list stays last
    viewer._scans = shared.route_scans
    viewer._scan = shared.route_scan
    plane.reports["scans"] = shared.health
    plane.scans = shared

    # Read when a screen asks and followed by no socket: nothing of these is a price.
    reads = {
        "journal": journal.Journal,
        "goals": goals.Goals,
        "regime": regime.Regimes,
        "household": household.Household,
    }
    asked = []
    for name, part in reads.items():
        made = part(client=plane.internal, switches=switches, clock=service.clock, pace=pace)
        setattr(viewer, f"_{name}", made.route)
        plane.reports[name] = made.health
        asked.append(made)

    def changed(member_id: int) -> None:
        # The own list's rows stay as read: a switch changes none of them, ``OwnLists.keys`` asks
        # the switch itself, and a source left without an answer would stop the socket letting go
        # of anything (``Dialect.recheck`` drops only once every source has one).
        own.changed(member_id)
        charts.forget(member_id)
        chains.forget(member_id)
        shared.forget(member_id)
        for part in asked:
            part.forget(member_id)
        dialect.settle_now(member_id)

    switches.on_change.append(changed)


def _heard(feed: Any, charts: Any, chains: Any) -> None:
    """The feed link's ticks and claims go to the sockets, as ever, and then to the charts, whose
    one-minute candles are made of them, and to the chains, which keep a leg's first open interest
    of the day. A part comes after the phones, so it never costs one its tick."""
    to_sockets, claims, states = feed.on_tick, feed.on_claims, feed.on_state

    def ticked(key: str, data: dict[str, Any]) -> None:
        to_sockets(key, data)
        charts.tick(key, data)
        chains.tick(key, data)

    def claimed(allocated: frozenset[str]) -> None:
        claims(allocated)
        charts.bars.followed(allocated)

    def stated(state: str, since: int) -> None:
        states(state, since)
        if state == "reconnecting":
            charts.bars.broken()

    feed.on_tick, feed.on_claims, feed.on_state = ticked, claimed, stated
