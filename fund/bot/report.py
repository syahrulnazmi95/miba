"""AUDITOR's reports, built only from the bot's own log files (no invented numbers).

daily_report(): 08:00. Regime and why, yesterday's would-be trades, brake distance,
                exam status, and fixes waiting for the owner.
night_shift():  02:00. A mechanical review of the last 24h: how each would-be trade
                has done since, regime flips, errors. Proposed rule fixes with before/after
                backtests are made by the lead (Claude) from these logs; the owner replies
                "apply N" or "skip". Nothing is ever applied automatically.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from . import gate
from .config import FUND_DIR

LOG_DIR = FUND_DIR / "logs"
FIXES_FILE = FUND_DIR / "reports" / "fixes_waiting.json"


def _read(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    if "time" in df:
        df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce", format="mixed")
    return df


def _last_24h(df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    if df.empty or "time" not in df:
        return df
    return df[df["time"] >= pd.Timestamp(now) - pd.Timedelta(hours=24)]


def daily_report(cfg: dict, log_dir: Path = LOG_DIR, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    reg, sig = _read(log_dir / "regime.csv"), _read(log_dir / "signals.csv")
    passed, verdict = gate.exam_passed(version=cfg.get("strategy_version", "v1"))
    regime_line = reg["line"].iloc[-1] if not reg.empty else "no regime logged yet"
    y = _last_24h(sig, now)
    trades = "\n".join(f"  - {r.symbol} would buy ~{r.would_buy_at}, stop {r.stop} [{r.regime}] brake: {r.brake}"
                       for r in y.itertuples()) or "  - none"
    fixes = json.loads(FIXES_FILE.read_text()) if FIXES_FILE.exists() else []
    waiting = "\n".join(f"  {i + 1}. {f}" for i, f in enumerate(fixes)) or "  nothing"
    if not cfg.get("watch_only", True):
        return _paper_report(cfg, log_dir, now, regime_line, passed, verdict, waiting)
    return (f"DAILY REPORT {now:%Y-%m-%d} (WATCH-ONLY, {cfg.get('strategy_version')})\n"
            f"REGIME: {regime_line}\n"
            f"YESTERDAY: {len(y)} would-be trades, $0 real P&L (no orders are sent)\n{trades}\n"
            f"BRAKE: no open positions; limits 15% drawdown / 3% day / 1% per trade\n"
            f"EXAM: {'PASSED' if passed else 'NOT passed'}: {verdict}\n"
            f"WAITING ON YOU:\n{waiting}")


def night_shift(cfg: dict, log_dir: Path = LOG_DIR, now: datetime | None = None, fetch=None) -> str:
    """Mechanical review. `fetch` (fund.bot.feed) is used to price would-be trades now."""
    now = now or datetime.now(timezone.utc)
    if fetch is None:
        from . import feed as fetch
    reg, sig, err = (_read(log_dir / f) for f in ("regime.csv", "signals.csv", "errors.csv"))
    lines = [f"NIGHT SHIFT {now:%Y-%m-%d} (review of the last 24h)"]
    y = _last_24h(sig, now)
    for r in y.itertuples():
        try:
            last = float(fetch.klines(r.symbol, "4h", 3, now=now).close.iloc[-1])
            move = last / float(r.would_buy_at) - 1
            hit = r.stop != "" and pd.notna(r.stop) and last <= float(r.stop)
            lines.append(f"- {r.symbol}: {move:+.1%} since signal{' (would be STOPPED OUT)' if hit else ''}")
        except Exception as e:
            lines.append(f"- {r.symbol}: price check failed ({e.__class__.__name__})")
    if y.empty:
        lines.append("- no would-be trades")
    r24 = _last_24h(reg, now)
    flips = int((r24["market"] != r24["market"].shift()).sum() - 1) if len(r24) > 1 else 0
    lines.append(f"- market regime changes: {max(flips, 0)}" + (" (CHOPPY: possible misread)" if flips >= 2 else ""))
    e24 = _last_24h(err, now)
    lines.append(f"- errors: {len(e24)}")
    lines.append("Fix proposals (max 3, with backtest before/after) come from the lead; reply \"apply N\" or \"skip\".")
    return "\n".join(lines)


def _paper_report(cfg, log_dir, now, regime_line, passed, verdict, waiting, state_dir=None) -> str:
    from .config import STATE_DIR
    from .brake import is_halted
    state_dir = state_dir or STATE_DIR
    tr = _last_24h(_read(log_dir / "trades.csv"), now)
    eq = _read(log_dir / "equity.csv")
    ledger = json.loads((state_dir / "paper_ledger.json").read_text()) if (state_dir / "paper_ledger.json").exists() else None
    start = (state_dir / "paper_started.txt").read_text().strip() if (state_dir / "paper_started.txt").exists() else None
    days = (now - datetime.fromisoformat(start)).days if start else 0
    sells = tr[tr.side == "SELL"] if not tr.empty else tr
    pnl = float(pd.to_numeric(sells["pnl"], errors="coerce").sum()) if not sells.empty else 0.0
    lines = "\n".join(f"  - {r.side} {r.symbol} @ {r.price:.6g}" + (f" P&L ${float(r.pnl):+.2f} ({r.reason})" if r.side == "SELL" else "")
                      for r in tr.itertuples()) or "  - none"
    equity = float(eq["equity"].iloc[-1]) if not eq.empty else float(cfg["starting_capital_usdt"])
    peak = ledger["peak_equity"] if ledger else equity
    day0 = ledger["day_start_equity"] if ledger else equity
    dd, day_loss = 1 - equity / peak, 1 - equity / day0
    pos = "\n".join(f"  - {k}: in @ {v['entry']:.6g}, stop {v['stop']:.6g}, {v['bars_held']} bars"
                     for k, v in (ledger or {}).get("positions", {}).items()) or "  - none"
    return (f"DAILY REPORT {now:%Y-%m-%d} (PAPER, {cfg.get('strategy_version')}, day {days} of 30)\n"
            f"REGIME: {regime_line}\n"
            f"YESTERDAY: {len(tr)} fills, realised P&L ${pnl:+.2f} (pretend money)\n{lines}\n"
            f"EQUITY: ${equity:.2f}  PEAK: ${peak:.2f}  OPEN:\n{pos}\n"
            f"BRAKE DISTANCE: drawdown {dd:.1%} of 15%, today {max(day_loss, 0):.1%} of 3%"
            f"{'  ** HALTED **' if is_halted() else ''}\n"
            f"EXAM: {'PASSED' if passed else 'NOT passed'}: {verdict}\n"
            f"WAITING ON YOU:\n{waiting}")
