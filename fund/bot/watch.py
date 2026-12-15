"""The bot, in WATCH-ONLY mode. Built by ENGINEER.

Every 4 hours, just after a bar closes, it:
  1. refreshes the day's universe (top N by 30-day volume, same rules as the exam)
  2. reads the live regime for BTC and each coin
  3. finds coins whose strategy would buy, sizes them at 1% risk, runs the REAL brake
     and the exam check on each, and writes what it WOULD do to fund/logs/signals.csv
  4. sends a Telegram message when there is something to say
At 08:00 it sends the daily report, at 02:00 the night-shift review (owner's timezone).

It sends NO orders, paper or real. There is no broker connected in this version.

    python3 -m fund.bot.watch          # run forever (systemd keeps it alive)
    python3 -m fund.bot.watch --once   # one cycle now, then exit (for checking)
"""
from __future__ import annotations

import argparse
import csv
import json
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from fund.strategies import load_all

from . import brake, feed, gate, regime, report, universe
from .brake import Account, Order
from .config import FUND_DIR, STATE_DIR, load_config

LOG_DIR = FUND_DIR / "logs"
TOP_N = {"v1": 200, "v2": 20}          # must match fund/bot/exam.py VERSIONS
BARS = 1500                            # enough history for the regime detector (needs 1000+)


def append_csv(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def todays_universe(cfg: dict, version: str, state_dir: Path = STATE_DIR, fetch=feed) -> list[str]:
    cache = state_dir / "universe_live.json"
    today = date.today().isoformat()
    if cache.exists():
        c = json.loads(cache.read_text())
        if c.get("date") == today and c.get("version") == version and c.get("rules") == universe.RULES_VERSION:
            return c["symbols"]
    vol, closes = fetch.daily_tables(fetch.usdt_symbols())
    u = universe.build(vol, cfg, top_n=TOP_N[version], closes=closes)
    symbols = sorted(u[max(u)])
    state_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"date": today, "version": version, "symbols": symbols,
                                 "rules": universe.RULES_VERSION}))
    return symbols


def scan(cfg: dict, notifier, now: datetime, fetch=feed, log_dir: Path = LOG_DIR,
         state_dir: Path = STATE_DIR, symbols: list[str] | None = None, extra: list[str] = ()) -> dict:
    """Read the market once: regimes, per-coin data and ranked buy candidates. Shared by
    watch-only and paper mode. `extra` = coins to fetch even if not in today's universe
    (open paper positions)."""
    version = cfg.get("strategy_version", "v1")
    strats = load_all(version)
    symbols = symbols if symbols is not None else todays_universe(cfg, version, state_dir, fetch)

    btc = fetch.klines("BTCUSDT", "4h", BARS, now=now)
    last_close = btc.open_time.iloc[-1] + pd.Timedelta(hours=4)
    if now - last_close.to_pydatetime() > timedelta(hours=4, minutes=10):
        notifier.send(f"DATA STALE: last BTC bar closed {last_close:%Y-%m-%d %H:%M} UTC. No signals this cycle.")
        return {"stale": True}
    market = regime.next_bar(btc)
    prev_file = state_dir / "last_market_regime.txt"
    prev = prev_file.read_text().strip() if prev_file.exists() else None
    state_dir.mkdir(parents=True, exist_ok=True)
    prev_file.write_text(market)
    append_csv(log_dir / "regime.csv", {"time": f"{last_close:%Y-%m-%d %H:%M}", "market": market,
                                         "line": regime.explain(btc, "MARKET (BTC)")})

    frames, candidates = {"BTCUSDT": btc}, []
    for sym in list(dict.fromkeys(list(symbols) + list(extra))):
        try:
            df = btc if sym == "BTCUSDT" else fetch.klines(sym, "4h", BARS, now=now)
        except Exception as e:                       # one bad coin must not stop the cycle
            append_csv(log_dir / "errors.csv", {"time": now.isoformat(), "symbol": sym, "error": repr(e)[:200]})
            continue
        frames[sym] = df
        if sym not in symbols or len(df) < 300 or df.open_time.iloc[-1] != btc.open_time.iloc[-1]:
            continue
        eff = regime.more_cautious(regime.next_bar(df), market)
        if eff in ("free fall", "unknown"):
            continue
        strat = strats[eff]
        ind = strat.indicators(df)
        if not bool(strat.entry(ind).fillna(False).iloc[-1]):
            continue
        row = ind.iloc[-1]
        score = float(row["score"]) if "score" in ind.columns else float(df.quote_volume.iloc[-1])
        candidates.append((score, sym, eff, strat, row, float(df.close.iloc[-1])))
    candidates.sort(key=lambda c: -c[0])
    return {"btc": btc, "last_close": last_close, "market": market, "prev": prev, "frames": frames,
            "candidates": candidates, "strats": strats, "version": version, "coins": len(symbols)}


def size(cfg: dict, strat, row, px: float, equity: float) -> tuple[float, float]:
    """(qty, stop) for 1% risk x the strategy's RISK_FRACTION, fees and slippage included."""
    stop = strat.initial_stop(row, px)
    risk = equity * cfg["risk_per_trade_pct"] / 100 * strat.RISK_FRACTION
    cost = cfg["fee_rate_per_side"] + cfg["slippage_per_side"]
    per_unit = (px - stop) + (px + stop) * cost if stop == stop and stop < px else float("nan")
    qty = min(risk / per_unit, equity / px) if per_unit == per_unit and per_unit > 0 else 0.0
    return qty, stop


def regime_line(s: dict) -> list[str]:
    if s["prev"] is not None and s["prev"] != s["market"]:
        return [f"REGIME CHANGE: market {s['prev'].upper()} -> {s['market'].upper()}\n"
                f"{regime.explain(s['btc'], 'BTC')}"]
    return []


def cycle(cfg: dict, notifier, now: datetime | None = None, fetch=feed,
          log_dir: Path = LOG_DIR, state_dir: Path = STATE_DIR, symbols: list[str] | None = None) -> dict:
    """WATCH-ONLY: log what the bot would buy. No broker, no orders."""
    now = now or datetime.now(timezone.utc)
    s = scan(cfg, notifier, now, fetch, log_dir, state_dir, symbols)
    if s.get("stale"):
        return s
    exam_ok, exam_verdict = gate.exam_passed(version=s["version"])
    equity = float(cfg["starting_capital_usdt"])
    acct = Account(equity=equity, peak_equity=equity, day_start_equity=equity, open_symbols=())
    signals = []
    for score, sym, eff, strat, row, px in s["candidates"][: cfg["max_open_trades"]]:
        qty, stop = size(cfg, strat, row, px, equity)
        order = Order(symbol=sym, side="BUY", qty=qty, entry_price=px, stop_price=stop if stop == stop else None,
                      data_time=s["last_close"].to_pydatetime())
        verdict = brake.check(order, acct, cfg, now=now, halt_file=brake.HALT_FILE)
        sig = {"time": f"{s['last_close']:%Y-%m-%d %H:%M}", "symbol": sym, "regime": eff, "version": s["version"],
               "would_buy_at": round(px, 8), "stop": round(stop, 8) if stop == stop else "", "qty": round(qty, 8),
               "usdt": round(qty * px, 2), "brake": "ok" if verdict.ok else "; ".join(verdict.reasons),
               "exam": "passed" if exam_ok else "NOT passed", "action": "WATCH ONLY: no order sent"}
        append_csv(log_dir / "signals.csv", sig)
        signals.append(sig)

    lines = regime_line(s)
    for g in signals:
        lines.append(f"WOULD BUY {g['symbol']} ~{g['would_buy_at']} stop {g['stop']} (${g['usdt']}) "
                     f"[{g['regime']}] brake: {g['brake']}. Exam {g['exam']}. No order sent.")
    if lines:
        notifier.send("WATCH-ONLY\n" + "\n".join(lines))
    return {"market": s["market"], "signals": signals, "coins": s["coins"], "exam": exam_verdict}


def next_cycle_time(now: datetime) -> datetime:
    """90 seconds after the next 4h bar close (00, 04, 08, 12, 16, 20 UTC)."""
    base = now.replace(minute=0, second=0, microsecond=0)
    base = base.replace(hour=base.hour - base.hour % 4) + timedelta(hours=4)
    return base + timedelta(seconds=90)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_config()
    if not cfg.get("watch_only", True) and cfg.get("mode") != "paper":
        raise SystemExit("Only watch_only or paper mode exist. There is no live broker in this version.")
    from .notify import Telegram
    tg = Telegram()

    def run_cycle(c, now=None):
        if c.get("watch_only", True):
            return cycle(c, tg, now)
        if c.get("mode") != "paper":
            raise SystemExit("mode must be paper: no live broker exists")
        from . import paper
        return paper.cycle(c, tg, now)

    if a.once:
        print(json.dumps(run_cycle(cfg), default=str, indent=2))
        return 0

    tz = ZoneInfo(cfg.get("timezone", "UTC"))
    label = "WATCH-ONLY mode. No orders" if cfg.get("watch_only", True) else "PAPER mode. Pretend money only, no real orders"
    tg.send(f"Fund bot started in {label} ({cfg.get('strategy_version')}).")
    due = next_cycle_time(datetime.now(timezone.utc))
    start_local = datetime.now(timezone.utc).astimezone(tz)
    hm = start_local.strftime("%H:%M")                 # don't fire today's reports just because we started late
    sent = {"report": start_local.date() if hm >= cfg["daily_report"] else None,
            "night": start_local.date() if hm >= cfg["night_shift"] else None}
    while True:
        try:
            now = datetime.now(timezone.utc)
            if now >= due:
                run_cycle(load_config(), now)
                due = next_cycle_time(now)
            local = now.astimezone(tz)
            if local.strftime("%H:%M") >= cfg["daily_report"] and sent["report"] != local.date():
                sent["report"] = local.date()
                tg.send(report.daily_report(load_config()))
            if local.strftime("%H:%M") >= cfg["night_shift"] and sent["night"] != local.date():
                sent["night"] = local.date()
                tg.send(report.night_shift(load_config()))
        except Exception:
            err = traceback.format_exc(limit=3)
            append_csv(LOG_DIR / "errors.csv", {"time": datetime.now(timezone.utc).isoformat(), "symbol": "",
                                                "error": err[-300:]})
            tg.send(f"BOT ERROR (it keeps running):\n{err[-600:]}")
            due = max(due, datetime.now(timezone.utc) + timedelta(minutes=5))
        time.sleep(30)


if __name__ == "__main__":
    raise SystemExit(main())
