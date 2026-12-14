"""CALM: buy the pullback to the 20-bar EMA in an uptrend.

Entry : at the close of a 4h bar, when the trend is up (close > 50-bar SMA > 200-bar SMA),
        the PREVIOUS bar's low touched or went below its 20-bar EMA, and THIS bar closed
        back above its 20-bar EMA. Buy at the next bar's open. Long only, spot.
Exit  : no fixed target. Trailing stop at close - 3 x ATR(14), only ever raised.
        Time stop: exit at market after max_hold_bars (config, enforced by the engine/bot).
Stop  : entry - 2 x ATR(14) of the signal bar, set at entry, never widened.
Size  : risk_usdt / (entry - stop), risk_usdt = 1% of equity x RISK_FRACTION,
        rounded down to the exchange step size. Sizing is done by the bot, not here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NAME = "calm"
RISK_FRACTION = 1.0

EMA_LEN = 20            # pullback line
SMA_FAST = 50           # trend filter
SMA_SLOW = 200          # trend filter
ATR_LEN = 14            # Wilder ATR
STOP_ATR = 2.0          # initial stop distance in ATRs
TRAIL_ATR = 3.0         # trailing stop distance in ATRs


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    prev_c = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_c).abs(),
                    (df["low"] - prev_c).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    ind = pd.DataFrame(index=df.index)
    ind["close"] = c
    ind["low"] = df["low"]
    ind["ema"] = c.ewm(span=EMA_LEN, adjust=False, min_periods=EMA_LEN).mean()
    ind["sma_fast"] = c.rolling(SMA_FAST).mean()
    ind["sma_slow"] = c.rolling(SMA_SLOW).mean()
    ind["atr"] = _atr(df, ATR_LEN)
    uptrend = (c > ind["sma_fast"]) & (ind["sma_fast"] > ind["sma_slow"])
    touched = ind["low"].shift(1) <= ind["ema"].shift(1)
    reclaimed = c > ind["ema"]
    ind["signal_calm"] = (uptrend & touched & reclaimed).fillna(False).astype(bool)
    return ind


def entry(ind: pd.DataFrame) -> pd.Series:
    return ind["signal_calm"].astype(bool)


def initial_stop(row: pd.Series, entry_price: float) -> float:
    return float(entry_price - STOP_ATR * row["atr"])


def target(row: pd.Series, entry_price: float) -> float | None:
    return None


def trail(row: pd.Series, stop: float, entry_price: float) -> float:
    new = row["close"] - TRAIL_ATR * row["atr"]
    return float(max(stop, new)) if np.isfinite(new) else float(stop)
