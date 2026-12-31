# Strategies v4 changelog

## v4 - 2026-12-31 - created from RULES.md
- What: residual-momentum strategy set, written after RULES.md was committed and before any v4 result.
  - `core.py`: v2's core with ONLY the score changed. Same constants, entry (close > close
    MOMENTUM_BARS ago and close > 50-bar SMA), stop entry - 3 ATR(14), trail close - TRAIL_ATR x ATR,
    no target, MAX_HOLD_BARS = 120. New score = cumulative residual return vs BTC
    (Kakushadze & Serur, SSRN 3247865, section 3.7, eq. 278-282): skip = max(1, round(n/12)),
    beta over 3n bars (min n), score = sum(r) - beta x sum(b) over n bars, alpha left out.
    Signal also needs a score, so no BTC (set_market not called) = no signals (fails closed).
  - `set_market(market_df)` in core and a passthrough in every regime file, so the backtest
    engine can hand over the BTC frame on any module.
  - `calm.py`, `ranging.py`: core rules, full risk (RISK_FRACTION 1.0).
  - `nervous.py`: core rules, half risk (RISK_FRACTION 0.5).
  - `free_fall.py`: re-exports v1 `free_fall` (no entries, stop tightens to close - 1 ATR).
- Why: owner said "lock in rules" on 2026-12-31 (see RULES.md). No parameter was tuned;
  v1, v2 and v3 files are unchanged. The live bot is NOT wired to set_market yet (RULES.md).

## 2026-12-31: exam result (the one pre-registered attempt): FAIL, not used
Return/risk 0.77 vs BTC 0.82 (v2: 1.01). Double slippage 0.69. Worst drop -19.4% (v2 -17.8%).
Return +156% vs v2 +261%, 832 trades, 88% of windows without a halt (v2 94%).
Removing BTC's part of the move left fewer long-running winners (29 time-stop exits vs v2's 46).
Not re-tuned on this data. v2 stays the traded version. The live bot was not wired for v4.
