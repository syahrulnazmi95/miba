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
