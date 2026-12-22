"""SUDARSHAN's side of the AI assistant (M17): what keeps it read-only, what it reads with and how
its access ends.

The assistant is the owner's own AI app connected to OpenAlgo's remote MCP. No tool here can
place, change or cancel an order, change a setting or send a message. ``locks.py`` keeps remote
MCP from starting with settings that would allow orders, ``policy.py`` names every tool that may
run, and ``cutoff.py`` ends every access token at once when the kill switch goes on, the owner
disconnects the assistant or his password changes. README.md is the owner's guide and says what
each file holds.
"""
