"""TREND-HOLD v2 core: the shared rules for calm, ranging and nervous (see RULES.md).

Entry : at the close of a 4h bar, when close > close MOMENTUM_BARS ago (momentum > 0)
        AND close > SMA_LEN-bar simple average. Buy at the next bar's open. Long only, spot.
        Which regimes may buy (calm, ranging, nervous; never free fall) is decided by the
        engine/bot. When more coins qualify than free slots, the highest "score"
        (= momentum) goes first.
Exit  : no fixed profit target. Trailing stop at close - TRAIL_ATR x ATR(ATR_LEN), only
        ever raised. Time stop: MAX_HOLD_BARS bars (overrides config max_hold_bars).
        In free fall the shared free_fall rule tightens the stop to close - 1 x ATR.
Stop  : entry - STOP_ATR x ATR(ATR_LEN) of the signal bar, set at entry, never widened.
Size  : risk_usdt / (entry - stop), risk_usdt = 1% of equity x RISK_FRACTION,
        rounded down to the exchange step size. Sizing is done by the bot, not here.

The exam tunes the constants below with setattr on this module, so every function reads
them at call time. Indicators use only the current bar and earlier. No orders are sent.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MOMENTUM_BARS = 180     # momentum lookback (180 x 4h = 30 days)
SMA_LEN = 50            # trend filter: close must be above this simple average
ATR_LEN = 14            # Wilder ATR
STOP_ATR = 3.0          # initial stop distance below entry, in ATRs
TRAIL_ATR = 4.0         # trailing stop distance below the close, in ATRs
MAX_HOLD_BARS = 120     # time stop (120 x 4h = 20 days)


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    prev_c = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_c).abs(),
                    (df["low"] - prev_c).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    ind = pd.DataFrame(index=df.index)
    ind["close"] = c
    ind["atr"] = _atr(df, ATR_LEN)
    ind["sma"] = c.rolling(SMA_LEN).mean()
    ind["momentum"] = c / c.shift(MOMENTUM_BARS) - 1
    ind["signal"] = ((ind["momentum"] > 0) & (c > ind["sma"])).fillna(False).astype(bool)
    ind["score"] = ind["momentum"]
    return ind


def entry(ind: pd.DataFrame) -> pd.Series:
    return ind["signal"].fillna(False).astype(bool)


def initial_stop(row: pd.Series, entry_price: float) -> float:
    atr = row["atr"]
    if not np.isfinite(atr):
        return float("nan")
    return float(entry_price - STOP_ATR * atr)


def target(row: pd.Series, entry_price: float) -> float | None:
    return None


def trail(row: pd.Series, stop: float, entry_price: float) -> float:
    new = row["close"] - TRAIL_ATR * row["atr"]
    return float(max(stop, new)) if np.isfinite(new) else float(stop)
