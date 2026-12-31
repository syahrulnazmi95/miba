"""PAPER-MOMENTUM v3 core: the shared rules for calm, ranging and nervous (see RULES.md).

Source: Kakushadze & Serur, "151 Trading Strategies" (SSRN 3247865), sections used:
  - 3.1 eq. 267      : momentum over a formation period that SKIPS the most recent bars.
  - 3.1 eq. 268-270  : rank by risk-adjusted momentum = mean return / std of returns.
  - 4.1.1            : buy winners only when price is above a moving average.
  - 4.1.2            : dual momentum; the BTC regime switch (engine/bot) blocks buys in free fall.

Entry : at the close of 4h bar t, when
          momentum = close[t-SKIP] / close[t-SKIP-MOMENTUM_BARS] - 1 > 0
        AND close[t] > SMA_LEN-bar simple average
        AND the score below exists (std of formation returns > 0).
        SKIP = max(1, round(MOMENTUM_BARS / SKIP_DIVISOR)), computed at call time.
        Buy at the next bar's open. Long only, spot. Which regimes may buy (calm, ranging,
        nervous; never free fall) is decided by the engine/bot.
Score : mean / std (ddof=1) of the 4h close-to-close returns of bars t-SKIP-MOMENTUM_BARS+1
        .. t-SKIP (MOMENTUM_BARS returns, the skipped bars excluded). Highest score gets a
        free slot first. std 0 or NaN -> score NaN and no entry.
Exit  : no fixed profit target. Trailing stop at close - TRAIL_ATR x ATR(ATR_LEN), only
        ever raised. Time stop: MAX_HOLD_BARS bars (overrides config max_hold_bars).
        In free fall the shared free_fall rule tightens the stop to close - 1 x ATR.
Stop  : entry - STOP_ATR x ATR(ATR_LEN) of the signal bar, set at entry, never widened.
Size  : risk_usdt / (entry - stop), risk_usdt = 1% of equity x RISK_FRACTION,
        rounded down to the exchange step size. Sizing is done by the bot, not here.

The exam tunes the constants below with setattr on this module, so every function reads
them at call time (SKIP is derived from MOMENTUM_BARS inside indicators()). Indicators use
only the current bar and earlier bars. No orders are sent.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MOMENTUM_BARS = 180     # formation period (180 x 4h = 30 days)
SKIP_DIVISOR = 12       # paper's 1-in-12 skip: SKIP = max(1, round(MOMENTUM_BARS / 12)); not tuned
SMA_LEN = 50            # trend filter: close must be above this simple average
ATR_LEN = 14            # Wilder ATR
STOP_ATR = 3.0          # initial stop distance below entry, in ATRs
TRAIL_ATR = 4.0         # trailing stop distance below the close, in ATRs
MAX_HOLD_BARS = 120     # time stop (120 x 4h = 20 days)


def skip_bars() -> int:
    """SKIP_BARS for the current MOMENTUM_BARS (read at call time, never frozen at import)."""
    return max(1, round(MOMENTUM_BARS / SKIP_DIVISOR))


def __getattr__(name: str):
    # core.SKIP_BARS is a live value derived from the current MOMENTUM_BARS.
    if name == "SKIP_BARS":
        return skip_bars()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    prev_c = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_c).abs(),
                    (df["low"] - prev_c).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    n = int(MOMENTUM_BARS)
    skip = skip_bars()
    c = df["close"]
    ind = pd.DataFrame(index=df.index)
    ind["close"] = c
    ind["atr"] = _atr(df, ATR_LEN)
    ind["sma"] = c.rolling(SMA_LEN).mean()
    ind["momentum"] = c.shift(skip) / c.shift(skip + n) - 1

    r = c.pct_change().shift(skip)          # formation returns, skipped bars excluded
    mean = r.rolling(n, min_periods=n).mean()
    std = r.rolling(n, min_periods=n).std(ddof=1)
    valid = std.notna() & (std > 0)
    ind["score"] = (mean / std).where(valid)

    signal = (ind["momentum"] > 0) & (c > ind["sma"]) & valid
    ind["signal"] = signal.fillna(False).astype(bool)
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
