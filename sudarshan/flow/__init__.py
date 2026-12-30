"""Order flow (D17): who was the aggressor, minute by minute, from the price feed's pictures.

``README.md`` is the page to read first: what a side is worked out from, what is never given to a
side, and how the parts fit.

The pure parts perform no I/O of any kind: ``rows.py`` (price rows and their packing) and
``count.py`` (pictures to bars). The rest is the ``sudarshan-flow`` service (``python -m
sudarshan.flow``) on 127.0.0.1:5590: ``service``, ``engine``, ``feed``, ``master``, ``store``,
``push``, ``api``, ``config``. ``contract.py`` holds the names, limits, ops and words that the
service, OpenAlgo's bridge (``blueprints/sudarshan_flow.py``) and the page share. It ships off.
"""

__version__ = "0.1.0"
