"""The owner's own phone notifications (M10.6, D13): the service ``sudarshan-push``.

Beside Telegram, never in its place. The library in the folder above encrypts and sends; this
package holds what is the owner's alone: his key pair, his phones, his switches and the inbox the
alerts and OpenAlgo write to. The family's sender (``sudarshan/family/push.py``) shares the library
and nothing else: another account, another key pair, another store (README.md, "Two senders").

Nothing is imported here, so the sides that only write to the inbox load no more than they use.
"""

#: The version of this service's code (the release is the deploy tool's record; /health shows both).
__version__ = "0.1.0"
