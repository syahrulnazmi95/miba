# Paper-momentum v3: rules fixed before testing (2026-12-31)

Source: Kakushadze & Serur, "151 Trading Strategies" (SSRN 3247865, 2018), uploaded by the
owner with "re-strategize by using this paper". These rules are written and committed BEFORE
the code is written or any v3 result is seen. ONE attempt on the 2019-2026 data.

## What we take from the paper, and why
| Paper section | Idea | How v3 uses it |
|---|---|---|
| 3.1 Price-momentum, eq. 267 | cumulative return over a formation period, SKIPPING the most recent part (short-term reversal) | entry needs momentum > 0 measured from SKIP bars ago, not from the last bar |
| 3.1 eq. 268-270 (and 4.6 eq. 372) | rank by RISK-ADJUSTED momentum (mean return / volatility), because raw momentum overweights volatile assets | the "score" that picks which coin gets a free slot = mean 4h return / std of 4h returns over the formation period, skip excluded |
| 4.1.1 Momentum rotation with MA filter | buy winners only if price > moving average | kept: close > 50-bar SMA |
| 4.1.2 Dual momentum | buy only when the broad market (here BTC) is trending up | kept: the BTC regime switch (free fall blocks all buys) |
| 3.1 eq. 271-272, 4.6 eq. 372 | weights ~ 1/volatility | kept: 1% risk with an ATR stop already sizes each trade by 1/volatility |

## What we do NOT take
- 18.2 neural network: many free parameters on a few thousand 4h bars, the paper itself warns of over-fitting.
- 18.3 tweet sentiment: no real, sourced tweet feed; breaks the "real data only" rule.
- 3.8-3.10, 4.4, 10.3 pairs / mean-reversion / contrarian: need short selling (spot is long only); v1's mean-reversion already failed.
- 3.14-3.15 support-resistance, channels: same family as v1, which failed.
- 3.7 residual momentum and 6.5 volatility targeting: good candidates, but they need engine changes; NOT in this attempt (one change set per attempt).
- Options, bonds, futures, real estate etc.: not tradable here.

## Rules (everything not listed is exactly v2)
- Universe: top 20 by 30-day volume each day, same exclusions as v2 (incl. pegged coins).
- SKIP_BARS = round(MOMENTUM_BARS / 12)  (the paper's 1-in-12 skip; not a free parameter).
- Entry: effective regime calm, ranging or nervous; close[t-SKIP] / close[t-SKIP-MOMENTUM_BARS] - 1 > 0; close > SMA(50).
- Score: mean / std of the 4h returns from t-SKIP-MOMENTUM_BARS to t-SKIP (std 0 or NaN -> no score, no entry).
- Exit, stop, trail, time stop, sizing, brake: exactly v2 (stop 3 ATR, trail TRAIL_ATR x ATR, 120-bar time stop, 1% risk, half in nervous, max 3 open).

## Tuning grid (walk-forward, tuned only on the 2 years before each test window)
MOMENTUM_BARS in {90, 180, 360}, TRAIL_ATR in {3, 4, 5}  (same grid as v2, so the comparison is fair).

## Pass rules
v2's six checks, unchanged. And v3 must ALSO not be worse than v2 on the same exam to be worth
a switch: if v3 passes but scores below v2 on return/risk AND worst drop, the verdict is
"pass, no switch".

## What a switch would mean
Paper days count for the strategy that goes live. Switching to v3 restarts the 30-day paper clock.
Only the owner decides ("switch to v3").
