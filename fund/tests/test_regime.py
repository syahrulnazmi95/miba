"""Regime detector tests: no look-ahead, 3-bar confirmation, sensible labels."""
import numpy as np
import pandas as pd
import pytest

from fund.bot import regime
from fund.bot.data import DATA_DIR


def make_bars(closes, noise=0.004, seed=0):
    rng = np.random.default_rng(seed)
    c = np.asarray(closes, dtype=float)
    wiggle = np.abs(rng.normal(0, noise, len(c))) * c
    return pd.DataFrame({
        "open_time": pd.date_range("2020-01-01", periods=len(c), freq="4h", tz="UTC"),
        "open": np.r_[c[0], c[:-1]], "high": c + wiggle, "low": c - wiggle, "close": c,
    })


def random_walk(n, drift=0.0, vol=0.01, seed=1):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(drift, vol, n)))


def test_no_look_ahead_when_future_is_deleted():
    df = make_bars(random_walk(3000, seed=7))
    full = regime.label(df)
    for cut in (1500, 2200, 2999):
        part = regime.label(df.iloc[:cut].reset_index(drop=True))
        pd.testing.assert_frame_equal(full.iloc[:cut].reset_index(drop=True), part)


def test_label_ignores_the_bar_itself():
    df = make_bars(random_walk(2500, seed=3))
    before = regime.label(df).iloc[-1]
    df.loc[df.index[-1], ["close", "low"]] = df["close"].iloc[-1] * 0.5  # crash on the last bar
    after = regime.label(df).iloc[-1]
    assert before.equals(after)


def test_confirmation_needs_three_bars():
    raw = pd.Series(["calm"] * 3 + ["ranging"] * 2 + ["calm"] + ["ranging"] * 3)
    conf = regime.confirm(raw).tolist()
    assert conf[:8] == ["calm"] * 8          # 2-bar blip ignored, then streak restarts
    assert conf[8] == "ranging"               # third ranging bar in a row confirms


def test_unknown_until_enough_history():
    df = make_bars(random_walk(1200))
    lab = regime.label(df)
    assert (lab.confirmed_label.iloc[:200] == "unknown").all()


def test_steady_uptrend_is_calm():
    up = random_walk(2000, vol=0.01, seed=2)
    up = np.r_[up, up[-1] * np.exp(np.cumsum(np.full(400, 0.004)))]
    assert regime.label(make_bars(up)).confirmed_label.iloc[-1] == "calm"


def test_crash_is_free_fall():
    base = random_walk(2000, vol=0.01, seed=4)
    crash = base[-1] * np.exp(np.cumsum(np.full(40, -0.008)))
    assert regime.label(make_bars(np.r_[base, crash])).confirmed_label.iloc[-1] == "free fall"


def test_effective_picks_more_cautious():
    t = pd.date_range("2024-01-01", periods=3, freq="4h", tz="UTC")
    coin = pd.DataFrame({"open_time": t, "confirmed_label": ["calm", "free fall", "ranging"]})
    mkt = pd.DataFrame({"open_time": t, "confirmed_label": ["nervous", "calm", "ranging"]})
    assert regime.effective(coin, mkt).tolist() == ["nervous", "free fall", "ranging"]


@pytest.mark.skipif(not (DATA_DIR / "4h" / "BTCUSDT.csv.gz").exists(), reason="run the data download first")
@pytest.mark.xfail(strict=True, reason="FIX 1 pending owner: v1 rules label 60% of the 2022 crash 'ranging'")
def test_real_btc_2022_bear_market_is_flagged():
    from fund.bot.data import load
    lab = regime.label(load("BTCUSDT")).set_index("open_time").confirmed_label
    crash = lab.loc["2022-05-05":"2022-06-30"]       # LUNA collapse + June capitulation
    assert crash.isin(["free fall", "nervous"]).mean() > 0.5
    bull = lab.loc["2020-10-15":"2021-01-10"]         # the late-2020 run-up
    assert (bull == "calm").mean() > 0.4
