"""FREE FALL: open nothing; tighten the stops of trades already open.

Entry : never. Spot cannot short, so a falling market is handled by staying out.
Exit  : no target. Trailing stop at close - 1 x ATR(14). The engine/bot uses this trail
        for any open trade when the next bar is labelled free fall, and never lowers a
        stop, so this only ever tightens. Time stop of max_hold_bars still applies.
Stop  : none (no entries). initial_stop returns NaN, which the engine rejects.
Size  : zero (RISK_FRACTION = 0.0).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NAME = "free fall"
RISK_FRACTION = 0.0

ATR_LEN = 14            # Wilder ATR
TRAIL_ATR = 1.0         # tightened stop distance below the close, in ATRs


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    prev_c = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_c).abs(),
                    (df["low"] - prev_c).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    ind = pd.DataFrame(index=df.index)
    ind["close"] = df["close"]
    ind["atr"] = _atr(df, ATR_LEN)
    return ind


def entry(ind: pd.DataFrame) -> pd.Series:
    return pd.Series(False, index=ind.index, dtype=bool)


def initial_stop(row: pd.Series, entry_price: float) -> float:
    return float("nan")


def target(row: pd.Series, entry_price: float) -> float | None:
    return None


def trail(row: pd.Series, stop: float, entry_price: float) -> float:
    new = row["close"] - TRAIL_ATR * row["atr"]
    return float(max(stop, new)) if np.isfinite(new) else float(stop)
