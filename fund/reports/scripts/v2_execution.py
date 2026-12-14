"""Attack 6: execution realism at a $200 account. Applies TODAY's Binance spot filters
(LOT_SIZE stepSize, NOTIONAL/MIN_NOTIONAL minNotional) to every trade in
fund/reports/exam_trades_2026-12-14_v2.csv. Filters fetched 2026-12-14 from the public endpoint
https://data-api.binance.vision/api/v3/exchangeInfo (no account); slim copy saved as
out_v2/binance_filters_2026-12-14.csv. Historical filters were different; delisted coins have none.
Usage: python3 v2_execution.py <path to exchangeInfo json>
Output: out_v2/execution.txt"""
import json, math, sys
import numpy as np, pandas as pd
from pathlib import Path
HERE = Path(__file__).resolve().parent; OUT = HERE / "out_v2"; ROOT = HERE.parents[2]
ex = json.load(open(sys.argv[1]))
rows = []
for s in ex["symbols"]:
    if s["quoteAsset"] != "USDT": continue
    f = {x["filterType"]: x for x in s["filters"]}
    mn = float(f.get("NOTIONAL", f.get("MIN_NOTIONAL", {})).get("minNotional", np.nan))
    rows.append({"symbol": s["symbol"], "status": s["status"], "step": float(f["LOT_SIZE"]["stepSize"]),
                 "min_qty": float(f["LOT_SIZE"]["minQty"]), "min_notional": mn})
F = pd.DataFrame(rows).set_index("symbol"); F.to_csv(OUT / "binance_filters_2026-12-14.csv")
T = pd.read_csv(ROOT / "fund/reports/exam_trades_2026-12-14_v2.csv")
T = T.join(F, on="symbol")
L = []; p = lambda *a: L.append(" ".join(str(x) for x in a))
p("trades:", len(T), "; symbols with no filter today (delisted/renamed):", sorted(T[T.step.isna()].symbol.unique()))
k = T.dropna(subset=["step"]).copy()
k["qty_r"] = np.floor(k.qty / k.step + 1e-9) * k.step
k["shrink"] = 1 - k.qty_r / k.qty
k["n_in"] = k.qty_r * k.entry; k["n_out"] = k.qty_r * k.exit
p("trades checked:", len(k))
p("min notional values seen:", k.min_notional.value_counts().to_dict())
p("qty below minQty after rounding:", int((k.qty_r < k.min_qty).sum()))
p("size lost to step rounding: median {:.3%}, mean {:.3%}, max {:.3%}".format(k.shrink.median(), k.shrink.mean(), k.shrink.max()))
p("trades losing >5% of size to rounding:", int((k.shrink > 0.05).sum()), "; >10%:", int((k.shrink > 0.10).sum()))
p("by symbol, worst rounding:"); p(k.groupby("symbol").shrink.max().sort_values(ascending=False).head(6).round(4).to_string())
p("entry below Binance minNotional after rounding:", int((k.n_in < k.min_notional).sum()))
p("EXIT below Binance minNotional (sell would be rejected, coin left as dust):", int((k.n_out < k.min_notional).sum()))
p(k[k.n_out < k.min_notional][["symbol", "entry_time", "n_in", "n_out", "min_notional", "reason", "pnl"]].round(3).to_string())
p("exits below $6 (whole CSV, unrounded):", int((T.qty * T.exit < 6).sum()))
k["pnl_rounded"] = k.pnl * (k.qty_r / k.qty)
p("total pnl on checked trades: as tested {:+.2f}, with qty rounded down {:+.2f}".format(k.pnl.sum(), k.pnl_rounded.sum()))
(OUT / "execution.txt").write_text("\n".join(L) + "\n"); print("\n".join(L))
