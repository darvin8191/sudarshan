"""One instrument of a universe, in a module of its own.

``universe.py`` places the option window for the screens and for the alert service's put-call ratio
and max pain alerts (sudarshan/alerts/market/chains.py), and that service has a third of the
screener's memory: it reads the window's rules without the runs and the indicators behind them.
"""

from __future__ import annotations

from typing import NamedTuple


class Member(NamedTuple):
    """One instrument of a universe, as the store's ``universe_member`` row names it."""

    key: str
    symbol: str
    exchange: str
    segment: str
    cas: bool = False
