"""The switches' tests: nothing here reads this machine's settings, services or network."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from switches_server import Server  # noqa: E402  (needs the line above)


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path)
