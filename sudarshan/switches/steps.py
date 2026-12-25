"""The owner's one-time install, as the README and the Features page both give it (D25).

Four commands for an SSH session on the server, from a laptop or a phone. The three files come from
GitHub at the installed release, never from the app's own folder, which the app's account can
change. A test holds the README to these very lines.
"""

from __future__ import annotations

from typing import NamedTuple


class Step(NamedTuple):
    text: str  # what it does
    command: str
    see: str = ""  # what it prints when it worked


INSTALL = (
    Step(
        "Fetch the three files into a folder only root can read.",
        "sudo bash -c 'set -e; . /etc/sudarshan/deploy.env; "
        't="$(cat /var/lib/sudarshan/deployed_tag)"; '
        'u="https://raw.githubusercontent.com/${REPO#https://github.com/}/$t/sudarshan/switches/root"; '
        "install -d -m 700 /root/sudarshan-switches; cd /root/sudarshan-switches; "
        "for f in helper.py sudarshan-switches.service sudarshan-switches.path; do "
        'curl -fsSL "$u/$f" -o "$f"; done; echo "fetched the three files of $t"\'',
        "fetched the three files of (the release)",
    ),
    Step(
        "Put them in their places.",
        "sudo bash -c 'set -e; cd /root/sudarshan-switches; "
        "install -m 755 -o root -g root helper.py /usr/local/sbin/sudarshan-switches; "
        "install -m 644 -o root -g root sudarshan-switches.service sudarshan-switches.path "
        '/etc/systemd/system/; systemctl daemon-reload; echo "in place"\'',
        "in place",
    ),
    Step(
        "Start it, now and at every boot.",
        "sudo systemctl enable --now sudarshan-switches.path sudarshan-switches.service",
    ),
    Step(
        "Check it. This only reads and reports.",
        "cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m "
        "sudarshan.switches.check",
        "PASS on every line; a FAIL line says what to do",
    ),
)
