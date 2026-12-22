"""Seats what the owner switches on for one member in the data plane (v0.26.0): the switches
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

from . import ownlist
from .switches import Switches


def install(plane: Any, service: Any) -> None:
    """Seat the switches and the parts. Called once, after the socket's dialect and the shared
    lists (``books.install``)."""
    dialect, viewer = plane.dialect, service.viewer
    switches = plane.switches = Switches(service.store, clock=service.clock)
    viewer.switches = switches  # ``/me`` says which parts are on
    plane.parts["switches"] = switches.run

    own = ownlist.OwnLists(service.store, plane.internal, plane.symbols, switches,
                           clock=service.clock)  # fmt: skip
    own.dialect = dialect
    dialect.sources.append(own)
    dialect.last.append(own)  # its symbols are claimed after everyone else's
    viewer._own_list = own.route_own_list
    viewer._own_add = own.route_own_add
    viewer._own_remove = own.route_own_remove
    viewer._symbols = own.route_symbols
    plane.reports["own_lists"] = own.health
    plane.own = own

    def changed(member_id: int) -> None:
        own.forget(member_id)
        dialect.settle_member(member_id)

    switches.on_change.append(changed)
