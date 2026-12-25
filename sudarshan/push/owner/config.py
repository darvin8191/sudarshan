"""Settings of sudarshan-push, read once at start (D13).

The unit's environment file is ``/etc/sudarshan/push.env``, which the deploy tool makes with the
switch off (``ops/deploy/push-env.conf``). The service cannot open that folder itself: systemd reads
the file before the start. From OpenAlgo's ``.env`` it takes one value, the pepper its seal keys
derive from, and keeps nothing else of it.

| setting | default |
|---|---|
| ``SUDARSHAN_PUSH`` | ``off``: no store is opened, no key is made, every request answers as off |
| ``SUDARSHAN_PUSH_HTTP_PORT`` | ``5589`` (127.0.0.1 only; never another port) |
| ``SUDARSHAN_PUSH_SUBJECT`` | empty: the contact the notification services get is a placeholder that names nobody; a ``mailto:`` or ``https:`` address of yours goes there instead |
| ``SUDARSHAN_PUSH_STATE_DIR`` | systemd's ``$STATE_DIRECTORY``, ``/var/lib/sudarshan-push`` |
| ``SUDARSHAN_PUSH_LOG_LEVEL`` | ``INFO`` (states and counts only) |
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from sudarshan.ops.release import DEPLOYED_TAG_FILE
from sudarshan.push import DEFAULT_SUBJECT, check_subject
from sudarshan.vault import VaultKeyError, pepper_from

from . import contract as c

REPO_ROOT = Path(__file__).resolve().parents[3]
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_ON = {"1", "on", "true", "yes"}
_OFF = {"0", "off", "false", "no"}


class ConfigError(ValueError):
    """The service cannot run with these settings; the message names the setting and the fix."""


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.strip().upper(), logging.INFO), format=LOG_FORMAT, force=True
    )
    # httpx names each request's address at INFO; common/push_http.py hides a phone's, and its
    # lines are not wanted here at all.
    for library in ("httpx", "httpcore", "sqlalchemy"):
        logging.getLogger(library).setLevel(logging.WARNING)


def _switch(env: Mapping[str, str], name: str) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw or raw in _OFF:
        return False
    if raw in _ON:
        return True
    raise ConfigError(f"{name} must be on or off. Correct it in {c.SETTINGS_FILE}")


def _port(env: Mapping[str, str]) -> int:
    raw = (env.get("SUDARSHAN_PUSH_HTTP_PORT") or "").strip()
    if not raw:
        return c.PORT
    if not raw.isdecimal() or not 0 < int(raw) < 65536:
        raise ConfigError("SUDARSHAN_PUSH_HTTP_PORT must be a whole number from 1 to 65535")
    return int(raw)


def _subject(env: Mapping[str, str]) -> str:
    raw = (env.get("SUDARSHAN_PUSH_SUBJECT") or "").strip()
    try:
        return check_subject(raw) if raw else DEFAULT_SUBJECT
    except ValueError:
        raise ConfigError(
            "SUDARSHAN_PUSH_SUBJECT must be a mailto: or an https: address, or empty"
        ) from None


def read_pepper(env_file: Path, env: Mapping[str, str]) -> str:
    """``API_KEY_PEPPER``, from the process environment or OpenAlgo's .env; the rest of that file
    is let go here."""
    if env.get("API_KEY_PEPPER"):
        values: Mapping[str, str | None] = env
    else:
        try:
            with env_file.open(encoding="utf-8") as handle:
                values = {"API_KEY_PEPPER": dotenv_values(stream=handle).get("API_KEY_PEPPER")}
        except OSError as exc:
            raise ConfigError(f"cannot read {env_file}") from exc
    try:
        return pepper_from(values)
    except VaultKeyError as exc:
        raise ConfigError(f"{exc}. Check API_KEY_PEPPER in OpenAlgo's .env") from exc


@dataclass(frozen=True)
class Settings:
    enabled: bool
    http_port: int = c.PORT
    state_dir: Path = Path(c.STATE_DIR)
    subject: str = DEFAULT_SUBJECT
    log_level: str = "INFO"
    env_file: Path = REPO_ROOT / ".env"
    deployed_tag_file: Path = DEPLOYED_TAG_FILE

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        get = env.get
        app_dir = Path(get("SUDARSHAN_OPENALGO_DIR") or REPO_ROOT)
        # systemd's StateDirectory= may list several paths separated by ':'; the first is ours.
        state = get("SUDARSHAN_PUSH_STATE_DIR") or get("STATE_DIRECTORY") or c.STATE_DIR
        return cls(
            enabled=_switch(env, c.SWITCH_ENV),
            http_port=_port(env),
            state_dir=Path(state.split(":")[0]),
            subject=_subject(env),
            log_level=(get("SUDARSHAN_PUSH_LOG_LEVEL") or "INFO").strip().upper(),
            env_file=Path(get("SUDARSHAN_OPENALGO_ENV_FILE") or app_dir / ".env"),
            deployed_tag_file=Path(get("SUDARSHAN_DEPLOYED_TAG_FILE") or DEPLOYED_TAG_FILE),
        )
