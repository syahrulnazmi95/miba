"""SKEPTIC day 3: same-bar re-entries (time exit at a bar's open, then a new entry in the same coin
at the same open). Reads out_day3/baseline_trades_base.csv, writes out_day3/reentry_check.txt"""
from pathlib import Path
import pandas as pd
OUT = Path(__file__).resolve().parent / "out_day3"
t = pd.read_csv(OUT / "baseline_trades_base.csv").reset_index()
p = t[["index", "symbol", "exit_time", "reason"]].rename(columns={"index": "pidx", "exit_time": "entry_time", "reason": "prev_reason"})
m = t.merge(p, on=["symbol", "entry_time"]); m = m[m["index"] != m.pidx]
txt = f"same-bar re-entries after an exit (excluding self): {len(m)} {m.prev_reason.value_counts().to_dict()} pnl {round(m.pnl.sum(), 4)}"
print(txt); (OUT / "reentry_check.txt").write_text(txt + "\n")
