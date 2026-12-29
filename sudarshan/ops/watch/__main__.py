"""``python -m sudarshan.ops.watch``: one run of the watch (the timer's command).

``--check`` reads and judges and prints one line per check, one for the name the certificate is
asked for by, and one for the outside heartbeat (whether a link is set, never the link); it writes
no file, records nothing and sends nothing, so it is safe to run by hand at any time. The unit is
given its settings from ``SETTINGS`` by systemd; a run by hand reads the file itself, so it judges by
the same ones.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from . import checks, heartbeat, readers, run

#: The unit's own settings file (sudarshan-watch.service, ``EnvironmentFile``).
SETTINGS = Path("/etc/sudarshan/watch.env")
CLOSED = (
    f"This account may not read {SETTINGS}, where the link is kept. Run the check as the "
    "sudarshan user."
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sudarshan.ops.watch")
    parser.add_argument("--check", action="store_true", help="print the checks; write nothing")
    args = parser.parse_args(argv)
    if not args.check:
        return run.run_once(run.settings_from(os.environ))
    readable = _as_the_unit()
    settings = run.settings_from(os.environ)
    state = run.load_state(settings.state_file)
    readings = readers.gather(
        time.time(), settings.app_dir, settings.env_file, state.get("master_date"),
        state.get("posture"),
    )  # fmt: skip
    for result in checks.run_checks(readings, state.get("memory") or {}):
        facts = " ".join(f"{name}={value}" for name, value in sorted(result.facts.items()))
        sys.stdout.write(f"{result.name:<20} {result.level:<8} {facts}\n")
    site = readers.site_name(settings.env_file)
    sys.stdout.write(f"{'certificate site':<20} {'set' if site else 'unknown':<8} {_site(site)}\n")
    found = heartbeat.links(os.environ)  # whether a link is set; it is never printed or asked for
    beat = found if isinstance(found, str) else "set"
    words = heartbeat.WORDS.get(beat, "An outside heartbeat is set up; each run sends it.")
    if beat == heartbeat.NOT_SET and not readable:
        beat, words = "unknown", CLOSED
    sys.stdout.write(f"{'heartbeat':<20} {beat:<8} {words}\n")
    return 0


def _as_the_unit() -> bool:
    """Take the unit's settings that this process was not started with; False when the file is
    there and this account may not read it."""
    from sudarshan.alerts.config import ConfigError, read_openalgo_env

    try:
        for name, value in read_openalgo_env(SETTINGS).items():
            os.environ.setdefault(name, value)
    except ConfigError as error:
        return isinstance(error.__cause__, FileNotFoundError)
    return True


def _site(site: str | None) -> str:
    """Which name the certificate check asks nginx for, so the owner can see it is his app's."""
    if site:
        return f"The certificate is asked for by the app's own address: {site}"
    return (
        "The app's own address is not known, so no certificate is checked (another site's is "
        f"never judged in its place). Add {readers.CERT_HOST_ENV}=<the app's address> to "
        "/etc/sudarshan/watch.env."
    )


if __name__ == "__main__":
    sys.exit(main())
