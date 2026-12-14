# Trend-hold v2: rules fixed before testing (2026-12-14)

Owner chose option A on 2026-12-14. These rules are written and committed BEFORE the code
is written or any v2 result is seen. This is the ONE new attempt on the 2019-2026 data.

## Idea
When the market isn't in free fall, hold the strongest large coins and let winners run.
Sell when the trend breaks or free fall starts.

## Universe
Top **20** coins by 30-day volume ON EACH DAY (same exclusions as v1: no stablecoins,
leveraged tokens, wrapped coins, tokenized stocks, or coins listed under 90 days).

## Entry (at the close of a 4h bar, buy at the next open)
- the coin's effective regime is calm, ranging or nervous (never free fall)
- momentum: close is above the close MOMENTUM_BARS ago (default 180 bars = 30 days)
- the close is above the 50-bar average
- if more coins qualify than there are free slots (max 3 open), buy the highest momentum first

## Exit
- stop at entry - 3 x ATR(14), then trail at close - TRAIL_ATR x ATR(14) (default 4), never lowered
- in free fall the stop tightens to close - 1 x ATR (shared free_fall rule)
- time stop: MAX_HOLD_BARS = 120 bars (20 days)
- no fixed profit target

## Size
1% of equity at risk per trade (half in nervous), max 3 open, via the same brake as v1.

## Tuning grid (walk-forward: tuned only on the 2 years before each test window)
MOMENTUM_BARS in {90, 180, 360}, TRAIL_ATR in {3, 4, 5}.

## Pass rules: v1's five checks PLUS
6. return/risk with DOUBLE slippage must also beat buy-and-hold BTC.

## Known trade-off
Trades last days to weeks (up to 20 days), longer than the owner's "intraday to a few days".
The owner accepted this by choosing option A.
