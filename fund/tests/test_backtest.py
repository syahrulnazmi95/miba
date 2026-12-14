"""Backtest engine tests with a dummy strategy, so the referee is checked before any player."""
import types

import numpy as np
import pandas as pd
import pytest

from fund.bot import backtest
from fund.bot.config import load_config


def bars(closes, opens=None, highs=None, lows=None, start="2020-01-01"):
    c = np.asarray(closes, float)
    o = np.asarray(opens, float) if opens is not None else c
    return pd.DataFrame({
        "open_time": pd.date_range(start, periods=len(c), freq="4h", tz="UTC"),
        "open": o, "high": highs if highs is not None else np.maximum(o, c) * 1.001,
        "low": lows if lows is not None else np.minimum(o, c) * 0.999,
        "close": c, "volume": 1.0, "quote_volume": 1e6,
    })


def dummy(signal_at, stop_pct=0.03, target_pct=None, risk=1.0):
    m = types.SimpleNamespace(NAME="x", RISK_FRACTION=risk)
    m.indicators = lambda df: pd.DataFrame({"close": df["close"], "i": np.arange(len(df))})
    m.entry = lambda ind: ind["i"].isin(signal_at)
    m.initial_stop = lambda row, px: px * (1 - stop_pct)
    m.target = lambda row, px: px * (1 + target_pct) if target_pct else None
    m.trail = lambda row, stop, px: stop
    return m


def flat_strats(**kw):
    s = dummy(**kw)
    return {"calm": s, "ranging": s, "nervous": s, "free fall": dummy(signal_at=[])}


@pytest.fixture
def cfg():
    c = load_config()
    c = {**c, "brake": dict(c["brake"])}
    return c


@pytest.fixture
def patch_regime(monkeypatch):
    """Force every bar to 'ranging' so the dummy strategy is the one used."""
    from fund.bot import regime
    monkeypatch.setattr(regime, "label", lambda df: pd.DataFrame(
        {"open_time": df["open_time"], "raw_label": "ranging", "confirmed_label": "ranging"}))


def test_fills_at_next_open_with_costs(cfg, patch_regime):
    closes = [100.0] * 10
    opens = [100.0] * 5 + [101.0] + [100.0] * 4
    df = bars(closes, opens)
    r = backtest.run({"AAA": df}, df, flat_strats(signal_at=[4], target_pct=0.5), cfg)
    t = r.trades.iloc[0]
    assert t.entry_time == df.open_time[5]                       # signal at close of bar 4 -> bar 5 open
    assert t.entry == pytest.approx(101.0 * (1 + cfg["slippage_per_side"]))


def test_stop_loss_costs_about_one_percent(cfg, patch_regime):
    df = bars([100.0] * 10)
    df.loc[6, "low"] = 96.0                                       # a wick through the 3% stop
    r = backtest.run({"AAA": df}, df, flat_strats(signal_at=[2]), cfg)
    t = r.trades.iloc[0]
    assert t.reason == "stop"
    assert -2.05 <= t.pnl <= -1.9                                 # ~1% of $200, fees included


def test_gap_through_stop_fills_at_open(cfg, patch_regime):
    closes = [100.0] * 5 + [80.0] * 3
    opens = [100.0] * 5 + [80.0] * 3
    df = bars(closes, opens)
    r = backtest.run({"AAA": df}, df, flat_strats(signal_at=[2]), cfg)
    t = r.trades.iloc[0]
    assert t.exit < 80.0 and t.r < -5                             # gap risk is real and reported


def test_time_stop(cfg, patch_regime):
    df = bars([100.0] * 40)
    r = backtest.run({"AAA": df}, df, flat_strats(signal_at=[1], target_pct=0.5), cfg)
    assert r.trades.iloc[0].reason == "time"
    assert r.trades.iloc[0].bars == cfg["max_hold_bars"]


def test_free_fall_blocks_entries(cfg, monkeypatch):
    from fund.bot import regime
    monkeypatch.setattr(regime, "label", lambda df: pd.DataFrame(
        {"open_time": df["open_time"], "raw_label": "free fall", "confirmed_label": "free fall"}))
    df = bars([100.0] * 20)
    r = backtest.run({"AAA": df}, df, flat_strats(signal_at=list(range(20))), cfg)
    assert r.trades.empty


def test_max_three_open_trades(cfg, patch_regime):
    dfs = {f"C{i}": bars([100.0] * 30) for i in range(5)}
    r = backtest.run(dfs, dfs["C0"], flat_strats(signal_at=[1], target_pct=0.5), cfg)
    assert len(r.trades) == 3


def test_no_look_ahead_future_bars_dont_change_past(cfg, patch_regime):
    rng = np.random.default_rng(0)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 400)))
    df = bars(c)
    sig = list(range(5, 400, 7))
    full = backtest.run({"AAA": df}, df, flat_strats(signal_at=sig, target_pct=0.04), cfg)
    part = backtest.run({"AAA": df.iloc[:250]}, df.iloc[:250], flat_strats(signal_at=sig, target_pct=0.04), cfg)
    done = part.trades[part.trades.reason != "end of test"]
    pd.testing.assert_frame_equal(full.trades.iloc[:len(done)].reset_index(drop=True),
                                  done.reset_index(drop=True))


def test_entry_sizing_cannot_see_this_bars_close(cfg, patch_regime):
    """SKEPTIC day-3 bug 1: sizing at bar t's open must not depend on bar t's close."""
    def run_with_close(px):
        a = bars([100.0] * 12)
        a.loc[6, ["close", "low"]] = [px, min(px, 99.9)]
        a.loc[6, "low"] = 99.9            # keep A's stop untouched; only the close moves
        b = bars([100.0] * 12)
        s = dummy(signal_at=[2], stop_pct=0.30, target_pct=0.5)
        sb = dummy(signal_at=[5], stop_pct=0.03, target_pct=0.5)
        strat = {"calm": s, "ranging": s, "nervous": s, "free fall": dummy(signal_at=[])}
        data = backtest.prepare({"A": a, "B": b}, a, strat)
        data["B"]["sig"] = backtest.prepare({"B": b}, a, {"ranging": sb})["B"]["sig"] | {}
        r = backtest.run({"A": a, "B": b}, a, strat, cfg, prepared=data)
        return r.trades.set_index("symbol").qty.get("B")
    assert run_with_close(100.0) == run_with_close(50.0)
