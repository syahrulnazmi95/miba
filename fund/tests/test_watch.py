"""Watch-only bot: signals logged, brake run, nothing sent to any broker."""
import types
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from fund.bot import report, watch
from fund.bot.config import load_config
from fund.bot.notify import Memory


def uptrend(n=1500, seed=0, end=pd.Timestamp("2026-12-14 04:00", tz="UTC")):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.002, 0.006, n)))
    w = np.abs(rng.normal(0, 0.003, n)) * c
    t = pd.date_range(end=end - pd.Timedelta(hours=4), periods=n, freq="4h", tz="UTC")
    return pd.DataFrame({"open_time": t, "open": np.r_[c[0], c[:-1]], "high": c + w, "low": c - w,
                         "close": c, "volume": 1.0, "quote_volume": 1e7, "trades": 1})


def fake_fetch(frames):
    return types.SimpleNamespace(klines=lambda sym, interval="4h", bars=1500, now=None: frames[sym].copy())


NOW = pd.Timestamp("2026-12-14 04:01:30", tz="UTC").to_pydatetime()


@pytest.fixture(autouse=True)
def failed_exam(tmp_path, monkeypatch):
    from fund.bot import gate
    f = tmp_path / "exam_status.json"
    f.write_text('{"passed": false, "verdict": "FAIL: test", "version": "v2"}')
    monkeypatch.setattr(gate, "EXAM_STATUS", f)


@pytest.fixture
def cfg():
    c = load_config()
    c["strategy_version"] = "v2"
    c["watch_only"] = True          # these tests cover watch-only mode
    return c


def test_signals_logged_with_brake_and_no_order(cfg, tmp_path):
    frames = {s: uptrend(seed=i) for i, s in enumerate(["BTCUSDT", "AAAUSDT", "BBBUSDT"])}
    m = Memory()
    out = watch.cycle(cfg, m, now=NOW, fetch=fake_fetch(frames), log_dir=tmp_path, state_dir=tmp_path,
                      symbols=["AAAUSDT", "BBBUSDT"])
    assert out["market"] != "free fall"
    assert out["signals"], "a steady uptrend should give v2 a buy signal"
    s = out["signals"][0]
    assert s["action"] == "WATCH ONLY: no order sent"
    assert s["exam"] == "NOT passed"                 # test exam file says FAIL
    assert float(s["stop"]) < float(s["would_buy_at"])
    assert (tmp_path / "signals.csv").exists() and "WOULD BUY" in m.messages[0]


def test_stale_data_gives_no_signals(cfg, tmp_path):
    old = uptrend(end=pd.Timestamp("2026-12-13 04:00", tz="UTC"))
    m = Memory()
    out = watch.cycle(cfg, m, now=NOW, fetch=fake_fetch({"BTCUSDT": old}), log_dir=tmp_path,
                      state_dir=tmp_path, symbols=[])
    assert out == {"stale": True} and "STALE" in m.messages[0]


def test_regime_change_is_announced(cfg, tmp_path):
    (tmp_path / "last_market_regime.txt").write_text("free fall")
    m = Memory()
    watch.cycle(cfg, m, now=NOW, fetch=fake_fetch({"BTCUSDT": uptrend()}), log_dir=tmp_path,
                state_dir=tmp_path, symbols=[])
    assert "REGIME CHANGE" in m.messages[0]


def test_next_cycle_time():
    t = pd.Timestamp("2026-12-14 05:17", tz="UTC").to_pydatetime()
    assert watch.next_cycle_time(t) == pd.Timestamp("2026-12-14 08:01:30", tz="UTC").to_pydatetime()


def test_reports_from_logs(cfg, tmp_path):
    frames = {s: uptrend(seed=i) for i, s in enumerate(["BTCUSDT", "AAAUSDT"])}
    f = fake_fetch(frames)
    watch.cycle(cfg, Memory(), now=NOW, fetch=f, log_dir=tmp_path, state_dir=tmp_path, symbols=["AAAUSDT"])
    daily = report.daily_report(cfg, log_dir=tmp_path, now=NOW + timedelta(hours=1))
    assert "WATCH-ONLY" in daily and "AAAUSDT" in daily and "NOT passed" in daily
    night = report.night_shift(cfg, log_dir=tmp_path, now=NOW + timedelta(hours=1), fetch=f)
    assert "AAAUSDT" in night and "since signal" in night


def test_refuses_live_mode(monkeypatch):
    """No live broker exists: watch_only off + mode live must refuse to start."""
    monkeypatch.setattr(watch, "load_config", lambda: {**load_config(), "watch_only": False, "mode": "live"})
    with pytest.raises(SystemExit):
        watch.main(["--once"])
