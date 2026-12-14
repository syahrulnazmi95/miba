"""NERVOUS: the calm and ranging signals, at half risk, with 1.5x wider stops.

Entry : at the close of a 4h bar, when EITHER the calm signal or the ranging signal fires
        (see calm.py / ranging.py). If both fire, the calm rules apply. Buy at the next
        bar's open. Long only, spot.
Exit  : target = ranging target (middle band of the signal bar) if the ranging signal
        was used, else no target. Trailing stop for every nervous trade:
        close - 4.5 x ATR(14) (calm's 3 x ATR widened 1.5x), only ever raised.
        Time stop: exit at market after max_hold_bars (config, enforced by the engine/bot).
Stop  : entry - 1.5 x (entry - source strategy's stop), set at entry, never widened.
        Calm source: entry - 3 x ATR. Ranging source: 1.5x the distance to (lower band - 1.5 ATR).
Size  : risk_usdt / (entry - stop), risk_usdt = 1% of equity x 0.5 (half risk),
        rounded down to the exchange step size. Sizing is done by the bot, not here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import calm, ranging

NAME = "nervous"
RISK_FRACTION = 0.5

STOP_WIDEN = 1.5                            # stop distance = 1.5 x the source strategy's
TRAIL_ATR = calm.TRAIL_ATR * STOP_WIDEN     # 3.0 x 1.5 = 4.5 ATRs

SOURCE_CALM, SOURCE_RANGING, SOURCE_NONE = "calm", "ranging", ""


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    c_ind = calm.indicators(df)
    r_ind = ranging.indicators(df)
    shared = [col for col in r_ind.columns if col in c_ind.columns]   # close, atr: identical
    ind = pd.concat([c_ind, r_ind.drop(columns=shared)], axis=1)
    ind["source"] = np.where(ind["signal_calm"], SOURCE_CALM,
                             np.where(ind["signal_ranging"], SOURCE_RANGING, SOURCE_NONE))
    return ind


def entry(ind: pd.DataFrame) -> pd.Series:
    return (ind["signal_calm"] | ind["signal_ranging"]).astype(bool)


def initial_stop(row: pd.Series, entry_price: float) -> float:
    src = calm if row["source"] == SOURCE_CALM else ranging
    distance = entry_price - src.initial_stop(row, entry_price)
    if not np.isfinite(distance) or distance <= 0:
        return float("nan")                 # source stop invalid: no trade
    return float(entry_price - STOP_WIDEN * distance)


def target(row: pd.Series, entry_price: float) -> float | None:
    if row["source"] == SOURCE_RANGING:
        return ranging.target(row, entry_price)
    return None


def trail(row: pd.Series, stop: float, entry_price: float) -> float:
    new = row["close"] - TRAIL_ATR * row["atr"]
    return float(max(stop, new)) if np.isfinite(new) else float(stop)
