"""One strategy file per regime. Every file follows the same contract:

    NAME: str                     the regime it serves ("calm", "ranging", "nervous", "free fall")
    RISK_FRACTION: float          1.0 = full 1% risk, 0.5 = half
    indicators(df) -> DataFrame   values at the CLOSE of each bar, using that bar and earlier only
    entry(ind) -> Series[bool]    True at the close of bar t = buy at the open of bar t+1
    initial_stop(row, entry_price) -> float      below entry_price
    target(row, entry_price) -> float | None     take-profit price, or None
    trail(row, stop, entry_price) -> float       suggested stop at this close; engine never lowers a stop

`row` is one row of indicators() at the signal bar (for initial_stop/target)
or at the latest closed bar (for trail). Long only. No orders are sent from here.
"""
from importlib import import_module

REGIME_FILES = {"calm": "calm", "ranging": "ranging", "nervous": "nervous", "free fall": "free_fall"}


def load_all() -> dict:
    return {regime: import_module(f"fund.strategies.{mod}") for regime, mod in REGIME_FILES.items()}
