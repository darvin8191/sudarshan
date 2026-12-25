"""The Phone notifications page between Flask and the build (D13): /owner-sw.js is served fresh on
every load and may claim only an address no page has, so it stands in front of no screen, the
owner's or the family's; the family's worker is as it was; and the addresses the page uses are the
contract's."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_family_shell import INDEX, app, client, dist  # noqa: F401  the same stand-in build

from sudarshan.push.owner import contract

REPO = Path(__file__).resolve().parents[2]
WORKER = b"self.addEventListener('push', () => {});\n"
TYPES = (REPO / "frontend/src/sudarshan/push/types.ts").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def built(dist):  # noqa: F811
    (dist / "owner-sw.js").write_bytes(WORKER)
    return dist


def test_the_worker_is_revalidated_and_held_to_an_address_no_page_has(client):  # noqa: F811
    response = client.get("/owner-sw.js")
    assert response.status_code == 200 and response.data == WORKER
    assert response.headers["Cache-Control"] == "no-cache"
    assert response.headers["Service-Worker-Allowed"] == f"{contract.PAGE}/"
    assert response.mimetype == "text/javascript"
    # the family's own worker keeps its own scope, and neither can claim the other's pages
    assert client.get("/sw.js").headers["Service-Worker-Allowed"] == "/family/"


def test_a_build_without_it_is_a_clean_404(app, client, built):  # noqa: F811
    (built / "owner-sw.js").unlink()
    response = client.get("/owner-sw.js")
    assert response.status_code == 404 and app.raised_404 == []
    assert "Service-Worker-Allowed" not in response.headers


def test_the_page_is_the_app_and_never_the_family_shell(client):  # noqa: F811
    response = client.get(contract.PAGE)
    assert response.status_code == 200 and response.data == INDEX


def test_the_addresses_in_the_page_are_the_contracts():
    said = dict(re.findall(r"export const (\w+) = '([^']+)'", TYPES))
    assert said["API_PREFIX"] == contract.API_PREFIX and said["PAGE"] == contract.PAGE
    assert said["WORKER_URL"] == "/owner-sw.js" and said["WORKER_SCOPE"] == f"{contract.PAGE}/"
    api = (REPO / "frontend/src/sudarshan/push/api.ts").read_text(encoding="utf-8")
    routes = dict(re.findall(r"(\w+): \{ method: '\w+', path: '([^']+)'", api))
    assert routes == {spec.name: spec.route for spec in contract.OPS}
    methods = dict(re.findall(r"(\w+): \{ method: '(\w+)', path:", api))
    assert methods == {spec.name: spec.method.lower() for spec in contract.OPS}
    worker = (REPO / "frontend/public/owner-sw.js").read_text(encoding="utf-8")
    assert (
        f"'{contract.API_PREFIX}/state'" in worker and f"'{contract.API_PREFIX}/devices'" in worker
    )


def test_the_words_the_page_matches_and_shows_are_the_contracts():
    words = (REPO / "frontend/src/sudarshan/push/words.ts").read_text(encoding="utf-8")
    assert f"SERVER_OFF = '{contract.WORDS['off']}'" in words
    assert f"HIDDEN_LINE = '{contract.HIDDEN}'" in words
    assert f"{contract.SWITCH_ENV}=on" in words and contract.SETTINGS_FILE in words
    assert contract.BRAND in words


def test_every_page_a_tap_can_open_is_a_page_of_the_app():
    routes = (REPO / "frontend/src/App.tsx").read_text(encoding="utf-8")
    flask = (REPO / "blueprints/react_app.py").read_text(encoding="utf-8")
    for name in contract.PAGES:
        assert f'path="/{name}"' in routes, name
        assert f'"/{name}"' in flask, name
