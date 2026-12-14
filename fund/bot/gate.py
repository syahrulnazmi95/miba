"""The only door to the exchange.

    submit(order, account, cfg, broker, notifier)

runs the brake, and only then hands the order to the broker. On any brake
failure it cancels open entry orders (protective stops are kept), pauses the
bot, sets the HALTED latch if the drawdown limit was hit, and alerts Telegram.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

import json

from . import brake
from .brake import Account, BrakeResult, Order
from .config import FUND_DIR

EXAM_STATUS = FUND_DIR / "reports" / "exam_status.json"


def exam_passed(path: Path | None = None, version: str | None = None) -> tuple[bool, str]:
    """The bot refuses to trade (paper or live) until the latest exam of ITS strategy version says PASS."""
    path = path or EXAM_STATUS
    try:
        s = json.loads(path.read_text())
    except (OSError, ValueError):
        return False, "no exam result found: run python3 -m fund.bot.exam"
    if version is not None and s.get("version", "v1") != version:
        return False, f"latest exam is for {s.get('version', 'v1')}, bot is set to {version}"
    return bool(s.get("passed")), s.get("verdict", "unknown")


class Broker(Protocol):
    def place(self, approval: BrakeResult) -> dict: ...
    def cancel_open_entry_orders(self) -> None: ...   # must NOT cancel stop orders
    def pause(self) -> None: ...


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


def submit(order: Order, account: Account, cfg: dict, broker: Broker, notifier: Notifier,
           halt_file: Path = brake.HALT_FILE, now=None, exam_file: Path | None = None) -> BrakeResult:
    passed, verdict = exam_passed(exam_file, cfg.get("strategy_version", "v1"))
    if not passed and not order.closes_position:
        result = BrakeResult(ok=False, order=order, reasons=(f"exam not passed ({verdict}): bot refuses to trade",))
        broker.cancel_open_entry_orders()
        broker.pause()
        notifier.send(f"REFUSED: {order.side} {order.symbol}. The strategies have not passed the exam.\n{verdict}")
        return result
    result = brake.check(order, account, cfg, now=now, halt_file=halt_file)
    if result.ok:
        broker.place(result)
        return result

    broker.cancel_open_entry_orders()
    broker.pause()
    if result.halt:
        brake.set_halt("; ".join(result.reasons), halt_file)
    headline = "BRAKE: bot HALTED (drawdown limit)" if result.halt else "BRAKE: order blocked, bot paused"
    notifier.send(f"{headline}\n{order.side} {order.symbol}\n- " + "\n- ".join(result.reasons)
                  + "\nOpen entry orders cancelled. Protective stops kept.")
    return result


def require_approval(approval: BrakeResult) -> Order:
    """Brokers call this first thing in place(). Refuses anything the brake did not pass."""
    if not isinstance(approval, BrakeResult) or not approval.ok:
        raise PermissionError("order refused: no passed brake check")
    return approval.order
