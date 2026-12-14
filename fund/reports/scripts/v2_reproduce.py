"""Re-run ONLY the 16 test windows with the settings the exam picked (no re-tuning) and check
that trades match fund/reports/exam_trades_2026-12-14_v2.csv. Saves per-window equity curves
(base, double slippage) and BTC buy-and-hold curves for the other scripts.
Outputs: out_v2/repro_summary.txt, out_v2/repro_equity_base.pkl, out_v2/repro_equity_2x.pkl,
         out_v2/repro_trades.csv, out_v2/repro_windows.csv"""
import pickle, time
import numpy as np, pandas as pd
from v2_common import *

cfg, universe, prices, rc = setup()
cfg2 = {**cfg, "slippage_per_side": cfg["slippage_per_side"] * 2}
btc = prices["BTCUSDT"]
cur, cur2, bh, trades, rows = {}, {}, {}, [], []
t0 = time.time()
for name, s, e in windows(prices):
    m, tr = TUNED[name]
    r = run_fixed(cfg, universe, prices, rc, m, tr, s, e)
    r2 = run_fixed(cfg2, universe, prices, rc, m, tr, s, e)
    cur[name], cur2[name] = r.equity, r2.equity
    bh[name] = exam.bh_btc(btc, s, e, cfg)
    st = backtest.stats(r.equity, r.trades); sb = backtest.stats(bh[name])
    rows.append({"window": name, "trades": st["trades"], "return": st["return"], "sharpe": st["sharpe"],
                 "max_dd": st["max_drawdown"], "halted": bool(r.halts), "halt": str(r.halts[0]) if r.halts else "",
                 "ret_2x": backtest.stats(r2.equity)["return"], "bh_return": sb["return"], "bh_sharpe": sb["sharpe"],
                 "bh_max_dd": sb["max_drawdown"]})
    trades.append(r.trades.assign(window=name))
    print(name, f"{time.time()-t0:.0f}s", rows[-1]["trades"], f"{rows[-1]['return']:+.4f}", flush=True)
T = pd.concat(trades); T.to_csv(OUT / "repro_trades.csv", index=False)
W = pd.DataFrame(rows); W.to_csv(OUT / "repro_windows.csv", index=False)
pickle.dump({"base": cur, "x2": cur2, "bh": bh}, open(OUT / "repro_equity.pkl", "wb"))
S = stitched_stats(list(cur.values())); S2 = stitched_stats(list(cur2.values())); B = stitched_stats(list(bh.values()))
ex = pd.read_csv(ROOT / "fund/reports/exam_trades_2026-12-14_v2.csv")
same = len(ex) == len(T) and np.allclose(ex.pnl.to_numpy(), T.pnl.to_numpy()) and (ex.symbol.to_numpy() == T.symbol.to_numpy()).all()
txt = (f"stitched base: return {S['return']:+.4f} sharpe {S['sharpe']:.4f} maxdd {S['max_drawdown']:.4f}\n"
       f"stitched 2x slip: return {S2['return']:+.4f} sharpe {S2['sharpe']:.4f} maxdd {S2['max_drawdown']:.4f}\n"
       f"stitched BTC B&H: return {B['return']:+.4f} sharpe {B['sharpe']:.4f} maxdd {B['max_drawdown']:.4f}\n"
       f"trades {len(T)} vs exam CSV {len(ex)}; identical symbols and pnl: {same}\n")
(OUT / "repro_summary.txt").write_text(txt); print(txt); print(W.to_string())
