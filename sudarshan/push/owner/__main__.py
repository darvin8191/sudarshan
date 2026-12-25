"""``python -m sudarshan.push.owner``: the sudarshan-push service (sudarshan-push.service)."""

import sys

from sudarshan.push.owner.service import main

sys.exit(main())
