"""The only door to the exchange.

    submit(order, account, cfg, broker, notifier)

runs the brake, and only then hands the order to the broker. On any brake
failure it cancels open entry orders (protective stops are kept), pauses the
bot, sets the HALTED latch if the drawdown limit was hit, and alerts Telegram.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from . import brake
from .brake import Account, BrakeResult, Order


class Broker(Protocol):
    def place(self, approval: BrakeResult) -> dict: ...
    def cancel_open_entry_orders(self) -> None: ...   # must NOT cancel stop orders
    def pause(self) -> None: ...


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


def submit(order: Order, account: Account, cfg: dict, broker: Broker, notifier: Notifier,
           halt_file: Path = brake.HALT_FILE, now=None) -> BrakeResult:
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
