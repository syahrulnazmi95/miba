"""The emergency brake. Owned by RISK.

Every order goes through `check()` before it can reach the exchange.
`gate.submit()` is the only function allowed to hand an order to a broker,
and the broker refuses anything without an approval made here.

Rules (limits come from fund/config.yaml -> brake):
  1. HALTED latch not set (set when drawdown limit is hit; owner clears it by hand)
  2. drawdown from peak  < max_drawdown_pct
  3. today's loss        < max_daily_loss_pct
  4. new positions are BUY only (spot, long only, no shorting)
  5. a stop is attached and sits below the entry price
  6. risk if stopped out (incl. fees + slippage) <= risk_per_trade_pct of equity
  7. price data no older than max_data_age_minutes
  8. open trades < max_open_trades, max one trade per coin
  9. order value >= min_order_usdt

Closing an existing position is always allowed: exits only ever reduce risk.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import STATE_DIR

HALT_FILE = STATE_DIR / "HALTED"


@dataclass(frozen=True)
class Account:
    equity: float               # cash + open positions marked at last price, USDT
    peak_equity: float          # highest equity since start or last owner restart
    day_start_equity: float     # equity at 00:00 UTC today
    open_symbols: tuple[str, ...] = ()


@dataclass(frozen=True)
class Order:
    symbol: str
    side: str                   # "BUY" or "SELL"
    qty: float
    entry_price: float
    stop_price: float | None
    data_time: datetime         # close time of the price bar this order is based on (UTC)
    closes_position: bool = False


@dataclass(frozen=True)
class BrakeResult:
    ok: bool
    order: Order
    reasons: tuple[str, ...]
    halt: bool = False          # True = drawdown limit hit, latch must be set


def is_halted(halt_file: Path = HALT_FILE) -> bool:
    return halt_file.exists()


def set_halt(reason: str, halt_file: Path = HALT_FILE) -> None:
    halt_file.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    halt_file.write_text(f"{stamp} {reason}\n")


def check(order: Order, account: Account, cfg: dict,
          now: datetime | None = None, halt_file: Path = HALT_FILE) -> BrakeResult:
    now = now or datetime.now(timezone.utc)
    b = cfg["brake"]
    reasons: list[str] = []

    # Exits: always allowed, as long as they really close something we hold.
    if order.closes_position:
        if order.side != "SELL":
            reasons.append("exit orders must be SELL (spot long only)")
        if order.symbol not in account.open_symbols:
            reasons.append(f"no open position in {order.symbol} to close")
        if order.qty <= 0:
            reasons.append("quantity must be positive")
        return BrakeResult(ok=not reasons, order=order, reasons=tuple(reasons))

    halt = False

    # 1. latch
    if is_halted(halt_file):
        reasons.append("bot is HALTED after hitting the drawdown limit; owner must restart by hand")

    # 2. drawdown
    if account.peak_equity <= 0 or account.equity <= 0:
        reasons.append("account equity unknown or zero")
    else:
        drawdown_pct = (1 - account.equity / account.peak_equity) * 100
        if drawdown_pct >= b["max_drawdown_pct"]:
            reasons.append(f"drawdown {drawdown_pct:.2f}% >= limit {b['max_drawdown_pct']}%")
            halt = True

    # 3. daily loss
    if account.day_start_equity > 0:
        day_loss_pct = (1 - account.equity / account.day_start_equity) * 100
        if day_loss_pct >= b["max_daily_loss_pct"]:
            reasons.append(f"today's loss {day_loss_pct:.2f}% >= limit {b['max_daily_loss_pct']}%")

    # 4. long only
    if order.side != "BUY":
        reasons.append("new positions must be BUY: no shorting on spot")

    # basic sanity
    if order.qty <= 0 or order.entry_price <= 0:
        reasons.append("quantity and entry price must be positive")

    # 5. stop attached and on the right side
    if not b.get("stop_required", True):
        reasons.append("config error: stop_required must be true")
    if order.stop_price is None or order.stop_price <= 0:
        reasons.append("no stop attached")
    elif order.stop_price >= order.entry_price:
        reasons.append("stop must be below entry for a long trade")

    # 6. risk per trade (only if the numbers above are usable)
    if order.stop_price and 0 < order.stop_price < order.entry_price and order.qty > 0 and account.equity > 0:
        cost_rate = cfg["fee_rate_per_side"] + cfg["slippage_per_side"]
        loss_at_stop = order.qty * (order.entry_price - order.stop_price)
        costs = order.qty * (order.entry_price + order.stop_price) * cost_rate
        risk_usdt = loss_at_stop + costs
        max_risk_pct = min(b["max_risk_per_trade_pct"], cfg["risk_per_trade_pct"])
        max_risk_usdt = account.equity * max_risk_pct / 100
        if risk_usdt > max_risk_usdt + 1e-9:
            reasons.append(f"risk ${risk_usdt:.2f} > max ${max_risk_usdt:.2f} ({max_risk_pct}% of equity)")

    # 7. fresh data
    if order.data_time.tzinfo is None:
        reasons.append("data time has no timezone")
    else:
        age = now - order.data_time
        if age > timedelta(minutes=b["max_data_age_minutes"]):
            reasons.append(f"price data is {age.total_seconds() / 60:.0f} min old (max {b['max_data_age_minutes']})")
        elif age < timedelta(minutes=-1):
            reasons.append("price data time is in the future")

    # 8. position limits
    if len(account.open_symbols) >= cfg["max_open_trades"]:
        reasons.append(f"already {len(account.open_symbols)} open trades (max {cfg['max_open_trades']})")
    if account.open_symbols.count(order.symbol) >= cfg["max_trades_per_coin"]:
        reasons.append(f"already holding {order.symbol}")

    # 9. minimum order
    if order.qty * order.entry_price < cfg["min_order_usdt"]:
        reasons.append(f"order value ${order.qty * order.entry_price:.2f} < minimum ${cfg['min_order_usdt']}")

    return BrakeResult(ok=not reasons, order=order, reasons=tuple(reasons), halt=halt)
