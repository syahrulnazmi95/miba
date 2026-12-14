"""FREE FALL (v2): opens nothing; tightens open stops to close - 1 x ATR(14).

This is v1's shared free_fall rule, re-exported unchanged from fund.strategies.free_fall
so it lives in one place. RULES.md: "in free fall the stop tightens to close - 1 x ATR".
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

NAME = "free fall"
RISK_FRACTION = 0.0
