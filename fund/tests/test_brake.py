"""Every brake rule must have a test proving it blocks."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from fund.bot import brake, gate
from fund.bot.brake import Account, Order
from fund.bot.config import load_config

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture
def halt_file(tmp_path):
    return tmp_path / "HALTED"


@pytest.fixture
def exam_ok(tmp_path, cfg):
    f = tmp_path / "exam_status.json"
    f.write_text('{"passed": true, "verdict": "PASS", "version": "%s"}' % cfg["strategy_version"])
    return f


@pytest.fixture
def account():
    return Account(equity=200.0, peak_equity=200.0, day_start_equity=200.0, open_symbols=())


@pytest.fixture
def order():
    # entry 100, stop 97: $3/unit + costs ~ $0.30/unit -> 0.6 units risks ~ $1.98
    return Order(symbol="SOLUSDT", side="BUY", qty=0.6, entry_price=100.0, stop_price=97.0,
                 data_time=NOW - timedelta(minutes=2))


def run(order, account, cfg, halt_file):
    return brake.check(order, account, cfg, now=NOW, halt_file=halt_file)


def test_config_is_paper_by_default(cfg):
    assert cfg["mode"] == "paper"


def test_good_order_passes(order, account, cfg, halt_file):
    r = run(order, account, cfg, halt_file)
    assert r.ok, r.reasons


def test_halt_latch_blocks(order, account, cfg, halt_file):
    brake.set_halt("test", halt_file)
    assert not run(order, account, cfg, halt_file).ok


def test_drawdown_limit_blocks_and_halts(order, account, cfg, halt_file):
    r = run(order, replace(account, equity=170.0, day_start_equity=170.0), cfg, halt_file)
    assert not r.ok and r.halt


def test_drawdown_just_under_limit_passes(order, account, cfg, halt_file):
    # allowed risk shrinks with equity: 1% of $170.20 = $1.70, so trade 0.5 units
    r = run(replace(order, qty=0.5), replace(account, equity=170.2, day_start_equity=170.2), cfg, halt_file)
    assert r.ok, r.reasons


def test_daily_loss_blocks(order, account, cfg, halt_file):
    r = run(order, replace(account, equity=194.0), cfg, halt_file)
    assert not r.ok and not r.halt


def test_short_selling_blocked(order, account, cfg, halt_file):
    assert not run(replace(order, side="SELL"), account, cfg, halt_file).ok


def test_missing_stop_blocks(order, account, cfg, halt_file):
    assert not run(replace(order, stop_price=None), account, cfg, halt_file).ok


def test_stop_above_entry_blocks(order, account, cfg, halt_file):
    assert not run(replace(order, stop_price=101.0), account, cfg, halt_file).ok


def test_too_much_risk_blocks(order, account, cfg, halt_file):
    assert not run(replace(order, qty=0.7), account, cfg, halt_file).ok


def test_fees_count_toward_risk(order, account, cfg, halt_file):
    # 0.66 units: $1.98 at stop without costs (would pass) but ~$2.18 with costs
    assert not run(replace(order, qty=0.66), account, cfg, halt_file).ok


def test_stale_data_blocks(order, account, cfg, halt_file):
    assert not run(replace(order, data_time=NOW - timedelta(minutes=11)), account, cfg, halt_file).ok


def test_future_data_blocks(order, account, cfg, halt_file):
    assert not run(replace(order, data_time=NOW + timedelta(minutes=5)), account, cfg, halt_file).ok


def test_naive_time_blocks(order, account, cfg, halt_file):
    assert not run(replace(order, data_time=NOW.replace(tzinfo=None)), account, cfg, halt_file).ok


def test_max_open_trades_blocks(order, account, cfg, halt_file):
    acc = replace(account, open_symbols=("BTCUSDT", "ETHUSDT", "BNBUSDT"))
    assert not run(order, acc, cfg, halt_file).ok


def test_one_trade_per_coin(order, account, cfg, halt_file):
    assert not run(order, replace(account, open_symbols=("SOLUSDT",)), cfg, halt_file).ok


def test_min_order_blocks(order, account, cfg, halt_file):
    tiny = replace(order, qty=0.05)  # $5 order
    assert not run(tiny, account, cfg, halt_file).ok


def test_exit_allowed_even_when_halted(order, account, cfg, halt_file):
    brake.set_halt("test", halt_file)
    exit_order = replace(order, side="SELL", closes_position=True, stop_price=None)
    acc = replace(account, equity=160.0, open_symbols=("SOLUSDT",))
    assert run(exit_order, acc, cfg, halt_file).ok


def test_exit_of_coin_not_held_blocks(order, account, cfg, halt_file):
    exit_order = replace(order, side="SELL", closes_position=True)
    assert not run(exit_order, account, cfg, halt_file).ok


# ---------- the gate ----------

class FakeBroker:
    def __init__(self):
        self.placed, self.cancelled, self.paused = [], False, False

    def place(self, approval):
        self.placed.append(gate.require_approval(approval))

    def cancel_open_entry_orders(self):
        self.cancelled = True

    def pause(self):
        self.paused = True


class FakeNotifier:
    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(text)


def test_gate_places_good_order(order, account, cfg, halt_file, exam_ok):
    b, n = FakeBroker(), FakeNotifier()
    gate.submit(order, account, cfg, b, n, halt_file=halt_file, now=NOW, exam_file=exam_ok)
    assert b.placed == [order] and not b.paused and not n.messages


def test_gate_failure_cancels_pauses_alerts(order, account, cfg, halt_file, exam_ok):
    b, n = FakeBroker(), FakeNotifier()
    gate.submit(replace(order, stop_price=None), account, cfg, b, n, halt_file=halt_file, now=NOW, exam_file=exam_ok)
    assert b.placed == [] and b.cancelled and b.paused and n.messages
    assert not halt_file.exists()


def test_gate_drawdown_sets_latch(order, account, cfg, halt_file, exam_ok):
    b, n = FakeBroker(), FakeNotifier()
    acc = replace(account, equity=165.0, day_start_equity=165.0)
    gate.submit(order, acc, cfg, b, n, halt_file=halt_file, now=NOW, exam_file=exam_ok)
    assert halt_file.exists() and "HALTED" in n.messages[0]


def test_broker_refuses_unapproved(order, account, cfg, halt_file):
    bad = brake.check(replace(order, stop_price=None), account, cfg, now=NOW, halt_file=halt_file)
    with pytest.raises(PermissionError):
        gate.require_approval(bad)
    with pytest.raises(PermissionError):
        gate.require_approval(order)  # a raw order is not an approval


def test_gate_refuses_when_exam_failed(order, account, cfg, halt_file, tmp_path):
    f = tmp_path / "exam_status.json"
    f.write_text('{"passed": false, "verdict": "FAIL: return/risk"}')
    b, n = FakeBroker(), FakeNotifier()
    r = gate.submit(order, account, cfg, b, n, halt_file=halt_file, now=NOW, exam_file=f)
    assert not r.ok and b.placed == [] and "REFUSED" in n.messages[0]


def test_gate_refuses_when_no_exam(order, account, cfg, halt_file, tmp_path):
    b, n = FakeBroker(), FakeNotifier()
    r = gate.submit(order, account, cfg, b, n, halt_file=halt_file, now=NOW, exam_file=tmp_path / "none.json")
    assert not r.ok and b.placed == []


def test_real_config_runs_a_passed_version(cfg):
    """The config must name the strategy version whose exam passed (v2 since 2026-12-14)."""
    assert cfg["strategy_version"] == "v2"
    assert gate.exam_passed(version=cfg["strategy_version"])[0] is True
    assert gate.exam_passed(version="v1")[0] is False


def test_gate_refuses_exam_of_other_version(order, account, cfg, halt_file, tmp_path):
    f = tmp_path / "exam_status.json"
    f.write_text('{"passed": true, "verdict": "PASS", "version": "v2"}')
    b, n = FakeBroker(), FakeNotifier()
    r = gate.submit(order, account, {**cfg, "strategy_version": "v1"}, b, n, halt_file=halt_file, now=NOW, exam_file=f)
    assert not r.ok and b.placed == []
