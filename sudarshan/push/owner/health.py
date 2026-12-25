"""``GET /health`` of sudarshan-push (D13), open on loopback: states and counts only, never an
address, a key, a title or a line. Built from what the service holds in memory."""

from __future__ import annotations

from typing import Any

from sudarshan.ops.release import installed_release

from . import __version__
from . import contract as c


def document(service: Any) -> dict[str, Any]:
    on = service.on
    return {
        "service": c.SERVICE,
        "release": installed_release(service.settings.deployed_tag_file),
        "version": __version__,
        "state": service.state,
        "push": "on" if on else "off",
        "phones": len(service.lanes),
        "failing": sum(1 for lane in service.lanes.values() if lane.failing),
        "kinds_on": sum(1 for value in service.prefs["kinds"].values() if value) if on else 0,
        "waiting": sum(len(lane) for lane in service.lanes.values()),
        "counts": dict(service.counts),
        "outcomes": service.outcomes(),
    }
