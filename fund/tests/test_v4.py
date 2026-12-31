"""Tests for fund/strategies/v4 (residual momentum). Run: cd /home/user/miba && python -m pytest <this file>"""
import sys

sys.path.insert(0, "/home/user/miba")

import numpy as np
import pandas as pd
import pytest

from fund.strategies import load_all
from fund.strategies.v4 import core

N_BARS = 1500


def _frame(close: np.ndarray, start="2020-01-01") -> pd.DataFrame:
    close = np.asarray(close, float)
    t = pd.date_range(start, periods=len(close), freq="4h", tz="UTC")
    open_ = np.concatenate([[close[0]], close[:-1]])
    return pd.DataFrame({
        "open_time": t, "open": open_,
        "high": np.maximum(open_, close) * 1.005, "low": np.minimum(open_, close) * 0.995,
        "close": close, "quote_volume": np.full(len(close), 1e6),
    })


def _walk(rng, n, drift=0.002, vol=0.01, start=100.0):
    return start * np.cumprod(1 + rng.normal(drift, vol, n))


@pytest.fixture(autouse=True)
def _reset_market():
    yield
    core.set_market(None)


def teardown_function(_fn):
    core.set_market(None)


def test_no_lookahead():
    rng = np.random.default_rng(1)
    btc = _frame(_walk(rng, N_BARS, 0.001, 0.01))
    coin = _frame(_walk(rng, N_BARS, 0.0015, 0.02, 5.0))
    core.set_market(btc)
    base = core.indicators(coin)
    assert base["score"].notna().any() and base["signal"].any()

    for t in (700, 1000, 1300):
        c2, b2 = coin.copy(), btc.copy()
        for f in (c2, b2):
            k = rng.uniform(0.5, 2.0, N_BARS - t - 1)
            for col in ("open", "high", "low", "close"):
                f.loc[t + 1:, col] = f.loc[t + 1:, col].to_numpy() * k
        core.set_market(b2)
        alt = core.indicators(c2)
        for col in ("score", "momentum", "atr", "sma"):
            np.testing.assert_allclose(alt[col].iloc[:t + 1].to_numpy(),
                                       base[col].iloc[:t + 1].to_numpy(), equal_nan=True, rtol=1e-12)
        assert (alt["signal"].iloc[:t + 1] == base["signal"].iloc[:t + 1]).all()
        # and something after t did change, so the test is not vacuous
        assert not np.allclose(alt["close"].iloc[t + 1:], base["close"].iloc[t + 1:])


def test_twice_btc_has_zero_residual_but_positive_momentum():
    rng = np.random.default_rng(2)
    b = rng.normal(0.002, 0.01, N_BARS)
    b[0] = 0.0
    btc_close = 100 * np.cumprod(1 + b)
    coin_close = 10 * np.cumprod(1 + 2 * b)          # r = 2 * b exactly
    core.set_market(_frame(btc_close))
    ind = core.indicators(_frame(coin_close))
    last = ind.iloc[-1]
    assert last["momentum"] > 0
    scored = ind["score"].dropna()
    assert len(scored) > 0
    assert np.abs(scored.to_numpy()).max() < 1e-9

    # BTC against itself also scores 0
    btc_ind = core.indicators(_frame(btc_close))
    assert np.abs(btc_ind["score"].dropna().to_numpy()).max() < 1e-9


def test_no_market_no_signals():
    rng = np.random.default_rng(3)
    coin = _frame(_walk(rng, N_BARS, 0.003, 0.01))
    core.set_market(_frame(_walk(rng, N_BARS)))
    assert core.indicators(coin)["signal"].any()     # sanity: an uptrend does signal with BTC
    core.set_market(None)
    ind = core.indicators(coin)
    assert ind["score"].isna().all()
    assert not ind["signal"].any()
    assert not core.entry(ind).any()


def test_load_all_v4():
    mods = load_all("v4")
    assert set(mods) == {"calm", "ranging", "nervous", "free fall"}
    assert mods["nervous"].RISK_FRACTION == 0.5
    assert mods["calm"].RISK_FRACTION == 1.0 and mods["ranging"].RISK_FRACTION == 1.0
    assert mods["free fall"].RISK_FRACTION == 0.0
    assert mods["calm"].MAX_HOLD_BARS == core.MAX_HOLD_BARS
    for m in mods.values():
        assert callable(m.set_market)
    rng = np.random.default_rng(4)
    btc = _frame(_walk(rng, N_BARS))
    mods["free fall"].set_market(btc)                  # passthrough reaches core
    assert core._MARKET is not None
