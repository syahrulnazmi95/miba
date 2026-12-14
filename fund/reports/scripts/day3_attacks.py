"""SKEPTIC day 3 attacks on real BTC+ETH 4h data, 2018-01-01 to 2026-12-13 (in-sample, NOT the exam).

Writes fund/reports/scripts/out_day3/attacks.json and attacks_*.csv
Nothing in the engine, brake or strategies is edited. The one engine variant (look-ahead
impact) is built in memory from the source text of fund/bot/backtest.py with one line swapped.
"""
import copy, json, sys, types
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from fund.bot import backtest, regime, brake
from fund.bot.config import load_config
from fund.bot.data import load
from fund.strategies import load_all

OUT = Path(__file__).resolve().parent / "out_day3"
START = "2018-01-01"
btc, eth = load("BTCUSDT"), load("ETHUSDT")
P = {"BTCUSDT": btc, "ETHUSDT": eth}
cfg = load_config()
res = {}


def S(eq, tr=None):
    s = backtest.stats(eq, tr)
    return {k: (float(v) if v is not None else None) for k, v in s.items()}


def go(c=cfg, strategies=None, start=START, end=None, engine=backtest):
    return engine.run(P, btc, strategies or load_all(), c, start=start, end=end)


base = go()
tr = base.trades.copy()

# 1. P&L reconciliation: does each trade's pnl equal qty*exit*(1-fee) - qty*entry*(1+fee), and final equity = 200 + sum pnl?
fee = cfg["fee_rate_per_side"]
recon = tr.qty * tr.exit * (1 - fee) - tr.qty * tr.entry * (1 + fee) - tr.pnl
res["pnl_recon_max_abs_err"] = float(recon.abs().max())
res["final_equity_minus_200_plus_sum_pnl"] = float(base.equity.iloc[-1] - (200 + tr.pnl.sum()))

# 2. Same-bar exits (bars==0 means exited in the entry bar) and gap stops
res["same_bar_exits_by_reason"] = tr[tr.bars == 0].reason.value_counts().to_dict()
res["stops_worse_than_minus_1_2R"] = int(((tr.reason == "stop") & (tr.r < -1.2)).sum())
res["worst_trade_r"] = float(tr.r.min())
res["best_trade_r"] = float(tr.r.max())
tgt0 = tr[(tr.reason == "target") & (tr.bars == 0)]
res["target_exits_in_entry_bar"] = len(tgt0)

# 2b. Optimistic fill check: any stop exit priced ABOVE the bar's open (impossible if gap logic is right)?
def bar_of(sym, t):
    d = P[sym]; return d[d.open_time == pd.Timestamp(t)].iloc[0]
bad = 0
for _, x in tr[tr.reason == "stop"].iterrows():
    b = bar_of(x.symbol, x.exit_time)
    raw = x.exit / (1 - cfg["slippage_per_side"])
    if raw > b.open + 1e-9 or raw < b.low - 1e-9:
        bad += 1
res["stop_fills_outside_bar_range_or_above_open"] = bad
bad = 0
for _, x in tr[tr.reason == "target"].iterrows():
    b = bar_of(x.symbol, x.exit_time)
    raw = x.exit / (1 - cfg["slippage_per_side"])
    if raw > b.high + 1e-9 or raw < b.open - 1e-9 and raw < b.low:
        bad += 1
res["target_fills_outside_bar"] = bad

# 3. Entries while the RAW label (coin or BTC) already said free fall (3-bar confirmation lag)
lab = {s: regime.label(df).set_index("open_time") for s, df in P.items()}
ff = []
for _, x in tr.iterrows():
    t = pd.Timestamp(x.entry_time)
    ff.append(lab[x.symbol].loc[t, "raw_label"] == "free fall" or lab["BTCUSDT"].loc[t, "raw_label"] == "free fall")
tr["raw_free_fall_at_entry"] = ff
res["entries_with_raw_free_fall"] = int(sum(ff))
res["entries_with_raw_free_fall_pnl"] = float(tr.loc[tr.raw_free_fall_at_entry, "pnl"].sum())
res["entries_with_raw_free_fall_by_year"] = tr[tr.raw_free_fall_at_entry].assign(
    y=pd.to_datetime(tr.entry_time, utc=True).dt.year).groupby("y").size().to_dict()
# entries in a confirmed-free-fall effective regime (should be zero by construction)
data = backtest.prepare(P, btc, load_all())
eff_ff = 0
for _, x in tr.iterrows():
    d = data[x.symbol]; j = d["pos"][pd.Timestamp(x.entry_time)]
    eff_ff += d["regime"][j] in ("free fall", "unknown")
res["entries_in_effective_free_fall_or_unknown"] = int(eff_ff)
# share of time in each effective regime since START
for s in P:
    d = data[s]; m = pd.Series(d["regime"], index=pd.to_datetime(d["t"]))
    res[f"regime_share_{s}"] = m[m.index >= pd.Timestamp(START, tz="UTC")].value_counts(normalize=True).round(4).to_dict()

# 4. Brake bypass check: wrap brake.check, count verdicts; confirm every filled entry had ok=True
calls = {"ok": 0, "rejected": 0, "halt": 0, "reasons": {}}
orig = brake.check
def spy(order, acct, c, **kw):
    v = orig(order, acct, c, **kw)
    calls["ok" if v.ok else "rejected"] += 1
    calls["halt"] += int(v.halt)
    for r_ in v.reasons:
        key = r_.split(" ")[0] + " " + (r_.split(" ")[1] if len(r_.split(" ")) > 1 else "")
        calls["reasons"][key] = calls["reasons"].get(key, 0) + 1
    return v
brake.check = spy
r_spy = go()
brake.check = orig
res["brake_calls"] = calls
res["brake_ok_equals_trades"] = calls["ok"] == len(r_spy.trades)

# 5. Truncation look-ahead test on REAL data: trades closed before cut must be identical.
cut = "2020-06-01"
part = go(end=cut)
done = part.trades[part.trades.reason != "end of test"].reset_index(drop=True)
full_head = base.trades.iloc[:len(done)].reset_index(drop=True)
try:
    pd.testing.assert_frame_equal(full_head, done); res["truncation_test_real_data"] = "identical"
except AssertionError as e:
    res["truncation_test_real_data"] = "DIFFERENT: " + str(e)[:300]

# 6. Look-ahead impact: engine variant where entry sizing uses last known prices instead of bar t close.
src = Path(backtest.__file__).read_text()
old = "equity_now = mark(t) if open_pos else cash"
assert src.count(old) == 1
var = types.ModuleType("bt_variant"); var.__dict__["__name__"] = "fund.bot.bt_variant"; var.__package__ = "fund.bot"
sys.modules["fund.bot.bt_variant"] = var
exec(compile(src.replace(old, "equity_now = cash + sum(p.qty * p.last_px for p in open_pos.values())"), "bt_variant", "exec"), var.__dict__)
rv = go(engine=var)
res["no_lookahead_variant"] = S(rv.equity, rv.trades) | {"halts": [str(h[0]) for h in rv.halts]}
res["baseline"] = S(base.equity, base.trades) | {"halts": [str(h[0]) for h in base.halts]}

# 7. Diagnostics around the drawdown latch (NOT a relaxation of any rule, only to see 2023-2026)
#    7a. latch off: max_drawdown_pct 100 in a config COPY
c_nolatch = copy.deepcopy(cfg); c_nolatch["brake"]["max_drawdown_pct"] = 100
rn = go(c_nolatch)
res["latch_off_full"] = S(rn.equity, rn.trades)
rn.trades.to_csv(OUT / "attacks_trades_latch_off.csv", index=False)
#    7b. fresh $200 each calendar year, real brake on (= owner restarts every 1 Jan)
rows = []
for y in range(2018, 2027):
    ry = go(start=f"{y}-01-01", end=f"{y+1}-01-01")
    bh = backtest.buy_and_hold(btc, f"{y}-01-01", f"{y+1}-01-01")
    sy, sb = S(ry.equity, ry.trades), S(bh)
    by = ry.trades.groupby("strategy").pnl.sum().round(2).to_dict() if len(ry.trades) else {}
    rows.append({"year": y, "trades": sy.get("trades"), "return": sy["return"], "sharpe": sy["sharpe"],
                 "maxdd": sy["max_drawdown"], "win_rate": sy.get("win_rate"),
                 "halted_at": str(ry.halts[0][0]) if ry.halts else "", "pnl_by_strategy": by,
                 "bh_return": sb["return"], "bh_sharpe": sb["sharpe"], "bh_maxdd": sb["max_drawdown"]})
pd.DataFrame(rows).to_csv(OUT / "attacks_yearly_restart.csv", index=False)
#    7c. latch-off per strategy / per year
t = rn.trades.assign(year=pd.to_datetime(rn.trades.entry_time, utc=True).dt.year)
t.groupby("strategy").agg(trades=("pnl", "size"), pnl=("pnl", "sum"), win=("pnl", lambda x: (x > 0).mean()),
                          avg_r=("r", "mean")).to_csv(OUT / "attacks_latch_off_by_strategy.csv")
t.groupby("year").agg(trades=("pnl", "size"), pnl=("pnl", "sum"), win=("pnl", lambda x: (x > 0).mean()),
                      avg_r=("r", "mean")).to_csv(OUT / "attacks_latch_off_by_year.csv")
t.groupby("reason").agg(trades=("pnl", "size"), pnl=("pnl", "sum"), win=("pnl", lambda x: (x > 0).mean()),
                        avg_r=("r", "mean")).to_csv(OUT / "attacks_latch_off_by_reason.csv")
# double slippage, latch off
c2 = copy.deepcopy(c_nolatch); c2["slippage_per_side"] = 0.001
r2 = go(c2); res["latch_off_double_slip"] = S(r2.equity, r2.trades)
res["bh_btc_full"] = S(backtest.buy_and_hold(btc, START))

# 8. Drop-one-year (latch off): remove each year's trade P&L and see the sign of the total
tot = t.pnl.sum()
res["latch_off_total_pnl"] = float(tot)
res["latch_off_total_pnl_without_year"] = {int(y): float(tot - g.pnl.sum()) for y, g in t.groupby("year")}
res["latch_off_total_pnl_without_best_3_trades"] = float(tot - t.pnl.nlargest(3).sum())

(OUT / "attacks.json").write_text(json.dumps(res, indent=2, default=str))
print(json.dumps(res, indent=2, default=str))
print(pd.read_csv(OUT / "attacks_yearly_restart.csv").to_string())
for f in ("by_strategy", "by_year", "by_reason"):
    print(pd.read_csv(OUT / f"attacks_latch_off_{f}.csv").to_string())
