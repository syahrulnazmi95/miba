"""SKEPTIC v2 shared loader. Builds exactly what `python3 -m fund.bot.exam --version v2` builds
(top-20 universe, prices, regimes computed once) and caches it in the scratchpad.
Runs test windows with FIXED settings by calling fund.bot.exam.run_window (no file edited)."""
import os, pickle, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd
from fund.bot import backtest, exam, universe as universe_mod
from fund.bot.config import load_config
from fund.bot.data import DATA_DIR, load

OUT = Path(__file__).resolve().parent / "out_v2"
CACHE = Path(os.environ.get("V2_CACHE", "/tmp/claude-0/s/562914357249/scratchpad/v2_cache.pkl"))
import importlib
exam.VERSION = "v2"
exam.TUNED = importlib.import_module("fund.strategies.v2.core")
GRID = exam.VERSIONS["v2"]["grid"]
# tuned settings per window, copied from fund/reports/exam_2026-12-14_v2.md
TUNED = {
    "2019-01 to 2019-07": (180, 3), "2019-07 to 2020-01": (360, 4), "2020-01 to 2020-07": (360, 4),
    "2020-07 to 2021-01": (360, 4), "2021-01 to 2021-07": (360, 4), "2021-07 to 2022-01": (90, 5),
    "2022-01 to 2022-07": (90, 5), "2022-07 to 2023-01": (180, 4), "2023-01 to 2023-07": (90, 5),
    "2023-07 to 2024-01": (90, 5), "2024-01 to 2024-07": (360, 5), "2024-07 to 2025-01": (90, 5),
    "2025-01 to 2025-07": (180, 4), "2025-07 to 2026-01": (90, 3), "2026-01 to 2026-07": (90, 3),
    "2026-07 to 2026-12": (180, 4),
}


def setup():
    cfg = load_config()
    if CACHE.exists():
        d = pickle.loads(CACHE.read_bytes())
        return cfg, d["universe"], d["prices"], d["regimes_cache"]
    universe = universe_mod.build(universe_mod.daily_volumes(), cfg, top_n=20)
    symbols = sorted(set().union(*(v for d, v in universe.items() if d.year >= 2018)) | {"BTCUSDT"})
    prices = {s: load(s) for s in symbols if (DATA_DIR / "4h" / f"{s}.csv.gz").exists()}
    regs = backtest.regimes_for(prices, prices["BTCUSDT"])
    regimes_cache = {s: (prices[s].open_time.to_numpy(), regs[s]) for s in prices}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(pickle.dumps({"universe": universe, "prices": prices, "regimes_cache": regimes_cache}))
    return cfg, universe, prices, regimes_cache


def windows(prices):
    btc = prices["BTCUSDT"]
    out = []
    for _, s, e in exam.windows(btc.open_time.iloc[-1]):
        out.append((f"{s:%Y-%m} to {e:%Y-%m}", s, e))
    return out


def run_fixed(cfg, universe, prices, regimes_cache, mom, trail, start, end):
    return exam.run_window(prices, prices["BTCUSDT"], universe, cfg,
                           {"MOMENTUM_BARS": mom, "TRAIL_ATR": trail}, start, end, regimes_cache)


def stitched_stats(curves):
    return backtest.stats(exam.stitch(curves))
