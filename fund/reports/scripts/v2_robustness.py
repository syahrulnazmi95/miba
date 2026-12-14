"""Attack 1: every one of the 9 grid settings held FIXED for all 16 test windows (no tuning),
fresh $200 per 6-month window, stitched exactly like the exam (exam.stitch + backtest.stats).
Base costs and double slippage. Also records each combo's Sharpe on every 2-year TRAINING window
(the exact runs the exam used to choose), to check the tuning choice is reproduced.
Outputs: out_v2/robustness.csv, out_v2/robustness_windows.csv, out_v2/robustness_train.csv,
         out_v2/robustness_equity.pkl"""
import itertools, pickle
from multiprocessing import Pool
import numpy as np, pandas as pd
from v2_common import *

cfg, universe, prices, rc = setup()
cfg2 = {**cfg, "slippage_per_side": cfg["slippage_per_side"] * 2}
WIN = windows(prices)
COMBOS = list(itertools.product(GRID["MOMENTUM_BARS"], GRID["TRAIL_ATR"]))


def one(combo):
    m, tr = combo
    rows, cur, cur2, train = [], [], [], []
    for name, s, e in WIN:
        r = run_fixed(cfg, universe, prices, rc, m, tr, s, e)
        r2 = run_fixed(cfg2, universe, prices, rc, m, tr, s, e)
        st = backtest.stats(r.equity, r.trades)
        rows.append({"mom": m, "trail": tr, "window": name, "trades": st["trades"], "return": st["return"],
                     "sharpe": st["sharpe"], "max_dd": st["max_drawdown"], "halted": bool(r.halts),
                     "ret_2x": backtest.stats(r2.equity)["return"]})
        cur.append(r.equity); cur2.append(r2.equity)
        tr_lo = s - pd.DateOffset(years=exam.TRAIN_YEARS)
        rt = run_fixed(cfg, universe, prices, rc, m, tr, tr_lo, s)
        train.append({"mom": m, "trail": tr, "window": name,
                      "train_sharpe": backtest.stats(rt.equity).get("sharpe", np.nan) if not rt.equity.empty else np.nan})
    return combo, rows, cur, cur2, train


if __name__ == "__main__":
    with Pool(4) as p:
        res = p.map(one, COMBOS)
    btc = prices["BTCUSDT"]
    B = stitched_stats([exam.bh_btc(btc, s, e, cfg) for _, s, e in WIN])
    summ, allrows, alltrain, eq = [], [], [], {}
    for (m, tr), rows, cur, cur2, train in res:
        S, S2 = stitched_stats(cur), stitched_stats(cur2)
        W = pd.DataFrame(rows)
        summ.append({"MOMENTUM_BARS": m, "TRAIL_ATR": tr, "trades": int(W.trades.sum()), "return": S["return"],
                     "sharpe": S["sharpe"], "max_dd": S["max_drawdown"], "sharpe_2x": S2["sharpe"],
                     "return_2x": S2["return"], "max_dd_2x": S2["max_drawdown"], "halted_windows": int(W.halted.sum()),
                     "beats_btc_sharpe": S["sharpe"] > B["sharpe"], "beats_btc_2x": S2["sharpe"] > B["sharpe"],
                     "dd_better": S["max_drawdown"] > B["max_drawdown"]})
        allrows += rows; alltrain += train; eq[(m, tr)] = (cur, cur2)
    D = pd.DataFrame(summ); D.to_csv(OUT / "robustness.csv", index=False)
    pd.DataFrame(allrows).to_csv(OUT / "robustness_windows.csv", index=False)
    T = pd.DataFrame(alltrain); T.to_csv(OUT / "robustness_train.csv", index=False)
    pickle.dump(eq, open(OUT / "robustness_equity.pkl", "wb"))
    pd.set_option("display.width", 250)
    print("BTC stitched:", B)
    print(D.round(4).to_string())
    piv = T.pivot_table(index="window", columns=["mom", "trail"], values="train_sharpe")
    best = piv.idxmax(axis=1)
    print("argmax of train sharpe per window vs exam choice:")
    for w in piv.index:
        print(w, best[w], TUNED[w], best[w] == TUNED[w])
