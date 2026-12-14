"""SKEPTIC day 3 repro: entry sizing and the brake check at bar t's OPEN use bar t's CLOSE.

backtest.py:152  equity_now = mark(t) if open_pos else cash
mark(t) (backtest.py:103-111) values open positions at d["close"][j] of bar t, which is
4 hours in the future when the entry fills at bar t's open.

Repro: coin A is held. Coin B signals; its entry fills at the open of bar 6.
We change ONLY coin A's bar-6 close/low (things that happen after B's fill price is known).
If the engine had no look-ahead, B's entry quantity could not change.
Writes fund/reports/scripts/out_day3/repro_mark_lookahead.txt
"""
import sys, types
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from fund.bot import backtest, regime
from fund.bot.config import load_config

regime.label = lambda df: pd.DataFrame({"open_time": df["open_time"], "raw_label": "ranging",
                                        "confirmed_label": "ranging"})


def bars(c, lows=None):
    c = np.asarray(c, float)
    return pd.DataFrame({"open_time": pd.date_range("2020-01-01", periods=len(c), freq="4h", tz="UTC"),
                         "open": c, "high": c * 1.001, "low": lows if lows is not None else c * 0.999,
                         "close": c, "volume": 1.0, "quote_volume": 1e6})


def strat():
    m = types.SimpleNamespace(NAME="x", RISK_FRACTION=1.0)
    m.indicators = lambda df: pd.DataFrame({"close": df["close"], "i": np.arange(len(df))})
    m.entry = lambda ind: ind["i"].isin([2]) if ind["close"].iloc[0] == 100 else ind["i"].isin([5])
    m.initial_stop = lambda row, px: px * 0.97
    m.target = lambda row, px: None
    m.trail = lambda row, stop, px: stop
    return m


s = strat(); S = {"calm": s, "ranging": s, "nervous": s, "free fall": s}
cfg = load_config()
lines = []
for label, a_close6 in (("A closes bar 6 at 100 (unchanged)", 100.0), ("A closes bar 6 at 98 (later in the bar)", 98.0),
                        ("A crashes to 50 at bar-6 close", 50.0)):
    a = [100.0] * 12; a_low = np.array(a) * 0.999
    a_open = list(a)
    A = bars(a); A.loc[6, "close"] = a_close6; A.loc[6, "low"] = min(a_close6, 99.9)
    B = bars([200.0] * 12)
    r = backtest.run({"A": A, "B": B}, A, S, cfg)
    tb = r.trades[r.trades.symbol == "B"]
    qty = tb.qty.iloc[0] if len(tb) else None
    lines.append(f"{label}: B entry rows={len(tb)}, B qty={qty}, halts={r.halts}")
txt = "\n".join(lines)
print(txt)
(Path(__file__).resolve().parent / "out_day3" / "repro_mark_lookahead.txt").write_text(txt + "\n")
