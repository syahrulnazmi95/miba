"""Attack 2 (part a) and attacks 3/6 from the exam's own trade list only:
fund/reports/exam_trades_2026-12-14_v2.csv. No backtest run.
Outputs: out_v2/concentration.txt, out_v2/by_coin.csv, out_v2/by_year.csv, out_v2/by_window.csv,
         out_v2/top_trades.csv"""
import numpy as np, pandas as pd
from pathlib import Path
HERE = Path(__file__).resolve().parent; OUT = HERE / "out_v2"; ROOT = HERE.parents[2]
T = pd.read_csv(ROOT / "fund/reports/exam_trades_2026-12-14_v2.csv", parse_dates=["entry_time", "exit_time"])
L = []
p = lambda *a: L.append(" ".join(str(x) for x in a))
tot = T.pnl.sum(); pos = T.pnl[T.pnl > 0].sum()
p(f"trades {len(T)}, total pnl {tot:+.2f}, gross wins {pos:+.2f}, gross losses {T.pnl[T.pnl<0].sum():+.2f}")
s = T.sort_values("pnl", ascending=False)
for k in (1, 5, 10, 20, 44):
    v = s.pnl.head(k).sum()
    p(f"top {k} trades: {v:+.2f} = {v/tot:.1%} of net pnl, {v/pos:.1%} of gross wins; net without them {tot-v:+.2f}")
s.head(20).to_csv(OUT / "top_trades.csv", index=False)
p("top 10 trades:"); p(s.head(10)[["symbol", "strategy", "entry_time", "exit_time", "pnl", "r", "bars", "reason", "window"]].to_string())
p("\nby reason:"); p(T.groupby("reason").agg(n=("pnl", "size"), pnl=("pnl", "sum"), mean_r=("r", "mean"), max_bars=("bars", "max")).to_string())
p("\nbars held stats:"); p(T.bars.describe().to_string())
p("time exits bars value counts:", T[T.reason == "time"].bars.value_counts().to_dict())
p("non-time exits with bars>120:", int((T[T.reason != "time"].bars > 120).sum()))
p("trades with bars > 120:", int((T.bars > 120).sum()))
dur = (T.exit_time - T.entry_time) / pd.Timedelta(hours=4)
p("time exits: wall-clock bars between entry and exit (min/max):", dur[T.reason == "time"].min(), dur[T.reason == "time"].max())
# by coin
C = T.groupby("symbol").agg(n=("pnl", "size"), pnl=("pnl", "sum"), win=("pnl", lambda x: (x > 0).mean())).sort_values("pnl", ascending=False)
C.to_csv(OUT / "by_coin.csv")
p("\ncoins traded:", len(C), "; top 3 coins pnl", round(C.pnl.head(3).sum(), 2), f"= {C.pnl.head(3).sum()/tot:.1%} of net")
p("net without BTCUSDT trades:", round(tot - C.loc["BTCUSDT", "pnl"], 2), "; without BTC+ETH:", round(tot - C.loc[["BTCUSDT", "ETHUSDT"], "pnl"].sum(), 2))
p("coins with positive pnl:", int((C.pnl > 0).sum()), "negative:", int((C.pnl < 0).sum()))
p(C.head(10).round(3).to_string())
# by year of exit and by window
Y = T.groupby(T.exit_time.dt.year).agg(n=("pnl", "size"), pnl=("pnl", "sum")); Y.to_csv(OUT / "by_year.csv")
p("\nby exit year:"); p(Y.round(2).to_string())
Wn = T.groupby("window", sort=False).agg(n=("pnl", "size"), pnl=("pnl", "sum"), time_pnl=("pnl", lambda x: x[T.loc[x.index, "reason"] == "time"].sum()))
Wn.to_csv(OUT / "by_window.csv"); p("\nby window ($, each window starts at $200):"); p(Wn.round(2).to_string())
# execution: order sizes
T["notional_in"] = T.qty * T.entry; T["notional_out"] = T.qty * T.exit
p("\nentry notional $: ", T.notional_in.describe().round(2).to_dict())
for lim in (5, 6, 10, 15):
    p(f"entries below ${lim}: {(T.notional_in < lim).sum()}   exits below ${lim}: {(T.notional_out < lim).sum()}")
p("smallest 5 entries:"); p(T.nsmallest(5, "notional_in")[["symbol", "entry_time", "notional_in", "notional_out", "reason"]].to_string())
p("per-trade risk $ (pnl/r) describe:", (T.pnl / T.r).describe().round(3).to_dict())
p("worst trade in R:", round(T.r.min(), 3), "; trades worse than -1.2R:", int((T.r < -1.2).sum()))
p("same-bar entry/exit (bars==0):", int((T.bars == 0).sum()))
(OUT / "concentration.txt").write_text("\n".join(L) + "\n"); print("\n".join(L))
