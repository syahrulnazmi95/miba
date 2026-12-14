# Strategies v2 changelog

## v2 - 2026-12-14 - created from RULES.md
- What: trend-hold strategy set, written after RULES.md was committed and before any v2 result.
  - `core.py`: shared rules. Entry when close > close MOMENTUM_BARS ago and close > 50-bar SMA;
    score = momentum. Stop entry - 3 ATR(14), trail close - TRAIL_ATR x ATR, no target,
    MAX_HOLD_BARS = 120. Constants are module globals so the exam can tune them by setattr.
  - `calm.py`, `ranging.py`: core rules, full risk (RISK_FRACTION 1.0).
  - `nervous.py`: core rules, half risk (RISK_FRACTION 0.5).
  - `free_fall.py`: re-exports v1 `free_fall` (no entries, stop tightens to close - 1 ATR).
  - calm/ranging/nervous expose MAX_HOLD_BARS as a live lookup of `core.MAX_HOLD_BARS`.
- Why: owner chose option A on 2026-12-14 (see RULES.md). No parameter was tuned; v1 files are unchanged.
