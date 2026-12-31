"""FREE FALL (v4): opens nothing; tightens open stops to close - 1 x ATR(14).

This is v1's shared free_fall rule, re-exported unchanged from fund.strategies.free_fall
so it lives in one place (as in v2). RULES.md: "free fall tightens to 1 ATR".
set_market() only passes the BTC frame on to core.py so the engine may call it on any
regime module; it has no effect on free fall's own logic.
Size: zero (RISK_FRACTION 0.0). No orders are sent from here.
"""
from __future__ import annotations

from fund.strategies.free_fall import (  # noqa: F401  (re-exported contract functions)
    entry,
    indicators,
    initial_stop,
    target,
    trail,
)

from . import core

NAME = "free fall"
RISK_FRACTION = 0.0


def set_market(m):
    core.set_market(m)
