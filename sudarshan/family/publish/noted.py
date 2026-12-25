"""Whether OpenAlgo's note holds one switch for a member: the publisher's side of the parts that
read nothing else of OpenAlgo's (the view-only chart, a member's own list).

Those parts are made of what the family service already has (the price feed, its own rows), so
without this they would open on the family service's row alone. Asked for one kind and ref, it
answers the level the note holds, and ``NotShared`` (403) for anything the note does not hold:
a kind that is not a member's switch, another member's, one that has ended. Nothing else leaves.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..contract import MEMBER_KINDS, switch_ref_ok
from . import Grant, NotShared


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    kind, ref = fields["kind"], fields["ref"]
    if kind not in MEMBER_KINDS or not switch_ref_ok(kind, ref):
        raise NotShared(kind)
    return {"level": grant.need(kind, ref)}
