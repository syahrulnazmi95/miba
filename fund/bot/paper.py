"""PAPER mode: real prices, pretend money. Built by ENGINEER.

The paper broker fills buys at the live price plus slippage and fees, and keeps a
ledger (fund/state/paper_ledger.json). Every 4 hours, for each open position and each
newly closed 4h bar, it does exactly what the exam engine does:
  1. time stop: past the strategy's MAX_HOLD_BARS -> sell at that bar's open
  2. stop: the bar's low touched the stop -> sell at the stop (or the open, if it gapped below)
  3. otherwise: count the bar, trail the stop at the close (free fall tightens it), never lower it
Then it marks equity, sets the HALTED latch at a 15% drawdown, and tries new entries
through gate.submit (exam check + brake). Every buy, sell and brake event goes to
Telegram and to fund/logs/trades.csv (append only).

Pause rule: a brake failure stops new entries for the rest of this cycle (open positions
and stops are still managed). Daily-loss and drawdown limits keep blocking until they clear.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import brake, feed, gate, regime
from .brake import Account, BrakeResult, Order
from .config import STATE_DIR
from .watch import LOG_DIR, append_csv, regime_line, scan, size

LEDGER = STATE_DIR / "paper_ledger.json"
PAPER_START = STATE_DIR / "paper_started.txt"
BINANCE_MIN_ORDER_USDT = 5.0


def load_ledger(cfg: dict, path: Path = LEDGER) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    cap = float(cfg["starting_capital_usdt"])
    return {"cash": cap, "peak_equity": cap, "day": None, "day_start_equity": cap, "positions": {}}


def save_ledger(ledger: dict, path: Path = LEDGER) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, indent=2, default=str))
    tmp.replace(path)                                 # never leave a half-written ledger


class PaperBroker:
    def __init__(self, ledger: dict, cfg: dict, notifier, log_dir: Path, now: datetime, strategy_of: dict,
                 bar_time: pd.Timestamp):
        self.ledger, self.cfg, self.notifier, self.log_dir, self.now = ledger, cfg, notifier, log_dir, now
        self.strategy_of, self.bar_time, self.paused = strategy_of, bar_time, False

    def place(self, approval: BrakeResult) -> dict:
        order = gate.require_approval(approval)       # refuses anything the brake didn't pass
        fee, slip = self.cfg["fee_rate_per_side"], self.cfg["slippage_per_side"]
        fill = order.entry_price * (1 + slip)
        cost = order.qty * fill * (1 + fee)
        self.ledger["cash"] -= cost
        per_unit = (fill - order.stop_price) + (fill + order.stop_price) * (fee + slip)
        self.ledger["positions"][order.symbol] = {
            "strategy": self.strategy_of[order.symbol], "entry_time": self.now.isoformat(), "entry": fill,
            "qty": order.qty, "stop": order.stop_price, "risk_usdt": order.qty * per_unit, "bars_held": 0,
            "last_bar": self.bar_time.isoformat(), "last_px": fill}
        row = {"time": self.now.isoformat(), "symbol": order.symbol, "side": "BUY", "price": fill,
               "qty": order.qty, "usdt": round(cost, 4), "pnl": "", "reason": self.strategy_of[order.symbol],
               "stop": order.stop_price, "mode": "paper"}
        append_csv(self.log_dir / "trades.csv", row)
        self.notifier.send(f"PAPER BUY {order.symbol} {order.qty:.6g} @ {fill:.6g} (${cost:.2f}), "
                           f"stop {order.stop_price:.6g} [{row['reason']}]. Pretend money.")
        return row

    def cancel_open_entry_orders(self) -> None:
        pass                                          # paper fills at once: no resting entry orders

    def pause(self) -> None:
        self.paused = True


def close_position(ledger, cfg, sym, raw_px, reason, when, log_dir, notifier) -> float:
    p = ledger["positions"].pop(sym)
    fee, slip = cfg["fee_rate_per_side"], cfg["slippage_per_side"]
    px = raw_px * (1 - slip)
    proceeds = p["qty"] * px * (1 - fee)
    ledger["cash"] += proceeds
    pnl = proceeds - p["qty"] * p["entry"] * (1 + fee)
    dust = " (BELOW Binance $5 minimum: a real sell would be refused)" if p["qty"] * px < BINANCE_MIN_ORDER_USDT else ""
    append_csv(log_dir / "trades.csv", {"time": str(when), "symbol": sym, "side": "SELL", "price": px,
                                         "qty": p["qty"], "usdt": round(proceeds, 4), "pnl": round(pnl, 4),
                                         "reason": reason + dust, "stop": p["stop"], "mode": "paper"})
    notifier.send(f"PAPER SELL {sym} @ {px:.6g} ({reason}) P&L ${pnl:+.2f} ({pnl / p['risk_usdt']:+.1f}R){dust}")
    return pnl


def manage_positions(ledger, cfg, s, strats, log_dir, notifier) -> None:
    """Walk every newly closed bar for each open position, like the exam engine."""
    mkt_conf = regime.confirm(regime.raw_labels(regime.features(s["btc"])))
    mkt_conf.index = s["btc"].open_time
    for sym in list(ledger["positions"]):
        p = ledger["positions"][sym]
        df = s["frames"].get(sym)
        if df is None or df.empty:
            continue
        strat = strats[p["strategy"]]
        conf = regime.confirm(regime.raw_labels(regime.features(df)))
        inds = {p["strategy"]: strat.indicators(df), "free fall": strats["free fall"].indicators(df)}
        max_hold = getattr(strat, "MAX_HOLD_BARS", cfg["max_hold_bars"])
        new = df.index[df.open_time > pd.Timestamp(p["last_bar"])]
        for j in new:
            bar = df.loc[j]
            if p["bars_held"] >= max_hold:
                close_position(ledger, cfg, sym, bar.open, "time", bar.open_time, log_dir, notifier)
                break
            if bar.low <= p["stop"]:
                close_position(ledger, cfg, sym, min(bar.open, p["stop"]), "stop", bar.open_time, log_dir, notifier)
                break
            p["bars_held"] += 1
            nxt = regime.more_cautious(conf.iloc[j], mkt_conf.get(bar.open_time, "unknown"))
            who = "free fall" if nxt == "free fall" else p["strategy"]
            new_stop = strats[who].trail(inds[who].iloc[j], p["stop"], p["entry"])
            if new_stop == new_stop and new_stop > p["stop"]:
                p["stop"] = float(new_stop)
            p["last_bar"], p["last_px"] = bar.open_time.isoformat(), float(bar.close)


def equity_of(ledger: dict) -> float:
    return ledger["cash"] + sum(p["qty"] * p["last_px"] for p in ledger["positions"].values())


def cycle(cfg: dict, notifier, now: datetime | None = None, fetch=feed, log_dir: Path = LOG_DIR,
          state_dir: Path = STATE_DIR, symbols: list[str] | None = None, halt_file: Path = brake.HALT_FILE,
          exam_file: Path | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    ledger_path, start_path = state_dir / LEDGER.name, state_dir / PAPER_START.name
    if not start_path.exists():
        state_dir.mkdir(parents=True, exist_ok=True)
        start_path.write_text(now.isoformat(timespec="seconds"))   # the 30-day paper clock starts
    ledger = load_ledger(cfg, ledger_path)
    s = scan(cfg, notifier, now, fetch, log_dir, state_dir, symbols, extra=list(ledger["positions"]))
    if s.get("stale"):
        return s
    lines = regime_line(s)

    manage_positions(ledger, cfg, s, s["strats"], log_dir, notifier)

    equity = equity_of(ledger)
    ledger["peak_equity"] = max(ledger["peak_equity"], equity)
    today = now.date().isoformat()
    if ledger["day"] != today:
        ledger["day"], ledger["day_start_equity"] = today, equity
    dd = 1 - equity / ledger["peak_equity"]
    if dd >= cfg["brake"]["max_drawdown_pct"] / 100 and not brake.is_halted(halt_file):
        brake.set_halt(f"paper drawdown {dd:.1%}", halt_file)
        notifier.send(f"BRAKE: paper account down {dd:.1%} from peak. Bot HALTED. "
                      f"Stops stay; restart by hand with python3 -m fund.bot.restart")

    strategy_of = {c[1]: c[2] for c in s["candidates"]}
    broker = PaperBroker(ledger, cfg, notifier, log_dir, now, strategy_of, s["btc"].open_time.iloc[-1])
    for score, sym, eff, strat, row, sig_px in s["candidates"]:
        if broker.paused or len(ledger["positions"]) >= cfg["max_open_trades"]:
            break
        if sym in ledger["positions"]:
            continue
        try:
            px = fetch.price(sym)
        except Exception:
            px = sig_px
        eq = equity_of(ledger)
        qty, stop = size(cfg, strat, row, px, eq)                    # 1% of total equity at risk...
        qty = min(qty, ledger["cash"] / (px * (1 + cfg["fee_rate_per_side"]) * (1 + cfg["slippage_per_side"])))  # ...but only with cash we have
        order = Order(symbol=sym, side="BUY", qty=qty, entry_price=px, stop_price=stop if stop == stop else None,
                      data_time=s["last_close"].to_pydatetime())
        acct = Account(equity=eq, peak_equity=ledger["peak_equity"], day_start_equity=ledger["day_start_equity"],
                       open_symbols=tuple(ledger["positions"]))
        gate.submit(order, acct, cfg, broker, notifier, halt_file=halt_file, now=now, exam_file=exam_file)

    equity = equity_of(ledger)
    ledger["peak_equity"] = max(ledger["peak_equity"], equity)
    save_ledger(ledger, ledger_path)
    append_csv(log_dir / "equity.csv", {"time": now.isoformat(), "equity": round(equity, 4),
                                         "cash": round(ledger["cash"], 4), "open": len(ledger["positions"]),
                                         "peak": round(ledger["peak_equity"], 4)})
    if lines:
        notifier.send("PAPER\n" + "\n".join(lines))
    return {"market": s["market"], "equity": equity, "positions": dict(ledger["positions"]),
            "halted": brake.is_halted(halt_file)}
