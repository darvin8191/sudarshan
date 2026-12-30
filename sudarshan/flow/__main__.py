"""``python -m sudarshan.flow``: the sudarshan-flow service (sudarshan-flow.service)."""

import sys

from sudarshan.flow.service import main

if __name__ == "__main__":
    sys.exit(main())
