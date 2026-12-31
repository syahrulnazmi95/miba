# Residual-momentum v4: rules fixed before testing (2026-12-31)

Source: Kakushadze & Serur, "151 Trading Strategies" (SSRN 3247865), section 3.7
"Residual momentum" (eq. 278-282, after Blitz, Huij and Martens 2011). Owner said "lock in rules"
on 2026-12-31. Written and committed BEFORE the code exists or any v4 result is seen.
ONE attempt on the 2019-2026 data.

## Honesty note: this is the 4th attempt on the same data
v1 failed, v2 passed, v3 failed. Every extra attempt raises the chance that a pass is luck.
So v4 must beat v2 itself (not only BTC) before it is recommended (see "Pass rules").
One choice below was made AFTER seeing v3: the score is the CUMULATIVE residual return, not
residual mean/std. v3 showed that dividing by volatility drops the big winners trend-following
lives on. The paper offers both forms; this note says openly which one we picked and why.

## Idea
Pick coins that rise because of THEMSELVES, not just because BTC rose. A coin with beta 2 to BTC
looks like a star in every BTC rally and crashes hardest when it turns. Residual momentum takes
the BTC part out first, then ranks what is left.

## The one change from v2: the score (which coin gets a free slot)
With n = MOMENTUM_BARS, skip = round(n / 12) (the paper's 1-in-12 skip), r = coin 4h return,
b = BTC 4h return over the same bars:
- beta: OLS slope of r on b (with intercept) over the 3n bars ending `skip` bars ago
  (paper: 36-month estimation, 12-month formation, 1-month skip). At least n bars needed, else no score.
- residual over the formation window (the n bars ending `skip` bars ago), alpha left out (eq. 279):
  score = sum(r) - beta x sum(b).
- no score (NaN) -> no entry. BTC itself always scores 0.

## Everything else is exactly v2
- Universe: top 20 by 30-day volume each day, same exclusions (incl. pegged coins).
- Entry: effective regime calm, ranging or nervous; close > close n bars ago; close > SMA(50).
- Exit: stop entry - 3 ATR; trail close - TRAIL_ATR x ATR, never lowered; 120-bar time stop;
  free fall tightens to 1 ATR. No profit target.
- Size: 1% risk (half in nervous), max 3 open, same brake.

## Tuning grid (walk-forward, tuned only on the 2 years before each window)
MOMENTUM_BARS in {90, 180, 360}, TRAIL_ATR in {3, 4, 5}  (same as v2 and v3).

## Pass rules
1. v2's six checks, unchanged.
2. To be RECOMMENDED for a switch it must also beat v2 on the same exam:
   return/risk above v2's 1.01 AND worst drop no deeper than -20%.
   Pass without beating v2 -> "pass, no switch".

## Engineering note
The score needs BTC prices. The backtest hands them over through set_market(). The live bot
(watch.py, paper.py) does NOT do this yet. Without BTC the strategy gives no signals (fails
closed). Wiring the live bot is required BEFORE any switch, and only if v4 is recommended.

## What a switch would mean
Switching restarts the 30-day paper clock. Only the owner decides ("switch to v4").
