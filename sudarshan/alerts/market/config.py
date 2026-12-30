"""Settings for market alerts (M10.1), read once from the environment at start.

The unit reads ``/etc/sudarshan/alerts.env`` (cross-design R3: the release ships the default the
deploy writes when the key is absent; the owner's value is kept). Market alerts are off unless
``SUDARSHAN_MARKET_ALERTS=on``; the process exits only when they and order alerts are both off.
A value here the service cannot use keeps market alerts off and never stops order alerts
(service._market_settings): the Alerts page says which setting to correct.

| setting | default |
|---|---|
| ``SUDARSHAN_MARKET_ALERTS`` | ``off`` |
| ``SUDARSHAN_ALERTS_HTTP_PORT`` | ``5582`` (the sealed local API, 127.0.0.1 only) |
| ``SUDARSHAN_ALERTS_FEED_URL`` | ``http://127.0.0.1:5580`` (loopback only) |
| ``SUDARSHAN_ALERTS_FEED_ZMQ`` | ``tcp://127.0.0.1:5581`` (loopback only) |
| ``SUDARSHAN_ALERTS_MARKET_DAYS_FILE`` | ``/var/lib/sudarshan-feed/market_days.json``: MCX's and currency's days, as the price feed keeps them (feed/markets.py); read only |
| ``SUDARSHAN_MARKET_ALERTS_MAX_INSTRUMENTS`` | ``200`` (at most 300, the feed's quota) |
| ``SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE`` | ``500`` |
| ``SUDARSHAN_MARKET_ALERTS_KEEP_DAYS`` | ``100`` (never under 90) |
| ``SUDARSHAN_ALERTS_PORTFOLIO_URL`` | ``http://127.0.0.1:5583`` (loopback only): splits and bonuses (splits.py) |
| ``SUDARSHAN_ALERTS_SCREENER_URL`` | ``http://127.0.0.1:5584`` (loopback only): an index's own IV of the last year (ivs.py) |
| ``SUDARSHAN_MARKET_ALERTS_REPLAY`` | ``0`` (tests only: trust a replay's health) |
| ``SUDARSHAN_FEED_IV_UNIT`` | not set: IV alerts are refused when saved. ``fraction`` when the feed sends an option's IV as 0.185, ``percent`` when it sends 18.5; set it after reading one option's IV on a trading day |
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from sudarshan.alerts.config import ConfigError, _switch, is_loopback_url
from sudarshan.alerts.market.figures import IV_UNITS
from sudarshan.feed.config import STATE_DIR as FEED_STATE_DIR
from sudarshan.feed.markets import FILE as MARKET_DAYS

FEED_URL = "http://127.0.0.1:5580"
FEED_ZMQ = "tcp://127.0.0.1:5581"
HTTP_PORT = 5582
PORTFOLIO_URL = "http://127.0.0.1:5583"
SCREENER_URL = "http://127.0.0.1:5584"
#: The feed's quota for this client (cross-design R1); the service keeps under its own ceiling.
FEED_QUOTA = 300


def market_on(env: Mapping[str, str] | None = None) -> bool:
    """The switch alone, read before anything else (ConfigError for a value that is neither)."""
    return _switch(os.environ if env is None else env, "SUDARSHAN_MARKET_ALERTS", False)


def feed_url_of(env: Mapping[str, str] | None = None) -> str:
    """The feed's address with market alerts off, where nothing else is checked: the setting
    when it points at this server, else the default."""
    url = ((os.environ if env is None else env).get("SUDARSHAN_ALERTS_FEED_URL") or "").rstrip("/")
    return url if url.startswith("http://") and is_loopback_url(url) else FEED_URL


def http_port_of(env: Mapping[str, str] | None = None) -> int:
    """The local API's port with market alerts off, where nothing else is checked: the setting
    when it is a port number, else the default (the bridge reads "off" there, cross-design R3)."""
    raw = ((os.environ if env is None else env).get("SUDARSHAN_ALERTS_HTTP_PORT") or "").strip()
    return int(raw) if raw.isdigit() and 0 < int(raw) < 65536 else HTTP_PORT


def iv_unit_of(env: Mapping[str, str] | None = None) -> str | None:
    """The unit of the feed's IV, set by the owner and never guessed: "fraction" or "percent";
    None when it is not set. ConfigError for any other value."""
    raw = ((os.environ if env is None else env).get("SUDARSHAN_FEED_IV_UNIT") or "").strip().lower()
    if not raw:
        return None
    if raw not in IV_UNITS:
        raise ConfigError("SUDARSHAN_FEED_IV_UNIT must be fraction or percent, or left out")
    return raw


def _number(env: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number from {low} to {high}") from None
    if not low <= value <= high:
        raise ConfigError(f"{name} must be a whole number from {low} to {high}")
    return value


@dataclass(frozen=True)
class MarketSettings:
    enabled: bool
    http_port: int = HTTP_PORT
    feed_url: str = FEED_URL
    feed_zmq: str = FEED_ZMQ
    max_instruments: int = 200
    max_active: int = 500
    keep_days: int = 100
    replay: bool = False
    #: The feed's IV unit ("fraction" or "percent"); None: not set, IV alerts are refused.
    iv_unit: str | None = None
    portfolio_url: str = PORTFOLIO_URL
    screener_url: str = SCREENER_URL
    #: MCX's and currency's days, in the price feed's state folder.
    market_days_file: Path = Path(FEED_STATE_DIR) / MARKET_DAYS

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> MarketSettings:
        env = os.environ if env is None else env
        feed_url = (env.get("SUDARSHAN_ALERTS_FEED_URL") or FEED_URL).rstrip("/")
        if not (feed_url.startswith("http://") and is_loopback_url(feed_url)):
            raise ConfigError(
                "SUDARSHAN_ALERTS_FEED_URL must be http:// on this server (127.0.0.1)"
            )
        portfolio_url = (env.get("SUDARSHAN_ALERTS_PORTFOLIO_URL") or PORTFOLIO_URL).rstrip("/")
        if not (portfolio_url.startswith("http://") and is_loopback_url(portfolio_url)):
            raise ConfigError(
                "SUDARSHAN_ALERTS_PORTFOLIO_URL must be http:// on this server (127.0.0.1)"
            )
        screener_url = (env.get("SUDARSHAN_ALERTS_SCREENER_URL") or SCREENER_URL).rstrip("/")
        if not (screener_url.startswith("http://") and is_loopback_url(screener_url)):
            raise ConfigError(
                "SUDARSHAN_ALERTS_SCREENER_URL must be http:// on this server (127.0.0.1)"
            )
        feed_zmq = (env.get("SUDARSHAN_ALERTS_FEED_ZMQ") or FEED_ZMQ).strip()
        zmq = urlsplit(feed_zmq)
        if zmq.scheme != "tcp" or zmq.hostname != "127.0.0.1" or not zmq.port:
            raise ConfigError("SUDARSHAN_ALERTS_FEED_ZMQ must be tcp://127.0.0.1:<port>")
        return cls(
            enabled=market_on(env),
            http_port=_number(env, "SUDARSHAN_ALERTS_HTTP_PORT", HTTP_PORT, 1, 65535),
            feed_url=feed_url,
            feed_zmq=feed_zmq,
            max_instruments=_number(
                env, "SUDARSHAN_MARKET_ALERTS_MAX_INSTRUMENTS", 200, 1, FEED_QUOTA
            ),
            max_active=_number(env, "SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE", 500, 1, 2000),
            keep_days=_number(env, "SUDARSHAN_MARKET_ALERTS_KEEP_DAYS", 100, 90, 3650),
            replay=_switch(env, "SUDARSHAN_MARKET_ALERTS_REPLAY", False),
            iv_unit=iv_unit_of(env),
            portfolio_url=portfolio_url,
            screener_url=screener_url,
            market_days_file=Path(
                env.get("SUDARSHAN_ALERTS_MARKET_DAYS_FILE") or cls.market_days_file
            ),
        )
