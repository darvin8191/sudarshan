"""A request's small body is read before the app answers it, under the gthread worker (M17.9).

gunicorn keeps a connection open for the next request. When the app answers without having read the
body (a refusal: no right, a wrong seal, a request too many), the gthread worker reads what is left
of it after the answer, and that read takes everything the connection holds by then: the body and
the start of the next request. The next request then lies in gunicorn's own memory, while the worker
watches only the connection for it. Nobody answers it, and whoever sent it (an AI app, a service of
ours) waits until its own patience ends.

So under gthread a body of up to ``MAX_BYTES`` is read whole before the app runs, and the app is
given the same bytes: whatever it answers then, nothing is left to read. The wait for the body is no
new one: the worker waited for it after the answer.

Left as they are: the eventlet worker and the development server, where the next request is not lost;
a longer body, and one that does not say how long it is (gunicorn's own to mend).
"""

from __future__ import annotations

import io
from collections.abc import Callable, Iterable
from typing import Any

from utils import runtime

MAX_BYTES = 64 * 1024

WSGIApp = Callable[[dict[str, Any], Callable[..., Any]], Iterable[bytes]]


def small_length(environ: dict[str, Any]) -> int:
    """How long the request says its body is, from 1 byte to ``MAX_BYTES``; 0 for every other one."""
    said = environ.get("CONTENT_LENGTH") or ""
    if environ.get("HTTP_TRANSFER_ENCODING") or not (said.isascii() and said.isdigit()):
        return 0
    length = int(said) if len(said) <= 10 else 0
    return length if length <= MAX_BYTES else 0


class SmallBodyFirst:
    """The WSGI app inside, given its small bodies already read."""

    def __init__(self, app: WSGIApp) -> None:
        self.app = app

    def __call__(
        self, environ: dict[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        length = small_length(environ)
        if length and runtime.gthread_active():
            environ["wsgi.input"] = io.BytesIO(environ["wsgi.input"].read(length))
        return self.app(environ, start_response)


def install(app: Any) -> None:
    """For app.py, after its other wrappers: the outermost one covers what each of them refuses."""
    app.wsgi_app = SmallBodyFirst(app.wsgi_app)
