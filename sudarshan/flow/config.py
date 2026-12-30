"""Settings for sudarshan-flow (D17), read once at start.

The switch ``SUDARSHAN_ORDER_FLOW`` is set by the release in OpenAlgo's ``.env``
(``ops/deploy/openalgo-env.conf``), which the service reads for it, for ``API_KEY_PEPPER`` (its seal
keys), for where ``openalgo.db`` is and for any setting below. A value in the process environment wins
over the same name in ``.env``. Nothing secret is a setting.

| setting | default |
|---|---|
| ``SUDARSHAN_ORDER_FLOW`` | ``off`` (the release sets it) |
| ``SUDARSHAN_FLOW_HTTP_PORT`` | ``5590`` (127.0.0.1 only) |
| ``SUDARSHAN_FLOW_OPENALGO_URL`` | ``http://127.0.0.1:5000`` (the push; loopback only) |
| ``SUDARSHAN_FLOW_FEED_URL`` / ``SUDARSHAN_FLOW_FEED_ZMQ`` | ``http://127.0.0.1:5580`` / ``tcp://127.0.0.1:5581`` |
| ``SUDARSHAN_NSE_HOLIDAYS_FILE`` / ``SUDARSHAN_NSE_EXTRA_DAYS_FILE`` | the calendar files the other services read |
| ``SUDARSHAN_FLOW_LOG_LEVEL`` | ``INFO`` |
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from sudarshan.alerts.config import sqlite_path
from sudarshan.autologin.schedule import EXTRA_TRADING_DAYS_FILE, HOLIDAYS_FILE
from sudarshan.flow import contract as c
from sudarshan.ops.release import DEPLOYED_TAG_FILE
from sudarshan.signals.config import (  # the ring's own readers of OpenAlgo's .env
    ConfigError,
    merged_env,
    read_openalgo_env,
    read_pepper,
    switch,
)

__all__ = ["ConfigError", "Settings", "merged_env", "read_openalgo_env", "read_pepper",
           "setup_logging"]  # fmt: skip

REPO_ROOT = Path(__file__).resolve().parents[2]
OPENALGO_URL = "http://127.0.0.1:5000"
FEED_URL = "http://127.0.0.1:5580"
FEED_ZMQ = "tcp://127.0.0.1:5581"
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def setup_logging(level: str | None = None) -> None:
    """Our format on the system journal: states and counts, never a key or a token."""
    name = level or os.environ.get("SUDARSHAN_FLOW_LOG_LEVEL") or "INFO"
    logging.basicConfig(level=getattr(logging, name.strip().upper(), logging.INFO),
                        format=LOG_FORMAT, force=True)  # fmt: skip
    for library in ("httpx", "httpcore", "sqlalchemy"):
        logging.getLogger(library).setLevel(logging.WARNING)


def _loopback(env: Mapping[str, str], name: str, default: str, scheme: str) -> str:
    url = (env.get(name) or default).strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != scheme or (parts.hostname or "") not in LOOPBACK:
        raise ConfigError(f"{name} must be {scheme}:// on this server (127.0.0.1)")
    return url


def _port(env: Mapping[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    if not raw.isdigit() or not 0 < int(raw) < 65536:
        raise ConfigError(f"{name} must be a whole number from 1 to 65535")
    return int(raw)


@dataclass(frozen=True)
class Settings:
    enabled: bool
    http_port: int = c.PORT
    state_dir: Path = Path(c.STATE_DIR)
    openalgo_url: str = OPENALGO_URL
    feed_url: str = FEED_URL
    feed_zmq: str = FEED_ZMQ
    log_level: str = "INFO"
    app_dir: Path = REPO_ROOT
    env_file: Path = REPO_ROOT / ".env"
    #: openalgo.db, for the master contract; None when OpenAlgo's database is not SQLite.
    openalgo_db: Path | None = None
    deployed_tag_file: Path = DEPLOYED_TAG_FILE
    holidays_file: Path = Path(HOLIDAYS_FILE)
    extra_days_file: Path = Path(EXTRA_TRADING_DAYS_FILE)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """The settings in ``env`` (default: the process environment over OpenAlgo's ``.env``)."""
        if env is None:
            base = dict(os.environ)
            app_dir = Path(base.get("SUDARSHAN_OPENALGO_DIR") or REPO_ROOT)
            env_file = Path(base.get("SUDARSHAN_OPENALGO_ENV_FILE") or app_dir / ".env")
            env = merged_env(base, read_openalgo_env(env_file) if env_file.exists() else {})
        get = env.get
        app_dir = Path(get("SUDARSHAN_OPENALGO_DIR") or REPO_ROOT)
        state = get("SUDARSHAN_FLOW_STATE_DIR") or get("STATE_DIRECTORY") or c.STATE_DIR
        return cls(
            enabled=switch(env, c.SWITCH_ENV, False),
            http_port=_port(env, "SUDARSHAN_FLOW_HTTP_PORT", c.PORT),
            state_dir=Path(state.split(":")[0]),
            openalgo_url=_loopback(env, "SUDARSHAN_FLOW_OPENALGO_URL", OPENALGO_URL, "http"),
            feed_url=_loopback(env, "SUDARSHAN_FLOW_FEED_URL", FEED_URL, "http"),
            feed_zmq=_loopback(env, "SUDARSHAN_FLOW_FEED_ZMQ", FEED_ZMQ, "tcp"),
            log_level=(get("SUDARSHAN_FLOW_LOG_LEVEL") or "INFO").strip().upper(),
            app_dir=app_dir,
            env_file=Path(get("SUDARSHAN_OPENALGO_ENV_FILE") or app_dir / ".env"),
            openalgo_db=sqlite_path(get("DATABASE_URL") or "sqlite:///db/openalgo.db", app_dir),
            deployed_tag_file=Path(get("SUDARSHAN_DEPLOYED_TAG_FILE") or DEPLOYED_TAG_FILE),
            holidays_file=Path(get("SUDARSHAN_NSE_HOLIDAYS_FILE") or HOLIDAYS_FILE),
            extra_days_file=Path(get("SUDARSHAN_NSE_EXTRA_DAYS_FILE") or EXTRA_TRADING_DAYS_FILE),
        )
