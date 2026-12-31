"""Portfolio backtest engine. Built by ENGINEER, used by SKEPTIC.

How a bar is simulated (no peeking):
  - Signals and regimes are read at the CLOSE of bar t; entries fill at the OPEN of bar t+1.
  - Every entry is sized to 1% risk (x the strategy's RISK_FRACTION) and must pass
    the real `brake.check()`, the same code the live bot uses.
  - Stops and targets are checked inside each bar. A gap through the stop fills at
    the open. If stop and target are both touched in one bar, the stop is assumed first.
  - Fees and slippage from config are paid on every fill.
  - Daily-loss brake: no new entries for the rest of the UTC day.
    Drawdown brake: no new entries for the rest of the run (logged as a HALT).
  - Exchange lot-size rounding is ignored (small effect at this account size).
  - When more coins signal than there are free slots, the highest `score` column wins
    (if the strategy provides one), else the most traded coin.
  - A strategy may set MAX_HOLD_BARS to override config max_hold_bars.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import brake, regime
from .brake import Account, Order

NO_HALT_FILE = Path("/nonexistent/fund-backtest-HALTED")


@dataclass
class Position:
    symbol: str
    strategy: str
    entry_time: pd.Timestamp
    entry_price: float
    qty: float
    stop: float
    target: float | None
    risk_usdt: float
    bars_held: int = 0
    last_px: float = 0.0


@dataclass
class Result:
    trades: pd.DataFrame
    equity: pd.Series
    halts: list = field(default_factory=list)
    daily_brakes: int = 0


def _utc(x) -> pd.Timestamp:
    t = pd.Timestamp(x)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def regimes_for(prices: dict[str, pd.DataFrame], market: pd.DataFrame) -> dict:
    """Effective regime per bar for each coin. Doesn't depend on strategy settings, so compute once."""
    mkt_lab = regime.label(market)
    return {sym: regime.effective(regime.label(df.reset_index(drop=True)), mkt_lab).to_numpy()
            for sym, df in prices.items()}


def prepare(prices: dict[str, pd.DataFrame], market: pd.DataFrame, strategies: dict,
            regimes: dict | None = None) -> dict:
    """Per coin: price arrays, effective regime per bar, and each strategy's signals."""
    regimes = regimes or regimes_for(prices, market)
    for s in strategies.values():                   # strategies that score against BTC (v4)
        if hasattr(s, "set_market"):
            s.set_market(market)
    out = {}
    for sym, df in prices.items():
        df = df.reset_index(drop=True)
        eff = regimes[sym]                                              # regime for trading AT bar j
        inds = {name: s.indicators(df) for name, s in strategies.items()}
        sigs = {name: s.entry(inds[name]).fillna(False).to_numpy(bool) for name, s in strategies.items()}
        out[sym] = {
            "t": df["open_time"].to_numpy(), "open": df["open"].to_numpy(float),
            "high": df["high"].to_numpy(float), "low": df["low"].to_numpy(float),
            "close": df["close"].to_numpy(float), "qv": df["quote_volume"].to_numpy(float),
            "regime": eff, "ind": inds, "sig": sigs,
            "pos": {t: i for i, t in enumerate(df["open_time"])},
        }
    return out


def run(prices: dict[str, pd.DataFrame], market: pd.DataFrame, strategies: dict, cfg: dict,
        start=None, end=None, universe: dict | None = None, prepared: dict | None = None) -> Result:
    """universe (optional): {date -> set of symbols allowed to OPEN trades that day}."""
    data = prepared or prepare(prices, market, strategies)
    timeline = sorted({t for d in data.values() for t in d["pos"]})
    if start is not None:
        timeline = [t for t in timeline if t >= _utc(start)]
    if end is not None:
        timeline = [t for t in timeline if t < _utc(end)]

    # entry events: bar j where the regime allows buying and that regime's signal fired at j-1
    events: dict = {}
    for sym, d in data.items():
        reg = d["regime"]
        for name in d["sig"]:
            if name in ("free fall", "unknown"):
                continue
            fired = np.zeros(len(reg), bool)
            fired[1:] = d["sig"][name][:-1]
            for j in np.flatnonzero(fired & (reg == name)):
                events.setdefault(d["t"][j], []).append((sym, int(j), name))
    events = {pd.Timestamp(k): v for k, v in events.items()}

    cost = cfg["slippage_per_side"]
    fee = cfg["fee_rate_per_side"]
    cash = float(cfg["starting_capital_usdt"])
    peak = day_start = cash
    open_pos: dict[str, Position] = {}
    trades, equity_curve, halts = [], [], []
    halted, day, day_blocked, daily_brakes = False, None, False, 0
    max_hold = cfg["max_hold_bars"]
    mark_prev = cash

    def close_position(p: Position, raw_price: float, when, reason: str):
        nonlocal cash
        px = raw_price * (1 - cost)
        proceeds = p.qty * px * (1 - fee)
        cash += proceeds
        cost_basis = p.qty * p.entry_price * (1 + fee)
        pnl = proceeds - cost_basis
        trades.append({"symbol": p.symbol, "strategy": p.strategy, "entry_time": p.entry_time,
                       "exit_time": when, "entry": p.entry_price, "exit": px, "qty": p.qty,
                       "pnl": pnl, "r": pnl / p.risk_usdt if p.risk_usdt else np.nan,
                       "bars": p.bars_held, "reason": reason})
        del open_pos[p.symbol]

    def mark(i_time) -> float:
        """Equity at the CLOSE of bar i_time. Only call after that bar has finished."""
        val = cash
        for p in open_pos.values():
            d = data[p.symbol]
            j = d["pos"].get(i_time)
            if j is not None:
                p.last_px = d["close"][j]
            val += p.qty * p.last_px
        return val

    def mark_at_open(i_time) -> float:
        """Equity at the OPEN of bar i_time: what the bot can really know when it buys."""
        val = cash
        for p in open_pos.values():
            d = data[p.symbol]
            j = d["pos"].get(i_time)
            val += p.qty * (d["open"][j] if j is not None else p.last_px)
        return val

    for t in timeline:
        today = t.normalize()
        if today != day:
            day, day_blocked = today, False
            day_start = mark_prev

        # 1) delisted coins exit at their last price; time stops exit at this bar's open
        for p in list(open_pos.values()):
            d = data[p.symbol]; j = d["pos"].get(t)
            if j is None and t > d["t"][-1]:
                close_position(p, p.last_px, t, "delisted")
                continue
            if j is not None and p.bars_held >= getattr(strategies[p.strategy], "MAX_HOLD_BARS", max_hold):
                close_position(p, d["open"][j], t, "time")

        # 2) entries at this bar's open, from signals at the previous close
        if not halted and not day_blocked:
            candidates = []
            for sym, j, reg in events.get(t, ()):
                if sym in open_pos:
                    continue
                if universe is not None and sym not in universe.get(today.date(), ()):
                    continue
                d = data[sym]
                ind = d["ind"][reg]
                rank = ind["score"].iloc[j - 1] if "score" in ind.columns else d["qv"][j - 1]
                candidates.append((rank, sym, reg, j))
            for _, sym, reg, j in sorted(candidates, reverse=True):
                if len(open_pos) >= cfg["max_open_trades"]:
                    break
                d, strat = data[sym], strategies[reg]
                row = d["ind"][reg].iloc[j - 1]
                entry_px = d["open"][j] * (1 + cost)
                stop = strat.initial_stop(row, entry_px)
                if not np.isfinite(stop) or stop <= 0 or stop >= entry_px:
                    continue
                equity_now = mark_at_open(t)   # fix: SKEPTIC day-3 bug 1 (was marked at the close)
                risk_usdt = equity_now * cfg["risk_per_trade_pct"] / 100 * strat.RISK_FRACTION
                per_unit = (entry_px - stop) + (entry_px + stop) * (fee + cost)
                qty = min(risk_usdt / per_unit, cash / (entry_px * (1 + fee)))
                acct = Account(equity=equity_now, peak_equity=peak, day_start_equity=day_start,
                               open_symbols=tuple(open_pos))
                order = Order(symbol=sym, side="BUY", qty=qty, entry_price=entry_px, stop_price=stop,
                              data_time=t.to_pydatetime())
                verdict = brake.check(order, acct, cfg, now=t.to_pydatetime(), halt_file=NO_HALT_FILE)
                if verdict.halt:
                    halted = True; halts.append((t, verdict.reasons)); break
                if not verdict.ok:
                    continue
                cash -= qty * entry_px * (1 + fee)
                tgt = strat.target(row, entry_px)
                open_pos[sym] = Position(sym, reg, t, entry_px, qty, stop, tgt, qty * per_unit,
                                         last_px=entry_px)

        # 3) inside the bar: stops first, then targets
        for p in list(open_pos.values()):
            d = data[p.symbol]; j = d["pos"].get(t)
            if j is None:
                continue
            o, h, l = d["open"][j], d["high"][j], d["low"][j]
            if l <= p.stop:
                close_position(p, min(o, p.stop), t, "stop")
            elif p.target is not None and h >= p.target:
                close_position(p, max(o, p.target), t, "target")

        # 4) at the close: trail stops using the regime for the next bar, count bars, mark equity
        for p in open_pos.values():
            d = data[p.symbol]; j = d["pos"].get(t)
            if j is None:
                continue
            p.bars_held += 1
            nxt = d["regime"][j + 1] if j + 1 < len(d["regime"]) else d["regime"][j]
            who = "free fall" if nxt == "free fall" else p.strategy
            row = d["ind"][who].iloc[j]
            new_stop = strategies[who].trail(row, p.stop, p.entry_price)
            if np.isfinite(new_stop) and new_stop > p.stop:
                p.stop = new_stop
        mark_prev = mark(t)
        equity_curve.append((t, mark_prev))
        peak = max(peak, mark_prev)
        if not day_blocked and mark_prev <= day_start * (1 - cfg["brake"]["max_daily_loss_pct"] / 100):
            day_blocked, daily_brakes = True, daily_brakes + 1
        if not halted and mark_prev <= peak * (1 - cfg["brake"]["max_drawdown_pct"] / 100):
            halted = True; halts.append((t, ("drawdown limit at close",)))

    # close anything still open at the last price (marked, not a real exit)
    last_t = timeline[-1] if timeline else None
    for p in list(open_pos.values()):
        d = data[p.symbol]
        j = d["pos"].get(last_t, len(d["close"]) - 1)
        close_position(p, d["close"][j], last_t, "end of test")

    eq = pd.Series(dict(equity_curve), name="equity")
    return Result(pd.DataFrame(trades), eq, halts, daily_brakes)


def stats(equity: pd.Series, trades: pd.DataFrame | None = None) -> dict:
    """Return, return per unit of risk (annualised Sharpe on daily equity), worst drop."""
    if equity.empty:
        return {}
    daily = equity.resample("1D").last().dropna()
    rets = daily.pct_change().dropna()
    years = max((daily.index[-1] - daily.index[0]).days / 365.25, 1e-9)
    total = daily.iloc[-1] / daily.iloc[0] - 1
    out = {
        "return": total,
        "cagr": (1 + total) ** (1 / years) - 1 if total > -1 else -1.0,
        "sharpe": rets.mean() / rets.std() * np.sqrt(365) if rets.std() > 0 else 0.0,
        "max_drawdown": (daily / daily.cummax() - 1).min(),
    }
    if trades is not None:
        out["trades"] = len(trades)
        out["win_rate"] = (trades.pnl > 0).mean() if len(trades) else np.nan
        out["avg_r"] = trades.r.mean() if len(trades) else np.nan
    return out


def buy_and_hold(df: pd.DataFrame, start=None, end=None, capital: float = 200.0, fee: float = 0.001) -> pd.Series:
    s = df.set_index("open_time")["close"]
    if start is not None:
        s = s[s.index >= pd.Timestamp(start, tz="UTC")]
    if end is not None:
        s = s[s.index < pd.Timestamp(end, tz="UTC")]
    return capital * (1 - fee) * s / s.iloc[0]
