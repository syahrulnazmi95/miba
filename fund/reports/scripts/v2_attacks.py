"""Attacks 2-4 that need re-runs or price data. Uses the exam's tuned settings per window
(v2_common.TUNED, copied from the exam report) and the curves saved by v2_reproduce.py.
Outputs: out_v2/attacks.json, out_v2/equal_weight_windows.csv, out_v2/drop_windows.csv"""
import copy, json, pickle
import numpy as np, pandas as pd
from v2_common import *
from fund.strategies.v2 import core

cfg, universe, prices, rc = setup()
btc = prices["BTCUSDT"]
WIN = windows(prices)
R = pickle.load(open(OUT / "repro_equity.pkl", "rb"))
T = pd.read_csv(ROOT / "fund/reports/exam_trades_2026-12-14_v2.csv", parse_dates=["entry_time", "exit_time"])
B = stitched_stats(list(R["bh"].values()))
S = stitched_stats(list(R["base"].values()))
out = {"baseline": {"fund": S, "btc": B}}
fee, slip = cfg["fee_rate_per_side"], cfg["slippage_per_side"]

# ---- 2a. Sharpe without the top-N trades, method A: subtract each trade's marked P&L path
def without_trades(rem):
    curves = []
    for name, _, _ in WIN:
        eq = R["base"][name].copy()
        for tr in rem[rem.window == name].itertuples():
            px = prices[tr.symbol].set_index("open_time")["close"].reindex(eq.index).ffill()
            contrib = pd.Series(0.0, index=eq.index)
            live = (eq.index >= tr.entry_time) & (eq.index < tr.exit_time)
            contrib[live] = tr.qty * px[live] - tr.qty * tr.entry * (1 + fee)
            contrib[eq.index >= tr.exit_time] = tr.pnl
            eq = eq - contrib
        curves.append(eq)
    return stitched_stats(curves)

top = T.sort_values("pnl", ascending=False)
for k in (5, 10, 20):
    out[f"methodA_without_top{k}"] = without_trades(top.head(k))
# sanity: removing ALL trades should give a flat 200 curve
out["methodA_sanity_remove_all_return"] = without_trades(T)["return"]

# ---- 2a. method B: block those entries in the universe (engine may take another coin instead)
def run_with_universe(u):
    curves, n = [], 0
    for name, s, e in WIN:
        m, tr = TUNED[name]
        r = run_fixed(cfg, u, prices, rc, m, tr, s, e)
        curves.append(r.equity); n += len(r.trades)
    st = stitched_stats(curves); st["trades"] = n
    return st

for k in (5, 10):
    u = {d: set(v) for d, v in universe.items()}
    for tr in top.head(k).itertuples():
        u[tr.entry_time.date()].discard(tr.symbol)
    out[f"methodB_block_top{k}_entries"] = run_with_universe(u)

# ---- 2b. no BTC trades at all (BTC still used as the market regime)
u = {d: set(v) - {"BTCUSDT"} for d, v in universe.items()}
out["no_btc_trades"] = run_with_universe(u)
u = {d: set(v) - {"BTCUSDT", "ETHUSDT"} for d, v in universe.items()}
out["no_btc_eth_trades"] = run_with_universe(u)

# ---- 2c. drop the best windows (both fund and BTC lose the same windows)
names = [w for w, _, _ in WIN]
wret = {w: R["base"][w].iloc[-1] / R["base"][w].iloc[0] - 1 for w in names}
rows = []
for k in (1, 2, 3):
    drop = sorted(names, key=lambda w: wret[w], reverse=True)[:k]
    keep = [w for w in names if w not in drop]
    f = stitched_stats([R["base"][w] for w in keep]); b = stitched_stats([R["bh"][w] for w in keep])
    rows.append({"dropped": "; ".join(drop), "fund_sharpe": f["sharpe"], "btc_sharpe": b["sharpe"],
                 "fund_dd": f["max_drawdown"], "btc_dd": b["max_drawdown"]})
pd.DataFrame(rows).to_csv(OUT / "drop_windows.csv", index=False)
out["drop_best_windows"] = rows
# sub-periods
for lab, ws in (("2019-2022H1", names[:7]), ("2022H2-2026", names[7:]), ("2023-2026", names[8:])):
    out[f"period_{lab}"] = {"fund": stitched_stats([R["base"][w] for w in ws]), "btc": stitched_stats([R["bh"][w] for w in ws])}

# ---- Sharpe difference: paired stationary block bootstrap on daily returns
fd = exam.stitch(list(R["base"].values())).resample("1D").last().dropna().pct_change().dropna()
bd = exam.stitch(list(R["bh"].values())).resample("1D").last().dropna().pct_change().dropna()
J = pd.concat([fd, bd], axis=1, keys=["f", "b"]).dropna().to_numpy()
rng = np.random.default_rng(7); n = len(J); diffs = []
sh = lambda x: x.mean() / x.std() * np.sqrt(365)
for _ in range(2000):
    idx = np.empty(n, int); i = 0
    while i < n:
        st0 = rng.integers(n); L = rng.geometric(1 / 20)
        take = min(L, n - i); idx[i:i + take] = (st0 + np.arange(take)) % n; i += take
    diffs.append(sh(J[idx, 0]) - sh(J[idx, 1]))
diffs = np.array(diffs)
out["bootstrap_sharpe_diff"] = {"days": int(n), "observed": float(sh(J[:, 0]) - sh(J[:, 1])),
                                "share_fund_better": float((diffs > 0).mean()),
                                "p05": float(np.quantile(diffs, 0.05)), "p95": float(np.quantile(diffs, 0.95))}
out["fund_sharpe_se_approx"] = float(np.sqrt((1 + 0.5 * sh(J[:, 0]) ** 2) / (n / 365)))

# ---- exposure: share of the time money is in coins (from the trade list)
eqs = exam.stitch(list(R["base"].values()))
# ---- live-brake view: on the stitched curve the peak never resets. When would a 15% latch fire?
peak, events = -np.inf, []
for t, v in eqs.items():
    peak = max(peak, v)
    if v <= peak * 0.85:
        events.append((str(t), float(v / peak - 1))); peak = v    # owner restart resets peak
out["stitched_15pct_latch_events"] = events
dd = eqs / eqs.cummax() - 1
out["stitched_worst_drop"] = {"value": float(dd.min()), "trough": str(dd.idxmin()), "peak": str(eqs[:dd.idxmin()].idxmax())}

# ---- 4. equal-weight buy-and-hold of the top-20 universe on each window's first day
ew_curves, ew_rows = [], []
c = fee + slip
for name, s, e in WIN:
    syms = sorted(universe.get(s.date(), set()))
    cols = {}
    for sym in syms:
        df = prices[sym]; sub = df[(df.open_time >= s) & (df.open_time < e)].set_index("open_time")["close"]
        if len(sub):
            cols[sym] = sub / sub.iloc[0]
    M = pd.DataFrame(cols).ffill()
    eq = 200 * (1 - c) * M.mean(axis=1); eq.iloc[-1] *= (1 - c)
    ew_curves.append(eq)
    st = backtest.stats(eq)
    ew_rows.append({"window": name, "coins": len(cols), "return": st["return"], "sharpe": st["sharpe"], "max_dd": st["max_drawdown"]})
pd.DataFrame(ew_rows).to_csv(OUT / "equal_weight_windows.csv", index=False)
out["equal_weight_top20"] = stitched_stats(ew_curves)

# ---- 3. look-ahead checks
la = {}
# (a) truncation: run 2022-01..2022-07 with (90,5); cut all prices at 2022-04-01. Trades closed before the cut must match.
cut = pd.Timestamp("2022-04-01", tz="UTC"); s, e = pd.Timestamp("2022-01-01", tz="UTC"), pd.Timestamp("2022-07-01", tz="UTC")
full = run_fixed(cfg, universe, prices, rc, 90, 5, s, e).trades
pc = {k: v[v.open_time < cut].reset_index(drop=True) for k, v in prices.items()}
rcc = {k: (a[a < cut], b[a < cut]) for k, (a, b) in rc.items()}
part = run_fixed(cfg, universe, pc, rcc, 90, 5, s, cut).trades
f1 = full[pd.to_datetime(full.exit_time) < cut - pd.Timedelta(hours=4)].reset_index(drop=True)
p1 = part[part.reason != "end of test"]; p1 = p1[pd.to_datetime(p1.exit_time) < cut - pd.Timedelta(hours=4)].reset_index(drop=True)
la["truncation_trades_compared"] = len(f1)
la["truncation_identical"] = bool(len(f1) == len(p1) and np.allclose(f1.pnl, p1.pnl) and (f1.symbol == p1.symbol).all())
# (b) indicators: core.indicators on data cut at bar k equals the full-data row k
df = prices["ETHUSDT"]; core.MOMENTUM_BARS = 180
fi = core.indicators(df); bad = 0
for k in (2000, 5000, 9000, len(df) - 2):
    ci = core.indicators(df.iloc[:k + 1])
    bad += int(not np.allclose(ci.iloc[-1][["atr", "sma", "momentum"]].astype(float), fi.iloc[k][["atr", "sma", "momentum"]].astype(float), equal_nan=True))
la["indicator_truncation_mismatches"] = bad
# (c) universe: rebuild from volumes cut BEFORE day D and compare with the full build for D
vol = universe_mod.daily_volumes()
mism = 0; dates = ["2020-03-13", "2021-05-20", "2022-05-10", "2022-11-09", "2024-03-05", "2026-06-01"]
for d in dates:
    D = pd.Timestamp(d, tz="UTC")
    ub = universe_mod.build(vol[vol.index < D].reindex(vol.index[vol.index <= D]), cfg, top_n=20)
    mism += int(ub[D.date()] != universe[D.date()])
la["universe_dates_checked"] = dates; la["universe_same_day_mismatches"] = mism
# (d) universe on day D changes if day D's own volume is multiplied by 1000 for a non-member?
d = pd.Timestamp("2022-05-10", tz="UTC"); v2 = vol.copy(); outsider = [x for x in vol.columns if x not in universe[d.date()] and vol.loc[d, x] > 0][0]
v2.loc[d, outsider] *= 1000
la["universe_reacts_to_same_day_volume"] = bool(universe_mod.build(v2, cfg, top_n=20)[d.date()] != universe[d.date()])
out["lookahead"] = la
core.MOMENTUM_BARS = 180


def conv(o):
    if isinstance(o, (np.floating, np.integer)): return o.item()
    if isinstance(o, np.bool_): return bool(o)
    return str(o)
(OUT / "attacks.json").write_text(json.dumps(out, indent=2, default=conv))
print(json.dumps(out, indent=2, default=conv))
