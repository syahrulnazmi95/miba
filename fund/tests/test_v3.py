"""v3 paper-momentum checks (QUANT doesn't grade itself; these only check the contract)."""
import numpy as np
import pandas as pd
import pytest

from fund.strategies import load_all
from fund.strategies.v3 import core

V3 = load_all("v3")


def walk(n=1500, seed=11):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, n)))
    return frame(c, rng)


def frame(c, rng=None):
    c = np.asarray(c, dtype=float)
    w = 0.005 * c
    return pd.DataFrame({"open_time": pd.date_range("2021-01-01", periods=len(c), freq="4h", tz="UTC"),
                         "open": np.r_[c[0], c[:-1]], "high": c + w, "low": c - w, "close": c,
                         "volume": 1.0, "quote_volume": 1e6})


def test_v3_load_all_regimes():
    assert set(V3) == {"calm", "ranging", "nervous", "free fall"}
    assert all(V3[k].NAME == k for k in V3)
    assert V3["nervous"].RISK_FRACTION == 0.5
    assert V3["calm"].RISK_FRACTION == 1.0 and V3["ranging"].RISK_FRACTION == 1.0
    assert V3["free fall"].RISK_FRACTION == 0.0


@pytest.mark.parametrize("mom", [90, 180, 360])
def test_v3_no_look_ahead(mom):
    old = core.MOMENTUM_BARS
    try:
        core.MOMENTUM_BARS = mom
        df = walk(1500)
        full = core.indicators(df)
        t = 1100
        altered = df.copy()
        rng = np.random.default_rng(99)
        k = len(df) - t - 1
        for col in ("open", "high", "low", "close"):
            altered.loc[t + 1:, col] = altered.loc[t + 1:, col].to_numpy() * np.exp(rng.normal(0, 0.2, k))
        alt = core.indicators(altered)
        pd.testing.assert_series_equal(full["score"].iloc[:t + 1], alt["score"].iloc[:t + 1],
                                       check_exact=False, rtol=1e-9)
        pd.testing.assert_series_equal(full["signal"].iloc[:t + 1], alt["signal"].iloc[:t + 1])
        assert full["signal"].iloc[:t + 1].sum() > 0
    finally:
        core.MOMENTUM_BARS = old


def test_v3_skip_is_live_and_excludes_recent_spike():
    old = core.MOMENTUM_BARS
    try:
        core.MOMENTUM_BARS = 180
        skip = core.skip_bars()
        assert skip == 15 and core.SKIP_BARS == 15
        n = 600
        c = 100 * np.exp(np.linspace(0, -0.3, n))      # steady decline
        c[-skip:] = c[-skip - 1] * 2.0                  # spike only in the last SKIP bars
        ind = core.indicators(frame(c))
        last = ind.iloc[-1]
        assert c[-1] / c[-1 - 180] - 1 > 0              # un-skipped momentum would be positive
        assert last["momentum"] < 0
        assert not bool(last["signal"])
        core.MOMENTUM_BARS = 360
        assert core.SKIP_BARS == 30
    finally:
        core.MOMENTUM_BARS = old


def test_v3_flat_series_gives_no_score_no_signal():
    ind = core.indicators(frame(np.full(800, 100.0)))
    assert ind["score"].isna().all()
    assert not ind["signal"].any()
    assert not V3["calm"].entry(V3["calm"].indicators(frame(np.full(800, 100.0)))).any()


def test_v3_max_hold_follows_tuning():
    old = core.MAX_HOLD_BARS
    try:
        core.MAX_HOLD_BARS = 77
        assert all(getattr(V3[n], "MAX_HOLD_BARS") == 77 for n in ("calm", "ranging", "nervous"))
    finally:
        core.MAX_HOLD_BARS = old
