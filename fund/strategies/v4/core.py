"""RESIDUAL-MOMENTUM v4 core: the shared rules for calm, ranging and nervous (see RULES.md).

Entry : at the close of a 4h bar, when close > close MOMENTUM_BARS ago (momentum > 0)
        AND close > SMA_LEN-bar simple average AND the residual score exists (not NaN).
        Buy at the next bar's open. Long only, spot. Which regimes may buy (calm, ranging,
        nervous; never free fall) is decided by the engine/bot.
Score : the ONLY change from v2. When more coins qualify than free slots, the highest score
        goes first. Score = residual momentum against BTC, after Kakushadze & Serur,
        "151 Trading Strategies" (SSRN 3247865), section 3.7, eq. 278-282:
          n = MOMENTUM_BARS, skip = max(1, round(n / 12)), r = coin 4h return, b = BTC 4h return,
          both shifted by `skip` bars (the paper's 1-in-12 skip).
          beta  = OLS slope of r on b (with intercept) = cov / var over the last 3n shifted
                  bars (at least n valid pairs, else NaN).
          score = sum(r over last n shifted bars) - beta x sum(b over the same bars).
        The intercept alpha is left out on purpose (eq. 279): the residual keeps the coin's own
        drift, which is exactly what we want to rank. BTC itself scores 0.
        Only the current bar and earlier bars are used. The BTC series comes from set_market();
        without it (or where BTC bars are missing) the score is NaN and there are NO signals:
        the strategy fails closed.
Exit  : no fixed profit target. Trailing stop at close - TRAIL_ATR x ATR(ATR_LEN), only
        ever raised. Time stop: MAX_HOLD_BARS bars (overrides config max_hold_bars).
        In free fall the shared free_fall rule tightens the stop to close - 1 x ATR.
Stop  : entry - STOP_ATR x ATR(ATR_LEN) of the signal bar, set at entry, never widened.
Size  : risk_usdt / (entry - stop), risk_usdt = 1% of equity x RISK_FRACTION,
        rounded down to the exchange step size. Sizing is done by the bot, not here.

The exam tunes the constants below with setattr on this module, so every function reads
them at call time. No orders are sent.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MOMENTUM_BARS = 180     # momentum lookback and residual formation window (180 x 4h = 30 days)
SMA_LEN = 50            # trend filter: close must be above this simple average
ATR_LEN = 14            # Wilder ATR
STOP_ATR = 3.0          # initial stop distance below entry, in ATRs
TRAIL_ATR = 4.0         # trailing stop distance below the close, in ATRs
MAX_HOLD_BARS = 120     # time stop (120 x 4h = 20 days)
BETA_WINDOW_MULT = 3    # beta estimated over BETA_WINDOW_MULT x MOMENTUM_BARS bars (paper: 36 vs 12 months)
SKIP_DIVISOR = 12       # skip = round(MOMENTUM_BARS / SKIP_DIVISOR) bars (paper: skip 1 of 12 months)

_MARKET = None   # pd.Series of BTC close indexed by open_time, set by the engine


def _utc_index(times) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(times)
    return idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")


def set_market(market_df):
    """Called by the backtest engine with the BTC frame (columns open_time, close)."""
    global _MARKET
    _MARKET = None if market_df is None else pd.Series(
        market_df["close"].to_numpy(float), index=_utc_index(market_df["open_time"]))


def _atr(df: pd.DataFrame, n: int) -> pd.Series:
    prev_c = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_c).abs(),
                    (df["low"] - prev_c).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _residual_score(df: pd.DataFrame, n: int) -> pd.Series:
    """Cumulative residual return vs BTC (section 3.7, eq. 278-282, alpha left out)."""
    if _MARKET is None:
        return pd.Series(np.nan, index=df.index)
    skip = max(1, round(n / SKIP_DIVISOR))
    win = BETA_WINDOW_MULT * n
    c = df["close"].astype(float)
    b_close = pd.Series(_MARKET.reindex(_utc_index(df["open_time"])).to_numpy(float), index=df.index)
    r = c.pct_change(fill_method=None)
    b = b_close.pct_change(fill_method=None)
    rs, bs = r.shift(skip), b.shift(skip)
    valid = rs.notna() & bs.notna()          # pairwise-valid rows only
    rs, bs = rs.where(valid), bs.where(valid)
    var = bs.rolling(win, min_periods=n).var().replace(0.0, np.nan)
    beta = rs.rolling(win, min_periods=n).cov(bs) / var
    return rs.rolling(n, min_periods=n).sum() - beta * bs.rolling(n, min_periods=n).sum()


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    n = int(MOMENTUM_BARS)
    c = df["close"]
    ind = pd.DataFrame(index=df.index)
    ind["close"] = c
    ind["atr"] = _atr(df, ATR_LEN)
    ind["sma"] = c.rolling(SMA_LEN).mean()
    ind["momentum"] = c / c.shift(n) - 1
    ind["score"] = _residual_score(df, n)
    ind["signal"] = ((ind["momentum"] > 0) & (c > ind["sma"])
                     & ind["score"].notna()).fillna(False).astype(bool)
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
