"""Regime detector. Owned by REGIME.

Every bar gets one of: calm, ranging, nervous, free fall (or unknown when
there is not enough history). The label for a bar uses ONLY bars that closed
before it: features are computed on closes up to bar t-1, then applied to bar t.

Raw rules, checked in this order on each closed bar:
  free fall : close < 200-bar average AND close at least 15% below the 30-bar high
              OR close < 200-bar average AND 50-bar average < 200-bar average (fix 1)
  nervous   : 14-bar ATR% in the top 20% of its own last 2190 bars (1 year of 4h)
  calm      : close > 50-bar avg > 200-bar avg AND ADX(14) > 25
  ranging   : everything else
A move to a MORE cautious regime counts at once (fix 2). A move to a calmer
regime becomes official only after the raw label repeats 3 bars in a row.

    python3 -m fund.bot.regime              # today's market regime in one line
    python3 -m fund.bot.regime SOLUSDT      # a coin's effective regime
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

CAUTION = {"calm": 0, "ranging": 1, "nervous": 2, "free fall": 3, "unknown": 4}

# All thresholds in one place. Only the owner's "apply" changes them.
SMA_FAST, SMA_SLOW = 50, 200
FREEFALL_LOOKBACK, FREEFALL_DROP = 30, 0.15
ATR_LEN, VOL_WINDOW, VOL_MIN_HISTORY, VOL_PCTILE = 14, 2190, 1000, 0.80
ADX_LEN, ADX_TREND = 14, 25.0
CONFIRM_BARS = 3


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def features(df: pd.DataFrame) -> pd.DataFrame:
    """Indicators measured at the CLOSE of each bar (uses that bar and earlier)."""
    h, l, c = df["high"], df["low"], df["close"]
    prev_c = c.shift(1)
    tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    atr = _wilder(tr, ATR_LEN)

    up, down = h.diff(), -l.diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    plus_di = 100 * _wilder(pd.Series(plus_dm, index=df.index), ADX_LEN) / atr
    minus_di = 100 * _wilder(pd.Series(minus_dm, index=df.index), ADX_LEN) / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)

    f = pd.DataFrame(index=df.index)
    f["close"] = c
    f["sma_fast"] = c.rolling(SMA_FAST).mean()
    f["sma_slow"] = c.rolling(SMA_SLOW).mean()
    f["high_n"] = h.rolling(FREEFALL_LOOKBACK).max()
    f["drop_from_high"] = 1 - c / f["high_n"]
    f["atr_pct"] = atr / c
    f["atr_rank"] = f["atr_pct"].rolling(VOL_WINDOW, min_periods=VOL_MIN_HISTORY).rank(pct=True)
    f["adx"] = _wilder(dx, ADX_LEN)
    return f


def raw_labels(f: pd.DataFrame) -> pd.Series:
    out = pd.Series("ranging", index=f.index, dtype=object)
    calm = (f.close > f.sma_fast) & (f.sma_fast > f.sma_slow) & (f.adx > ADX_TREND)
    nervous = f.atr_rank >= VOL_PCTILE
    crash = (f.close < f.sma_slow) & (f.drop_from_high >= FREEFALL_DROP)
    bear_trend = (f.close < f.sma_slow) & (f.sma_fast < f.sma_slow)   # fix 1, owner applied 2026-12-14
    free_fall = crash | bear_trend
    out[calm] = "calm"
    out[nervous] = "nervous"
    out[free_fall] = "free fall"
    out[f[["sma_slow", "atr_rank", "adx", "high_n"]].isna().any(axis=1)] = "unknown"
    return out


def confirm(raw: pd.Series, n: int = CONFIRM_BARS) -> pd.Series:
    confirmed, current, streak_label, streak = [], "unknown", None, 0
    for lab in raw:
        if lab == streak_label:
            streak += 1
        else:
            streak_label, streak = lab, 1
        if lab == "unknown":
            current = "unknown"
        elif current == "unknown" or streak >= n:
            current = lab
        elif CAUTION[lab] > CAUTION[current]:      # fix 2 (owner applied 2026-12-14):
            current = lab                          # more danger counts at once
        confirmed.append(current)
    return pd.Series(confirmed, index=raw.index, dtype=object)


def label(df: pd.DataFrame) -> pd.DataFrame:
    """Per-bar labels usable for trading AT that bar: built from bars before it only."""
    f = features(df)
    raw_at_close = raw_labels(f)
    conf_at_close = confirm(raw_at_close)
    out = pd.DataFrame({"open_time": df["open_time"]})
    out["raw_label"] = raw_at_close.shift(1).fillna("unknown")
    out["confirmed_label"] = conf_at_close.shift(1).fillna("unknown")
    return out


def effective(coin: pd.DataFrame, market: pd.DataFrame) -> pd.Series:
    """The more cautious of the coin's own regime and the market (BTC) regime."""
    m = market.set_index("open_time")["confirmed_label"]
    c = coin.set_index("open_time")["confirmed_label"]
    m = m.reindex(c.index).fillna("unknown")
    pick = [a if CAUTION[a] >= CAUTION[b] else b for a, b in zip(c, m)]
    return pd.Series(pick, index=c.index)


def next_bar(df: pd.DataFrame) -> str:
    """Confirmed regime for the bar that opens after the last CLOSED bar in df."""
    return confirm(raw_labels(features(df))).iloc[-1]


def more_cautious(a: str, b: str) -> str:
    return a if CAUTION[a] >= CAUTION[b] else b


def explain(df: pd.DataFrame, name: str) -> str:
    """One line: the regime for the NEXT bar and why, with the real numbers."""
    f = features(df).iloc[-1]
    conf = confirm(raw_labels(features(df)))
    now = conf.iloc[-1]
    changes = conf.ne(conf.shift())
    since = df["open_time"][changes[changes].index[-1]]
    why = (f"close {f.close:,.2f} vs 50-avg {f.sma_fast:,.2f} / 200-avg {f.sma_slow:,.2f}, "
           f"{f.drop_from_high:.1%} below 30-bar high, volatility rank {f.atr_rank:.0%}, ADX {f.adx:.0f}")
    last_close = df["open_time"].iloc[-1] + pd.Timedelta(hours=4)
    return f"{name}: {now.upper()} since {since:%Y-%m-%d %H:%M} UTC (bar closed {last_close:%Y-%m-%d %H:%M} UTC) because {why}"


def main(argv=None) -> int:
    from .data import load
    argv = sys.argv[1:] if argv is None else argv
    print(explain(load("BTCUSDT"), "MARKET (BTC)"))
    for sym in argv:
        coin_df, mkt = load(sym), label(load("BTCUSDT"))
        print(explain(coin_df, sym))
        print(f"{sym} effective regime: {effective(label(coin_df), mkt).iloc[-1].upper()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
