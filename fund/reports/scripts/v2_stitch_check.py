"""Checks exam.stitch(): it divides every window by its FIRST point, so the first 4h bar of each
window (and BTC's entry fee+slippage) never counts. Re-stitches the saved curves with a $200 point
at each window's start instead. Uses out_v2/repro_equity.pkl. Output: out_v2/stitch_check.txt"""
import pickle
import pandas as pd
from v2_common import OUT, exam, backtest
R = pickle.load(open(OUT / "repro_equity.pkl", "rb"))
L = []
for key in ("base", "x2", "bh"):
    curves = list(R[key].values())
    fixed = []
    for c in curves:
        start = c.index[0] - pd.Timedelta(hours=4)
        fixed.append(pd.concat([pd.Series([200.0], index=[start]), c]))
    a, b = backtest.stats(exam.stitch(curves)), backtest.stats(exam.stitch(fixed))
    L.append(f"{key}: as exam  return {a['return']:+.4f} sharpe {a['sharpe']:.4f} maxdd {a['max_drawdown']:.4f} | "
             f"with $200 start point  return {b['return']:+.4f} sharpe {b['sharpe']:.4f} maxdd {b['max_drawdown']:.4f}")
first = pd.Series({k: v.iloc[0] for k, v in R["bh"].items()})
L.append("BTC curve first point per window (should be 200 if entry costs counted): " + ", ".join(f"{x:.2f}" for x in first.head(3)) + " ...")
(OUT / "stitch_check.txt").write_text("\n".join(L) + "\n"); print("\n".join(L))
