"""RANGING (switched OFF by fix 4: never buys; in ranging markets the bot waits).

Original rules, kept for the record: buy an oversold turn near the lower Bollinger band, sell at the middle band.

Entry : at the close of a 4h bar, when RSI(14) was below 30 on the PREVIOUS bar and is
        higher on THIS bar (turning up), and this bar closed below the middle band
        (20-bar SMA). Buy at the next bar's open. Long only, spot.
Exit  : target = middle band (20-bar SMA) of the signal bar, fixed at entry.
        Trail: stop stays put until a closed bar's high reaches the current middle band,
        then moves up to breakeven (entry price). Never lowered.
        Time stop: exit at market after max_hold_bars (config, enforced by the engine/bot).
Stop  : lower band - 1.5 x ATR(14), both of the signal bar, set at entry, never widened.
Size  : risk_usdt / (entry - stop), risk_usdt = 1% of equity x RISK_FRACTION,
        rounded down to the exchange step size. Sizing is done by the bot, not here.
"""
from __future__ import annotations

import pandas as pd

NAME = "ranging"
RISK_FRACTION = 1.0

BAND_LEN = 20           # Bollinger window (middle band = 20-bar SMA)
BAND_STD = 2.0          # Bollinger width in standard deviations (population std)
RSI_LEN = 14            # Wilder RSI
RSI_OVERSOLD = 30.0     # previous bar's RSI must be below this
ATR_LEN = 14            # Wilder ATR
STOP_ATR = 1.5          # stop distance below the lower band, in ATRs
ENABLED = False         # fix 4 (owner applied 2026-12-14): signal off here AND inside nervous


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    prev_c = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_c).abs(),
                    (df["low"] - prev_c).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + gain / loss)


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    ind = pd.DataFrame(index=df.index)
    ind["close"] = c
    ind["high"] = df["high"]
    ind["middle"] = c.rolling(BAND_LEN).mean()
    std = c.rolling(BAND_LEN).std(ddof=0)
    ind["lower"] = ind["middle"] - BAND_STD * std
    ind["rsi"] = _rsi(c, RSI_LEN)
    ind["atr"] = _atr(df, ATR_LEN)
    prev_rsi = ind["rsi"].shift(1)
    turn_up = (prev_rsi < RSI_OVERSOLD) & (ind["rsi"] > prev_rsi)
    ind["signal_ranging"] = (turn_up & (c < ind["middle"]) & ENABLED).fillna(False).astype(bool)
    return ind


def entry(ind: pd.DataFrame) -> pd.Series:
    return ind["signal_ranging"].astype(bool)


def initial_stop(row: pd.Series, entry_price: float) -> float:
    return float(row["lower"] - STOP_ATR * row["atr"])


def target(row: pd.Series, entry_price: float) -> float | None:
    return float(row["middle"])


def trail(row: pd.Series, stop: float, entry_price: float) -> float:
    if row["high"] >= row["middle"]:
        return float(max(stop, entry_price))
    return float(stop)
