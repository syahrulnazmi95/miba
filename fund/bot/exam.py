"""The walk-forward exam. Rules are fixed HERE, before any result is seen.

    python3 -m fund.bot.exam --version v1   # writes fund/reports/exam_<date>.md
    python3 -m fund.bot.exam --version v2   # trend-hold, rules in fund/strategies/v2/RULES.md

Method
  - Test windows: 6 months each, 2019-01-01 to the last bar (2022 is inside).
  - Before each test window, TUNE on the 2 years just before it: try every combination
    in GRID and keep the one with the best return/risk (Sharpe) on those 2 years.
  - TEST the chosen settings on the next 6 months, which the tuning never saw.
  - Every test window starts with a fresh $200 (fix 3). A drawdown-brake halt in a
    window FAILS that window (fix 3).
  - Universe: top 200 by volume ON EACH DAY, delisted coins included.
  - Costs: fees + slippage from config. Also re-run with double slippage.
  - Benchmark: buy-and-hold BTC in the same windows, paying fee + slippage in and out.

PASS needs ALL of these (stitched test windows, base costs):
  1. return/risk (Sharpe) above buy-and-hold BTC's
  2. worst drop smaller than buy-and-hold BTC's
  3. at least 75% of windows finish without a brake halt
  4. at least 100 trades in total
  5. at least 5 years of test windows, including 2022
  6. (v2 onward, pre-registered) return/risk with DOUBLE slippage also beats buy-and-hold BTC
"""
from __future__ import annotations

import argparse
import importlib
import itertools
import json
import sys
from datetime import date

import numpy as np
import pandas as pd

from fund import strategies as strat_pkg

from . import backtest, universe as universe_mod
from .config import FUND_DIR, load_config
from .data import DATA_DIR, load

# Per strategy version: which module the tuning grid changes, the grid, and the universe size.
VERSIONS = {
    "v1": {"module": "fund.strategies.calm", "top_n": 200,
           "grid": {"EMA_LEN": [15, 20, 25], "STOP_ATR": [1.5, 2.0, 2.5]}},
    "v2": {"module": "fund.strategies.v2.core", "top_n": 20,
           "grid": {"MOMENTUM_BARS": [90, 180, 360], "TRAIL_ATR": [3, 4, 5]}},
    "v3": {"module": "fund.strategies.v3.core", "top_n": 20,
           "grid": {"MOMENTUM_BARS": [90, 180, 360], "TRAIL_ATR": [3, 4, 5]}},
    "v4": {"module": "fund.strategies.v4.core", "top_n": 20,
           "grid": {"MOMENTUM_BARS": [90, 180, 360], "TRAIL_ATR": [3, 4, 5]}},
}
TEST_START, TEST_MONTHS, TRAIN_YEARS = "2019-01-01", 6, 2
WARMUP_DAYS = 200                                                 # indicator history before a window
MIN_WINDOWS_CLEAN, MIN_TRADES, MIN_YEARS = 0.75, 100, 5


def windows(last: pd.Timestamp):
    start = pd.Timestamp(TEST_START, tz="UTC")
    while start < last:
        end = min(start + pd.DateOffset(months=TEST_MONTHS), last)
        yield start - pd.DateOffset(years=TRAIN_YEARS), start, end
        start = end


TUNED = None          # module whose constants the grid changes (set in main)
VERSION = "v1"


def set_params(p: dict):
    for k, v in p.items():
        setattr(TUNED, k, v)


def slice_prices(prices, start, end, universe):
    lo = start - pd.Timedelta(days=WARMUP_DAYS)
    allowed = set().union(*(v for d, v in universe.items() if start.date() <= d < end.date()))
    out = {}
    for s, df in prices.items():
        if s not in allowed and s != "BTCUSDT":
            continue
        sub = df[(df.open_time >= lo) & (df.open_time < end)]
        if len(sub) > 50:
            out[s] = sub.reset_index(drop=True)
    return out


def run_window(prices, btc, universe, cfg, params, start, end, regimes_cache):
    set_params(params)
    strats = strat_pkg.load_all(VERSION)
    px = slice_prices(prices, start, end, universe)
    mkt = btc[(btc.open_time >= start - pd.Timedelta(days=WARMUP_DAYS)) & (btc.open_time < end)]
    regs = {s: regimes_cache[s][1][(regimes_cache[s][0] >= px[s].open_time.iloc[0]) &
                                   (regimes_cache[s][0] < end)] for s in px}
    data = backtest.prepare(px, mkt, strats, regimes=regs)
    return backtest.run(px, mkt, strats, cfg, start=start, end=end, universe=universe, prepared=data)


def bh_btc(btc, start, end, cfg):
    s = btc[(btc.open_time >= start) & (btc.open_time < end)].set_index("open_time")["close"]
    c = cfg["fee_rate_per_side"] + cfg["slippage_per_side"]
    eq = 200 * (1 - c) * s / s.iloc[0]
    eq.iloc[-1] *= (1 - c)
    return eq


def stitch(curves: list[pd.Series]) -> pd.Series:
    out, level = [], 1.0
    for c in curves:
        if c.empty:
            continue
        r = c / c.iloc[0] * level
        level = r.iloc[-1]
        out.append(r)
    return pd.concat(out) * 200


def main(argv=None) -> int:
    global TUNED, VERSION
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1", choices=list(VERSIONS))
    VERSION = ap.parse_args(argv).version
    spec = VERSIONS[VERSION]
    TUNED = importlib.import_module(spec["module"])
    GRID = spec["grid"]
    cfg = load_config()
    universe = universe_mod.build(universe_mod.daily_volumes(), cfg, top_n=spec["top_n"],
                                  closes=universe_mod.daily_closes())
    symbols = sorted(set().union(*(v for d, v in universe.items() if d.year >= 2018)) | {"BTCUSDT"})
    prices = {s: load(s) for s in symbols if (DATA_DIR / "4h" / f"{s}.csv.gz").exists()}
    btc = prices["BTCUSDT"]
    print(f"{len(prices)} coins loaded, computing regimes once...", flush=True)
    regs = backtest.regimes_for(prices, btc)
    regimes_cache = {s: (prices[s].open_time.to_numpy(), regs[s]) for s in prices}
    defaults = {k: getattr(TUNED, k) for k in GRID}
    combos = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]

    rows, curves, curves2, bh_curves, all_trades = [], [], [], [], []
    for train_lo, start, end in windows(btc.open_time.iloc[-1]):
        best, best_sh = defaults, -np.inf
        for p in combos:
            r = run_window(prices, btc, universe, cfg, p, train_lo, start, regimes_cache)
            sh = backtest.stats(r.equity).get("sharpe", -np.inf) if not r.equity.empty else -np.inf
            if sh > best_sh + 1e-12:
                best, best_sh = p, sh
        test = run_window(prices, btc, universe, cfg, best, start, end, regimes_cache)
        cfg2 = {**cfg, "slippage_per_side": cfg["slippage_per_side"] * 2}
        test2 = run_window(prices, btc, universe, cfg2, best, start, end, regimes_cache)
        bh = bh_btc(btc, start, end, cfg)
        st, sb = backtest.stats(test.equity, test.trades), backtest.stats(bh)
        rows.append({"window": f"{start:%Y-%m} to {end:%Y-%m}", "settings": ", ".join(f"{k} {v}" for k, v in best.items()),
                     "trades": st.get("trades", 0), "return": st.get("return", 0.0),
                     "sharpe": st.get("sharpe", 0.0), "max_dd": st.get("max_drawdown", 0.0),
                     "bh_return": sb["return"], "bh_max_dd": sb["max_drawdown"],
                     "halted": bool(test.halts), "double_slip_return": backtest.stats(test2.equity).get("return", 0.0)})
        curves.append(test.equity); curves2.append(test2.equity); bh_curves.append(bh)
        if not test.trades.empty:
            all_trades.append(test.trades.assign(window=rows[-1]["window"]))
        print(rows[-1], flush=True)
    set_params(defaults)

    table = pd.DataFrame(rows)
    trades = pd.concat(all_trades) if all_trades else pd.DataFrame()
    S, S2, B = (backtest.stats(stitch(c)) for c in (curves, curves2, bh_curves))
    years = (pd.Timestamp(btc.open_time.iloc[-1]) - pd.Timestamp(TEST_START, tz="UTC")).days / 365.25
    clean = 1 - table.halted.mean()
    checks = {
        "1. return/risk beats buy-and-hold BTC": S["sharpe"] > B["sharpe"],
        "2. worst drop smaller than buy-and-hold BTC": S["max_drawdown"] > B["max_drawdown"],
        f"3. at least {MIN_WINDOWS_CLEAN:.0%} of windows without a brake halt": clean >= MIN_WINDOWS_CLEAN,
        f"4. at least {MIN_TRADES} trades": len(trades) >= MIN_TRADES,
        f"5. at least {MIN_YEARS} years tested, 2022 included": years >= MIN_YEARS,
    }
    if VERSION != "v1":
        checks["6. return/risk with double slippage beats buy-and-hold BTC"] = S2["sharpe"] > B["sharpe"]
    verdict = "PASS" if all(checks.values()) else "FAIL: " + "; ".join(k for k, ok in checks.items() if not ok)
    write_report(table, trades, S, S2, B, checks, verdict, clean, len(prices))
    # The gate reads exam_status.json. Only the version the config trades may write it, so an
    # exam of a candidate version can never switch off (or on) the running bot.
    name = "exam_status.json" if VERSION == cfg.get("strategy_version") else f"exam_status_{VERSION}.json"
    (FUND_DIR / "reports" / name).write_text(json.dumps({
        "date": date.today().isoformat(), "version": VERSION, "passed": verdict == "PASS", "verdict": verdict,
        "fund_sharpe": round(S["sharpe"], 3), "btc_sharpe": round(B["sharpe"], 3)}, indent=2) + "\n")
    print(verdict)
    return 0


def pct(x):
    return f"{x:+.1%}"


def write_report(table, trades, S, S2, B, checks, verdict, clean, n_coins):
    today = date.today().isoformat()
    tag = "" if VERSION == "v1" else f"_{VERSION}"
    L = [f"# Exam report: {today} (strategies {VERSION})", "",
         f"**VERDICT: {verdict}**", "",
         f"Walk-forward, {len(table)} test windows of {TEST_MONTHS} months from {TEST_START}, tuned on the "
         f"{TRAIN_YEARS} years before each. Fresh $200 per window. Universe: top {VERSIONS[VERSION]['top_n']} on each day "
         f"({n_coins} coins over time, delisted included). Made by `python3 -m fund.bot.exam --version {VERSION}`.", "",
         "## Overall (test windows stitched together)", "",
         "| | Return | Return/risk | Worst drop |", "|---|---|---|---|",
         f"| Fund (base costs) | {pct(S['return'])} | {S['sharpe']:.2f} | {pct(S['max_drawdown'])} |",
         f"| Fund (double slippage) | {pct(S2['return'])} | {S2['sharpe']:.2f} | {pct(S2['max_drawdown'])} |",
         f"| Buy-and-hold BTC | {pct(B['return'])} | {B['sharpe']:.2f} | {pct(B['max_drawdown'])} |", "",
         "## Pass checks", ""] + [f"- {'✅' if ok else '❌'} {k}" for k, ok in checks.items()] + [
         f"", f"Windows without a halt: {clean:.0%}. Total trades: {len(trades)}.", "",
         "## Every window", "",
         "| Window | Tuned settings | Trades | Return | Return/risk | Worst drop | BTC return | BTC worst drop | Halted | Return, 2x slippage |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in table.itertuples():
        L.append(f"| {r.window} | {r.settings} | {r.trades} | {pct(r._4)} | {r.sharpe:.2f} | {pct(r.max_dd)} | "
                 f"{pct(r.bh_return)} | {pct(r.bh_max_dd)} | {'YES' if r.halted else 'no'} | {pct(r.double_slip_return)} |")
    if not trades.empty:
        L += ["", "## Where the money came from", "", "| Strategy | Trades | P&L $ | Win rate |", "|---|---|---|---|"]
        for k, g in trades.groupby("strategy"):
            L.append(f"| {k} | {len(g)} | {g.pnl.sum():+.2f} | {(g.pnl > 0).mean():.0%} |")
        L += ["", "| Exit reason | Trades | P&L $ |", "|---|---|---|"]
        for k, g in trades.groupby("reason"):
            L.append(f"| {k} | {len(g)} | {g.pnl.sum():+.2f} |")
        top = trades.groupby("symbol").pnl.sum().sort_values()
        L += ["", f"Best coins: {', '.join(f'{s} {v:+.2f}' for s, v in top.tail(5)[::-1].items())}",
              f"Worst coins: {', '.join(f'{s} {v:+.2f}' for s, v in top.head(5).items())}"]
        trades.to_csv(FUND_DIR / "reports" / f"exam_trades_{today}{tag}.csv", index=False)
    (FUND_DIR / "reports" / f"exam_{today}{tag}.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
