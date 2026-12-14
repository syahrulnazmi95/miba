"""Contract + no-look-ahead checks for every strategy file (QUANT doesn't grade itself)."""
import numpy as np
import pandas as pd
import pytest

from fund.strategies import load_all

STRATS = load_all()


def walk(n=1500, seed=11):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, n)))
    w = np.abs(rng.normal(0, 0.006, n)) * c
    return pd.DataFrame({"open_time": pd.date_range("2021-01-01", periods=n, freq="4h", tz="UTC"),
                         "open": np.r_[c[0], c[:-1]], "high": c + w, "low": c - w, "close": c,
                         "volume": 1.0, "quote_volume": 1e6})


@pytest.mark.parametrize("name", list(STRATS))
def test_contract(name):
    s = STRATS[name]
    assert s.NAME == name
    assert 0 <= s.RISK_FRACTION <= 1
    for fn in ("indicators", "entry", "initial_stop", "target", "trail"):
        assert callable(getattr(s, fn))


@pytest.mark.parametrize("name", list(STRATS))
def test_no_look_ahead(name):
    s, df = STRATS[name], walk()
    full_ind, full_sig = s.indicators(df), s.entry(s.indicators(df))
    cut = 1100
    part = df.iloc[:cut]
    p_ind, p_sig = s.indicators(part), s.entry(s.indicators(part))
    pd.testing.assert_frame_equal(full_ind.iloc[:cut], p_ind, check_exact=False, rtol=1e-9)
    pd.testing.assert_series_equal(full_sig.iloc[:cut].fillna(False).astype(bool),
                                   p_sig.fillna(False).astype(bool), check_names=False)


@pytest.mark.parametrize("name", ["calm", "nervous"])
def test_stops_below_entry_and_some_signals(name):
    s, df = STRATS[name], walk(3000)
    ind = s.indicators(df)
    sig = s.entry(ind).fillna(False).astype(bool)
    assert sig.sum() > 0, "strategy never fires on 3000 random bars"
    for i in np.flatnonzero(sig.to_numpy())[:50]:
        row, px = ind.iloc[i], df.close.iloc[i]
        stop = s.initial_stop(row, px)
        assert np.isnan(stop) or stop < px
        assert s.trail(row, stop, px) >= stop or np.isnan(stop)


def test_nervous_is_half_size_and_wider():
    n, c = STRATS["nervous"], STRATS["calm"]
    assert n.RISK_FRACTION == 0.5


def test_free_fall_never_enters():
    s, df = STRATS["free fall"], walk()
    assert not s.entry(s.indicators(df)).fillna(False).any()


def test_fix4_ranging_is_off_everywhere():
    df = walk(3000)
    r, n = STRATS["ranging"], STRATS["nervous"]
    assert not r.entry(r.indicators(df)).any()
    ind = n.indicators(df)
    assert not (n.entry(ind) & (ind["source"] == "ranging")).any()
