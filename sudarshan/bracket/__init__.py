"""A stop, a target and a trailing stop kept by the server for a position opened by hand (M5.20).

``README.md`` is the page to read first: which kind of stop is safer, how the parts fit, the
owner's defaults and the table of cases the tests follow.

Two halves share this package, and neither imports the other:

* **The watcher**, the service ``sudarshan-bracket`` (``python -m sudarshan.bracket``): ``service``,
  ``engine``, ``store``, ``feed``, ``orders``, ``gateway``, ``telling``, ``api``, ``config``. It
  judges prices with ``services/risk`` (through ``rules``) and asks OpenAlgo to close.
* **The sender**, inside OpenAlgo: ``sender`` and ``blueprints/sudarshan_bracket.py``. It reads the
  books, decides what may go and sends through the exit path every surface uses.

Both read ``contract`` (names, limits, seals), ``rules`` (pure) and ``words`` (what a trader reads).
It ships off: ``flag.stage()`` is ``off`` unless ``SUDARSHAN_BRACKET`` says otherwise.
"""
