"""Scans every 4h file for a gap over 3 days followed by a price jump above 5x or below 0.2x
(a reused ticker or an unadjusted redenomination), and lists v2 exam trades in those coins.
Output: out_v2/data_splice.txt"""
import glob
import numpy as np, pandas as pd
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[2]
L = []
for f in sorted(glob.glob(str(ROOT / "fund/data/4h/*.csv.gz"))):
    d = pd.read_csv(f, usecols=["open_time", "close"]); t = pd.to_datetime(d.open_time, utc=True)
    g = t.diff().dt.total_seconds() / 86400; r = d.close / d.close.shift(1)
    for i in np.flatnonzero((g > 3) & ((r > 5) | (r < 0.2))):
        L.append(f"{Path(f).name}: row {i} at {t[i]}, gap {g[i]:.1f} days, close {d.close[i-1]} -> {d.close[i]} (x{r[i]:.4f})")
T = pd.read_csv(ROOT / "fund/reports/exam_trades_2026-12-14_v2.csv")
syms = {l.split(".csv")[0] for l in L}
L.append("v2 exam trades in these coins:")
L.append(T[T.symbol.isin(syms)][["symbol", "entry_time", "exit_time", "pnl", "reason"]].to_string())
(HERE / "out_v2" / "data_splice.txt").write_text("\n".join(L) + "\n"); print("\n".join(L))
