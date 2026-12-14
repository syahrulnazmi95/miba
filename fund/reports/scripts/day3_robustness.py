"""SKEPTIC day 3 robustness: move each parameter -25% / +25% by monkeypatching module constants
(no file edited). Real BTC+ETH 4h, 2018-01-01 to 2026-12-13, market = BTC. In-sample, NOT the exam.

Two configs per row: the real config (drawdown latch on) and a config COPY with the latch off
(brake.max_drawdown_pct = 100) so 2023-2026 is visible. Base costs (0.1% fee + 0.05% slippage per side).
Writes fund/reports/scripts/out_day3/robustness.csv
"""
import copy, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT))
import pandas as pd
from fund.bot import backtest
from fund.bot.config import load_config
from fund.bot.data import load
from fund.strategies import load_all, calm, ranging, nervous, free_fall

btc, eth = load("BTCUSDT"), load("ETHUSDT")
cfg = load_config()
cfg_nl = copy.deepcopy(cfg); cfg_nl["brake"]["max_drawdown_pct"] = 100

PARAMS = [  # (label, module, name, is_int)
    ("calm.STOP_ATR", calm, "STOP_ATR", False),
    ("calm.TRAIL_ATR", calm, "TRAIL_ATR", False),
    ("nervous.TRAIL_ATR", nervous, "TRAIL_ATR", False),
    ("nervous.STOP_WIDEN", nervous, "STOP_WIDEN", False),
    ("ranging.STOP_ATR", ranging, "STOP_ATR", False),
    ("free_fall.TRAIL_ATR", free_fall, "TRAIL_ATR", False),
    ("calm.EMA_LEN", calm, "EMA_LEN", True),
    ("ranging.BAND_LEN", ranging, "BAND_LEN", True),
]
ATR_GROUP = [p for p in PARAMS if not p[3]]


def run_both():
    out = {}
    for tag, c in (("latch_on", cfg), ("latch_off", cfg_nl)):
        r = backtest.run({"BTCUSDT": btc, "ETHUSDT": eth}, btc, load_all(), c, start="2018-01-01")
        s = backtest.stats(r.equity, r.trades)
        out[f"{tag}_trades"] = s["trades"]; out[f"{tag}_return"] = s["return"]
        out[f"{tag}_sharpe"] = s["sharpe"]; out[f"{tag}_maxdd"] = s["max_drawdown"]
        out[f"{tag}_win"] = s["win_rate"]
        if tag == "latch_off":
            g = r.trades.groupby("strategy").pnl.sum()
            for k in ("calm", "ranging", "nervous"):
                out[f"latch_off_pnl_{k}"] = g.get(k, 0.0)
        else:
            out["latch_on_halt"] = str(r.halts[0][0]) if r.halts else ""
    return out


rows = [{"param": "baseline", "value": "as written", **run_both()}]
for label, mod, name, is_int in PARAMS:
    orig = getattr(mod, name)
    for f in (0.75, 1.25):
        v = round(orig * f) if is_int else orig * f
        setattr(mod, name, v)
        try:
            rows.append({"param": label, "value": f"{v} ({f:+.0%} vs {orig})".replace("+75%", "-25%").replace("+125%", "+25%"), **run_both()})
        finally:
            setattr(mod, name, orig)
for f in (0.75, 1.25):
    saved = [(m, n, getattr(m, n)) for _, m, n, _ in ATR_GROUP]
    for m, n, o in saved:
        setattr(m, n, o * f)
    try:
        rows.append({"param": "ALL ATR multipliers", "value": f"x{f}", **run_both()})
    finally:
        for m, n, o in saved:
            setattr(m, n, o)
df = pd.DataFrame(rows)
df.to_csv(Path(__file__).resolve().parent / "out_day3" / "robustness.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(df.round(4).to_string())
