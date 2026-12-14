"""Splits each fixed-setting run from v2_robustness.py into two halves (windows 1-7 = 2019-01..2022-07,
windows 8-16 = 2022-07..2026-12) and compares with BTC buy-and-hold over the same windows.
Inputs: out_v2/robustness_equity.pkl, out_v2/repro_equity.pkl. Output: out_v2/robustness_periods.csv"""
import pickle
import pandas as pd
from v2_common import OUT, stitched_stats
E = pickle.load(open(OUT / "robustness_equity.pkl", "rb"))
R = pickle.load(open(OUT / "repro_equity.pkl", "rb"))
names = list(R["bh"].keys())
bh1 = stitched_stats([R["bh"][w] for w in names[:7]])["sharpe"]; bh2 = stitched_stats([R["bh"][w] for w in names[7:]])["sharpe"]
rows = [{"setting": "exam (tuned)", "first_half_sharpe": stitched_stats([R["base"][w] for w in names[:7]])["sharpe"],
         "second_half_sharpe": stitched_stats([R["base"][w] for w in names[7:]])["sharpe"],
         "windows_positive": sum(R["base"][w].iloc[-1] > R["base"][w].iloc[0] for w in names)}]
for (m, t), (cur, _) in E.items():
    rows.append({"setting": f"{m}/{t}", "first_half_sharpe": stitched_stats(cur[:7])["sharpe"],
                 "second_half_sharpe": stitched_stats(cur[7:])["sharpe"],
                 "windows_positive": sum(c.iloc[-1] > c.iloc[0] for c in cur)})
D = pd.DataFrame(rows); D["btc_first_half"] = bh1; D["btc_second_half"] = bh2
D.to_csv(OUT / "robustness_periods.csv", index=False); print(D.round(3).to_string())
