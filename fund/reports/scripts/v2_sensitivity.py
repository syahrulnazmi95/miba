"""Attack 1b: the constants the exam never tuned, moved -25% / +25%, with the exam's tuned
MOMENTUM_BARS/TRAIL_ATR per window (v2_common.TUNED). Patched in memory with setattr on
fund.strategies.v2.core (no file edited). Fresh $200 per window, stitched like the exam.
Output: out_v2/sensitivity.csv"""
from multiprocessing import Pool
import pandas as pd
from v2_common import *
from fund.strategies.v2 import core

cfg, universe, prices, rc = setup()
cfg2 = {**cfg, "slippage_per_side": cfg["slippage_per_side"] * 2}
WIN = windows(prices)
VARIANTS = [("as tested", {}), ("MAX_HOLD_BARS 90", {"MAX_HOLD_BARS": 90}), ("MAX_HOLD_BARS 150", {"MAX_HOLD_BARS": 150}),
            ("MAX_HOLD_BARS 1000 (no time stop)", {"MAX_HOLD_BARS": 1000}),
            ("STOP_ATR 2.25", {"STOP_ATR": 2.25}), ("STOP_ATR 3.75", {"STOP_ATR": 3.75}),
            ("SMA_LEN 38", {"SMA_LEN": 38}), ("SMA_LEN 62", {"SMA_LEN": 62})]


def one(v):
    label, patch = v
    saved = {k: getattr(core, k) for k in patch}
    for k, x in patch.items(): setattr(core, k, x)
    cur, cur2, n, halts = [], [], 0, 0
    for name, s, e in WIN:
        m, tr = TUNED[name]
        r = run_fixed(cfg, universe, prices, rc, m, tr, s, e)
        r2 = run_fixed(cfg2, universe, prices, rc, m, tr, s, e)
        cur.append(r.equity); cur2.append(r2.equity); n += len(r.trades); halts += bool(r.halts)
    for k, x in saved.items(): setattr(core, k, x)
    S, S2 = stitched_stats(cur), stitched_stats(cur2)
    return {"variant": label, "trades": n, "return": S["return"], "sharpe": S["sharpe"], "max_dd": S["max_drawdown"],
            "sharpe_2x": S2["sharpe"], "halted_windows": halts}


if __name__ == "__main__":
    with Pool(3) as p:
        rows = p.map(one, VARIANTS)
    D = pd.DataFrame(rows); D.to_csv(OUT / "sensitivity.csv", index=False); print(D.round(4).to_string())
