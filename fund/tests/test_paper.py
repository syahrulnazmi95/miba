"""Paper mode: real-style fills on fake prices, ledger, stops, time exits, brake, exam refusal."""
import json
import types

import pandas as pd
import pytest

from fund.bot import gate, paper
from fund.bot.brake import BrakeResult
from fund.bot.config import load_config
from fund.bot.notify import Memory
from fund.tests.test_watch import uptrend

END = pd.Timestamp("2026-12-14 04:00", tz="UTC")


def fetch_for(frames):
    return types.SimpleNamespace(klines=lambda sym, interval="4h", bars=1500, now=None: frames[sym].copy(),
                                 price=lambda sym: float(frames[sym].close.iloc[-1]))


def add_bar(df, o=None, h=None, l=None, c=None):
    last = df.iloc[-1]
    o = last.close if o is None else o
    c = o if c is None else c
    row = {"open_time": last.open_time + pd.Timedelta(hours=4), "open": o, "high": h if h is not None else max(o, c),
           "low": l if l is not None else min(o, c), "close": c, "volume": 1.0, "quote_volume": 1e7, "trades": 1}
    return pd.concat([df, pd.DataFrame([row])], ignore_index=True)


@pytest.fixture
def env(tmp_path):
    cfg = load_config()
    assert cfg["strategy_version"] == "v2"
    exam = tmp_path / "exam.json"
    exam.write_text('{"passed": true, "verdict": "PASS", "version": "v2"}')
    frames = {s: uptrend(seed=i, end=END) for i, s in enumerate(["BTCUSDT", "AAAUSDT", "BBBUSDT"])}
    return types.SimpleNamespace(cfg=cfg, exam=exam, frames=frames, dir=tmp_path, halt=tmp_path / "HALTED",
                                 now=(END + pd.Timedelta(seconds=90)).to_pydatetime())


def run(env, m, now=None):
    return paper.cycle(env.cfg, m, now=now or env.now, fetch=fetch_for(env.frames), log_dir=env.dir,
                       state_dir=env.dir, symbols=["AAAUSDT", "BBBUSDT"], halt_file=env.halt, exam_file=env.exam)


def test_buys_with_passed_exam_and_starts_clock(env):
    m = Memory()
    out = run(env, m)
    assert out["positions"], "uptrend + passed exam should open paper positions"
    led = json.loads((env.dir / "paper_ledger.json").read_text())
    spent = sum(p["qty"] * p["entry"] for p in led["positions"].values())
    assert led["cash"] < 200 and abs(led["cash"] + spent * 1.001 - 200) < 0.01
    assert all(p["risk_usdt"] <= 2.0 + 1e-6 for p in led["positions"].values())
    assert (env.dir / "paper_started.txt").exists()
    assert any("PAPER BUY" in x for x in m.messages)
    assert (env.dir / "trades.csv").read_text().count("BUY") == len(out["positions"])


def test_stop_out_costs_about_1R(env):
    run(env, Memory())
    led = json.loads((env.dir / "paper_ledger.json").read_text())
    sym = next(iter(led["positions"]))
    o = env.frames[sym].close.iloc[-1]
    for s in env.frames:
        env.frames[s] = add_bar(env.frames[s], l=o * 0.5, c=o * 0.6) if s == sym else add_bar(env.frames[s])
    m = Memory()
    out = run(env, m, now=env.now + pd.Timedelta(hours=4))
    assert sym not in out["positions"]
    trades = pd.read_csv(env.dir / "trades.csv")
    sell = trades[(trades.side == "SELL") & (trades.symbol == sym)].iloc[0]
    risk = led["positions"][sym]["risk_usdt"]
    assert sell.reason.startswith("stop") and -1.05 * risk <= sell.pnl <= -0.9 * risk


def test_time_exit(env, monkeypatch):
    from fund.strategies.v2 import core
    monkeypatch.setattr(core, "MAX_HOLD_BARS", 2)
    run(env, Memory())
    held = set(json.loads((env.dir / "paper_ledger.json").read_text())["positions"])
    assert held, "need open positions to test the time exit"
    now = env.now
    for _ in range(3):
        for s in env.frames:
            env.frames[s] = add_bar(env.frames[s])
        now = now + pd.Timedelta(hours=4)
        run(env, Memory(), now=now)
    trades = pd.read_csv(env.dir / "trades.csv")
    assert set(trades[(trades.side == "SELL") & (trades.reason == "time")].symbol) >= held


def test_refuses_without_passed_exam(env):
    env.exam.write_text('{"passed": false, "verdict": "FAIL: x", "version": "v2"}')
    m = Memory()
    out = run(env, m)
    assert out["positions"] == {} and any("REFUSED" in x for x in m.messages)


def test_drawdown_sets_halt_and_blocks(env):
    led = paper.load_ledger(env.cfg)
    led["peak_equity"] = 300.0                       # we are 33% below the peak
    paper.save_ledger(led, env.dir / "paper_ledger.json")
    m = Memory()
    out = run(env, m)
    assert env.halt.exists() and out["positions"] == {} and any("HALTED" in x for x in m.messages)


def test_paper_broker_refuses_unapproved(env):
    b = paper.PaperBroker(paper.load_ledger(env.cfg), env.cfg, Memory(), env.dir, env.now, {}, END)
    with pytest.raises(PermissionError):
        b.place(BrakeResult(ok=False, order=None, reasons=("x",)))
