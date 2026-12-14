"""SKEPTIC day 3: sizing check and equity-peak timing on the baseline run.
Reads fund/reports/scripts/out_day3/baseline_trades_base.csv and baseline_equity_base.csv
(written by day3_baseline.py). Writes out_day3/sizing_check.txt
"""
from pathlib import Path
import pandas as pd
OUT = Path(__file__).resolve().parent / "out_day3"
t = pd.read_csv(OUT / "baseline_trades_base.csv", parse_dates=["entry_time", "exit_time"])
eq = pd.read_csv(OUT / "baseline_equity_base.csv", index_col=0, parse_dates=True).iloc[:, 0]
frac = {"calm": 1.0, "ranging": 1.0, "nervous": 0.5}
t["risk_usdt"] = t.pnl / t.r
prev_eq = eq.reindex(t.entry_time - pd.Timedelta(hours=4)).to_numpy()
t["target_risk"] = prev_eq * 0.01 * t.strategy.map(frac)
t["risk_ratio"] = t.risk_usdt / t.target_risk
t["notional_pct_equity"] = t.qty * t.entry / prev_eq
lines = [
    f"risk_usdt / (1% x RISK_FRACTION x equity at previous close): median {t.risk_ratio.median():.4f}, "
    f"min {t.risk_ratio.min():.4f}, max {t.risk_ratio.max():.4f}",
    f"trades with risk below 95% of target (cash-capped): {(t.risk_ratio < 0.95).sum()} of {len(t)}",
    f"trades with risk above 101% of target: {(t.risk_ratio > 1.01).sum()}",
    f"position size as % of equity: median {t.notional_pct_equity.median():.1%}, max {t.notional_pct_equity.max():.1%}",
    f"equity peak {eq.max():.2f} at {eq.idxmax()}; halt equity {eq.loc['2022-11-09'].min():.2f}; "
    f"final {eq.iloc[-1]:.2f}",
]
txt = "\n".join(lines); print(txt); (OUT / "sizing_check.txt").write_text(txt + "\n")
