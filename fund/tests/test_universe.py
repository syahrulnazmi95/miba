import numpy as np
import pandas as pd

from fund.bot import universe
from fund.bot.config import load_config


def test_exclusions():
    bases = {"BTC", "ETH", "JUP", "ADA", "USDC"}
    assert universe.is_excluded("USDCUSDT", bases)
    assert universe.is_excluded("BTCUPUSDT", bases)
    assert universe.is_excluded("ETHBEARUSDT", bases)
    assert universe.is_excluded("WBTCUSDT", bases)
    assert not universe.is_excluded("JUPUSDT", bases)      # ends in UP but is a real coin
    assert not universe.is_excluded("BTCUSDT", bases)
    assert universe.is_excluded("NVDABUSDT", bases)        # tokenized stock


def test_no_hindsight_and_listing_age():
    days = pd.date_range("2022-01-01", periods=200, freq="D", tz="UTC")
    vol = pd.DataFrame({"AAAUSDT": 1e7, "BBBUSDT": np.nan}, index=days)
    vol.loc[days[150]:, "BBBUSDT"] = 1e9                    # new listing with huge volume
    u = universe.build(vol, load_config())
    assert "AAAUSDT" in u[days[120].date()]
    assert "BBBUSDT" not in u[days[200 - 1].date()]        # only 49 days old: too new
    assert "AAAUSDT" not in u[days[50].date()]             # its first 90 days don't count


def test_volume_today_does_not_count_today():
    days = pd.date_range("2022-01-01", periods=130, freq="D", tz="UTC")
    vol = pd.DataFrame({"AAAUSDT": 1e6}, index=days)        # below $5M...
    vol.iloc[-1] = 1e12                                     # ...except a spike on the last day
    u = universe.build(vol, load_config())
    assert "AAAUSDT" not in u[days[-1].date()]


def test_ticker_reuse_splice_is_cut():
    from fund.bot.data import drop_splices
    t = pd.date_range("2022-05-01", periods=6, freq="4h", tz="UTC")
    df = pd.DataFrame({"open_time": t, "open": [1, 1, 0.00005, 8.6, 8.7, 8.8],
                       "close": [1, 0.00005, 0.00005, 8.6, 8.7, 8.8]})
    out = drop_splices(df)
    assert out["open"].iloc[0] == 8.6 and len(out) == 3


def test_price_pegged_coin_is_excluded_without_a_name():
    days = pd.date_range("2026-01-01", periods=150, freq="D", tz="UTC")
    vol = pd.DataFrame({"UUSDT": 4e7, "AAAUSDT": 1e7}, index=days)
    rng = np.random.default_rng(0)
    closes = pd.DataFrame({"UUSDT": 1 + rng.normal(0, 0.0005, 150),               # stuck at $1
                           "AAAUSDT": np.exp(np.cumsum(rng.normal(0, 0.03, 150)))}, index=days)
    u = universe.build(vol, load_config(), top_n=20, closes=closes)
    last = u[days[-1].date()]
    assert "AAAUSDT" in last and "UUSDT" not in last


def test_real_u_coin_is_excluded_today():
    from fund.bot.data import DATA_DIR
    import pytest
    if not (DATA_DIR / "1d" / "UUSDT.csv.gz").exists():
        pytest.skip("daily data not downloaded")
    u = universe.build(universe.daily_volumes(), load_config(), top_n=20, closes=universe.daily_closes())
    assert all("UUSDT" not in v for d, v in u.items() if d.year == 2026)
