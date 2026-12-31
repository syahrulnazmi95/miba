# Strategies v3 changelog

## v3 - 2026-12-31 - created from RULES.md
- What: paper-momentum strategy set (Kakushadze & Serur, SSRN 3247865), written after RULES.md
  was committed and before any v3 result.
  - `core.py`: as v2/core.py, except momentum skips the last SKIP = max(1, round(MOMENTUM_BARS / 12))
    bars (paper 3.1 eq. 267), and score = mean / std (ddof=1) of the MOMENTUM_BARS 4h returns
    ending SKIP bars ago (paper 3.1 eq. 268-270). std 0 or NaN -> no score, no entry.
    SKIP is computed at call time so exam tuning of MOMENTUM_BARS applies. MA filter (4.1.1)
    and BTC regime switch (4.1.2) kept from v2. Stop, trail, time stop and sizing exactly v2.
  - `calm.py`, `ranging.py`: core rules, full risk (RISK_FRACTION 1.0).
  - `nervous.py`: core rules, half risk (RISK_FRACTION 0.5).
  - `free_fall.py`: re-exports v1 `free_fall` (no entries, stop tightens to close - 1 ATR).
- Why: owner asked to "re-strategize by using this paper"; RULES.md fixes the rules. No parameter
  was tuned; v1 and v2 files are unchanged.

## 2026-12-31: exam result (the one pre-registered attempt): FAIL, not used
Return/risk 0.75 vs BTC 0.82 (v2: 1.01). Double slippage 0.64. Worst drop -18.0% (v2 -17.8%).
Return +137% vs v2 +261% on the same exam, 781 trades. Report: fund/reports/exam_2026-12-31_v3.md.
Ranking by steady gains (mean/std) passed over the big, jumpy winners that pay for trend-following.
Rules are not re-tuned on this data (that would be curve-fitting). v2 stays the traded version.
