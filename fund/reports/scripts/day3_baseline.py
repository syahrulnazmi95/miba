"""SKEPTIC day 3: in-sample baseline run of v1 strategies on BTC+ETH (NOT the exam).

    python3 -m fund.reports.scripts.day3_baseline   (or python3 fund/reports/scripts/day3_baseline.py from repo root)

Writes fund/reports/scripts/out_day3/baseline_*.csv / .json
"""
import copy, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from fund.bot import backtest, regime
from fund.bot.config import load_config
from fund.bot.data import load
from fund.strategies import load_all

OUT = Path(__file__).resolve().parent / "out_day3"
OUT.mkdir(exist_ok=True)
START, END = "2018-01-01", None


def bh_stats(df, start=START, end=END):
    eq = backtest.buy_and_hold(df, start, end)
    return eq, backtest.stats(eq)


def run(cfg, start=START, end=END, strategies=None):
    btc, eth = load("BTCUSDT"), load("ETHUSDT")
    return backtest.run({"BTCUSDT": btc, "ETHUSDT": eth}, btc, strategies or load_all(), cfg,
                        start=start, end=end)


def main():
    btc = load("BTCUSDT")
    cfg = load_config()
    cfg2 = copy.deepcopy(cfg); cfg2["slippage_per_side"] = 0.001
    out = {}
    for tag, c in (("base", cfg), ("double_slip", cfg2)):
        r = run(c)
        r.trades.to_csv(OUT / f"baseline_trades_{tag}.csv", index=False)
        r.equity.to_csv(OUT / f"baseline_equity_{tag}.csv")
        s = backtest.stats(r.equity, r.trades)
        s["halts"] = [(str(t), list(x)) for t, x in r.halts]
        s["daily_brakes"] = r.daily_brakes
        s["final_equity"] = float(r.equity.iloc[-1])
        out[tag] = s
        if tag == "base":
            tr = r.trades.copy()
            tr["year"] = pd.to_datetime(tr.entry_time, utc=True).dt.year
            g = lambda k: tr.groupby(k).agg(trades=("pnl", "size"), pnl_usdt=("pnl", "sum"),
                                            win_rate=("pnl", lambda x: (x > 0).mean()),
                                            avg_r=("r", "mean"), sum_r=("r", "sum"))
            g("strategy").to_csv(OUT / "baseline_by_strategy.csv")
            g("reason").to_csv(OUT / "baseline_by_reason.csv")
            g(["strategy", "reason"]).to_csv(OUT / "baseline_by_strategy_reason.csv")
            g("symbol").to_csv(OUT / "baseline_by_symbol.csv")
            # by calendar year: strategy equity return/maxDD vs BTC B&H
            rows = []
            bh_eq, _ = bh_stats(btc)
            for y in range(2018, 2027):
                lo, hi = pd.Timestamp(f"{y}-01-01", tz="UTC"), pd.Timestamp(f"{y+1}-01-01", tz="UTC")
                e = r.equity[(r.equity.index >= lo) & (r.equity.index < hi)]
                b = bh_eq[(bh_eq.index >= lo) & (bh_eq.index < hi)]
                ty = tr[tr.year == y]
                se, sb = backtest.stats(e), backtest.stats(b)
                rows.append({"year": y, "trades_entered": len(ty), "pnl_usdt": ty.pnl.sum(),
                             "win_rate": (ty.pnl > 0).mean() if len(ty) else np.nan,
                             "strat_return": se["return"], "strat_sharpe": se["sharpe"], "strat_maxdd": se["max_drawdown"],
                             "bh_return": sb["return"], "bh_sharpe": sb["sharpe"], "bh_maxdd": sb["max_drawdown"]})
            pd.DataFrame(rows).to_csv(OUT / "baseline_by_year.csv", index=False)
    bh_eq, sb = bh_stats(btc)
    out["buy_and_hold_btc"] = sb
    eth_eq, se = bh_stats(load("ETHUSDT"))
    out["buy_and_hold_eth"] = se
    (OUT / "baseline_summary.json").write_text(json.dumps(out, indent=2, default=float))
    print(json.dumps(out, indent=2, default=float))


if __name__ == "__main__":
    main()
