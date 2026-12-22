"""``python -m sudarshan.bracket``: the sudarshan-bracket service (sudarshan-bracket.service)."""

import sys

from sudarshan.bracket.service import main

if __name__ == "__main__":
    sys.exit(main())
