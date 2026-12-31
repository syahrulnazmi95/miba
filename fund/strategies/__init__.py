"""One strategy file per regime. Every file follows the same contract:

    NAME: str                     the regime it serves ("calm", "ranging", "nervous", "free fall")
    RISK_FRACTION: float          1.0 = full 1% risk, 0.5 = half
    indicators(df) -> DataFrame   values at the CLOSE of each bar, using that bar and earlier only
    entry(ind) -> Series[bool]    True at the close of bar t = buy at the open of bar t+1
    initial_stop(row, entry_price) -> float      below entry_price
    target(row, entry_price) -> float | None     take-profit price, or None
    trail(row, stop, entry_price) -> float       suggested stop at this close; engine never lowers a stop
Optional:
    MAX_HOLD_BARS: int            overrides config max_hold_bars for trades opened by this file
    indicators() column "score"   ranks competing signals (higher first)

`row` is one row of indicators() at the signal bar (for initial_stop/target)
or at the latest closed bar (for trail). Long only. No orders are sent from here.
"""
from importlib import import_module

REGIME_FILES = {"calm": "calm", "ranging": "ranging", "nervous": "nervous", "free fall": "free_fall"}


def load_all(version: str = "v1") -> dict:
    """v1 = the files in this folder. v2 = fund/strategies/v2/ (trend-hold, see v2/RULES.md).
    v3 = fund/strategies/v3/ (paper-momentum, see v3/RULES.md)."""
    pkg = "fund.strategies" if version == "v1" else f"fund.strategies.{version}"
    return {regime: import_module(f"{pkg}.{mod}") for regime, mod in REGIME_FILES.items()}
