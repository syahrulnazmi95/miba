"""RANGING (v4 residual momentum): full-risk entries using the shared rules in core.py.

v4 buys in ranging regimes because RULES.md ("Everything else is exactly v2") keeps v2's
allowed regimes (owner option A, 2026-12-14). v1's ranging.py (switched off by fix 4) is
not used or changed.
Entry, score, exit, stop and time stop: exactly core.py (see its docstring and RULES.md).
Size  : 1% of equity at risk (RISK_FRACTION 1.0). Sizing is done by the bot, not here.
MAX_HOLD_BARS is looked up live from core, so exam tuning of core applies here too.
set_market() passes the BTC frame to core; without it there are no signals.
No orders are sent from here.
"""
from __future__ import annotations

import pandas as pd

from . import core

NAME = "ranging"
RISK_FRACTION = 1.0


def __getattr__(name: str):
    if name == "MAX_HOLD_BARS":
        return core.MAX_HOLD_BARS
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def set_market(m):
    core.set_market(m)


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    return core.indicators(df)


def entry(ind: pd.DataFrame) -> pd.Series:
    return core.entry(ind)


def initial_stop(row: pd.Series, entry_price: float) -> float:
    return core.initial_stop(row, entry_price)


def target(row: pd.Series, entry_price: float) -> float | None:
    return core.target(row, entry_price)


def trail(row: pd.Series, stop: float, entry_price: float) -> float:
    return core.trail(row, stop, entry_price)
