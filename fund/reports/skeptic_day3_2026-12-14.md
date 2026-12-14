# SKEPTIC day 3: bug hunt and first look at the v1 strategies (2026-12-14)

**This is NOT the pass/fail exam.** It is one in-sample run on two coins (BTC and ETH) that were
picked because they are big today, which is survivorship bias. Nothing was tuned here and nothing was
tested on unseen data. Tomorrow's walk-forward exam decides pass or fail.

**Setup.** Real Binance 4h bars, 2018-01-01 to 2026-12-13. Coins: BTCUSDT and ETHUSDT. Market regime: BTC.
Start: $200. Costs: 0.1% fee plus 0.05% slippage per side (base), and 0.1% slippage per side (double).
Engine, brake and strategies were run as committed (`2ceee7d`). None of them was edited.

**Test suite.** `python3 -m pytest fund/tests -q` gives `58 passed`.

Where the numbers come from (all scripts in `fund/reports/scripts/`, all outputs in `fund/reports/scripts/out_day3/`):

| Script | Output files |
|---|---|
| `day3_baseline.py` | `baseline_summary.json`, `baseline_by_strategy.csv`, `baseline_by_reason.csv`, `baseline_by_strategy_reason.csv`, `baseline_by_symbol.csv`, `baseline_by_year.csv`, `baseline_trades_*.csv`, `baseline_equity_*.csv` |
| `day3_attacks.py` | `attacks.json`, `attacks_yearly_restart.csv`, `attacks_latch_off_by_{strategy,year,reason}.csv`, `attacks_trades_latch_off.csv` |
| `day3_robustness.py` | `robustness.csv` |
| `day3_repro_mark_lookahead.py` | `repro_mark_lookahead.txt` |
| `day3_sizing_check.py` | `sizing_check.txt` |
| `day3_reentry_check.py` | `reentry_check.txt` |

---

## 1. Headline: strategy vs buy-and-hold BTC, 2018-01-01 to 2026-12-13

"Return/risk" means the annualised Sharpe ratio on daily equity. Higher is better.

| Run | Trades | Return | Return/risk (Sharpe) | Max drawdown | Win rate |
|---|---|---|---|---|---|
| v1 strategies, base costs | 235 | +5.60% | 0.119 | -15.75% | 40.85% |
| v1 strategies, double slippage | 202 | +2.97% | 0.081 | -15.28% | 40.59% |
| Buy-and-hold BTC | 1 | +255.76% | 0.547 | -81.18% | n/a |
| Buy-and-hold ETH (for reference) | 1 | +94.69% | 0.515 | -93.97% | n/a |

Source: `day3_baseline.py` -> `baseline_summary.json`.

**The most important fact on this page:** the drawdown brake latched on **2022-11-09 04:00 UTC**.
After that, the bot made no new trades for the rest of the run, so 2023 to 2026 is all cash (see the
per-year table). The +5.60% is "made a little by 2020, gave most of it back, then got switched off".
With double slippage, the latch fired even earlier, on **2022-02-20 08:00 UTC**.

The latch does what `config.yaml` says ("full stop until you restart by hand"). In a 9-year backtest,
though, it means most of the record is untested. To see what the strategies do after a restart,
I ran two diagnostics. They are **not** a relaxed rule. They are only there to look past the latch:

| Diagnostic (not a rule change) | Trades | Return | Sharpe | Max drawdown | Win rate |
|---|---|---|---|---|---|
| Latch off (`max_drawdown_pct` 100, config copy), base costs | 435 | -10.60% | -0.103 | -29.76% | 38.62% |
| Latch off, double slippage | 436 | -19.47% | -0.250 | -34.69% | 37.84% |

Source: `day3_attacks.py` -> `attacks.json` (keys `latch_off_full`, `latch_off_double_slip`).

**In plain words:** when the strategies keep trading, they lose money over 2018 to 2026. Their
drawdown (-29.76%) is still far smaller than BTC's (-81.18%). Their return per unit of risk
(-0.103) is far below BTC's (0.547).

---

## 2. Breakdowns (baseline run, base costs, real brake on)

### By strategy (`baseline_by_strategy.csv`)
| Strategy | Trades | P&L (USDT) | Win rate | Avg R | Sum R |
|---|---|---|---|---|---|
| calm | 88 | +42.84 | 44.32% | +0.253 | +22.29 |
| nervous | 73 | +4.80 | 49.32% | +0.055 | +4.01 |
| ranging | 74 | -36.45 | 28.38% | -0.227 | -16.78 |

With the latch off (`attacks_latch_off_by_strategy.csv`): calm 168 trades +27.86, nervous 135 trades +5.19,
ranging 132 trades -54.24. **Ranging loses money in every configuration I ran** (see robustness).

### By coin (`baseline_by_symbol.csv`)
| Coin | Trades | P&L (USDT) | Win rate |
|---|---|---|---|
| BTCUSDT | 140 | -9.39 | 37.14% |
| ETHUSDT | 95 | +20.59 | 46.32% |

One coin (ETH) carries all of the profit.

### By year (`baseline_by_year.csv`; strategy vs buy-and-hold BTC within each calendar year)
| Year | Trades entered | P&L (USDT) | Win rate | Return | Sharpe | Max DD | BTC B&H return | BTC B&H Sharpe | BTC B&H max DD |
|---|---|---|---|---|---|---|---|---|---|
| 2018 | 24 | -23.62 | 20.83% | -11.81% | -2.989 | -12.71% | -72.33% | -1.127 | -81.18% |
| 2019 | 51 | +44.60 | 43.14% | +25.29% | 1.450 | -3.71% | +89.49% | 1.273 | -49.41% |
| 2020 | 62 | +22.57 | 53.23% | +8.75% | 1.099 | -5.22% | +301.67% | 2.255 | -53.60% |
| 2021 | 61 | -16.66 | 37.70% | -5.60% | -0.638 | -10.70% | +57.57% | 0.965 | -53.14% |
| **2022** | 37 | -15.69 | 35.14% | **-6.92%** | -1.088 | **-8.01%** | **-65.34%** | -1.343 | **-66.93%** |
| 2023 | 0 (halted) | 0 | n/a | 0.00% | 0.000 | 0.00% | +154.46% | 2.342 | -20.00% |
| 2024 | 0 (halted) | 0 | n/a | 0.00% | 0.000 | 0.00% | +111.81% | 1.680 | -26.15% |
| 2025 | 0 (halted) | 0 | n/a | 0.00% | 0.000 | 0.00% | -7.34% | 0.025 | -32.02% |
| 2026 | 0 (halted) | 0 | n/a | 0.00% | 0.000 | 0.00% | -46.42% | -1.082 | -55.57% |

**2022:** the brake mostly held. The strategies lost 6.92% while BTC lost 65.34%. The 15% drawdown
latch then fired on 2022-11-09, measured from the equity peak of $251.23 on 2021-02-21 (`sizing_check.txt`).
That was a slow bleed over 21 months, not one crash.

**One year carries the result:** 2019 gave +$44.60. With the latch off, removing 2019's trades turns
the total from -$21.19 into -$65.79. Removing the best 3 trades out of 435 turns it into -$57.10
(`attacks.json`: `latch_off_total_pnl_without_year`, `latch_off_total_pnl_without_best_3_trades`).

### Each year on its own, fresh $200 on 1 Jan, real brake on (`attacks_yearly_restart.csv`)
| Year | Trades | Return | Sharpe | Max DD | BTC B&H return | BTC B&H Sharpe | BTC B&H max DD |
|---|---|---|---|---|---|---|---|
| 2018 | 24 | -11.81% | -2.989 | -12.71% | -72.33% | -1.127 | -81.18% |
| 2019 | 52 | +25.58% | 1.464 | -3.71% | +89.49% | 1.273 | -49.41% |
| 2020 | 61 | +8.46% | 1.067 | -5.22% | +301.67% | 2.255 | -53.60% |
| 2021 | 60 | -4.47% | -0.494 | -10.70% | +57.57% | 0.965 | -53.14% |
| 2022 | 39 | -7.11% | -1.115 | -8.20% | -65.34% | -1.343 | -66.93% |
| 2023 | 58 | -5.91% | -0.707 | -13.67% | +154.46% | 2.342 | -20.00% |
| 2024 | 70 | -0.29% | -0.002 | -9.50% | +111.81% | 1.680 | -26.15% |
| 2025 | 35 | -0.18% | -0.002 | -3.59% | -7.34% | 0.025 | -32.02% |
| 2026 | 35 | -9.41% | -1.467 | -11.48% | -46.42% | -1.082 | -55.57% |

The strategies beat BTC's Sharpe in only 2 of 9 years: 2019 and 2022 (they lost less).
No yearly run hit the latch.

### By exit reason (`baseline_by_reason.csv`, `baseline_by_strategy_reason.csv`)
| Exit reason | Trades | P&L (USDT) | Win rate | Avg R |
|---|---|---|---|---|
| stop | 124 | -155.17 | 7.26% | -0.639 |
| target | 16 | +29.48 | 100.00% | +0.938 |
| time (3-day limit) | 95 | +136.89 | 74.74% | +0.776 |

All of the profit comes from the 3-day time exit. For calm, which has no target, the time exit makes
+113.47 on 43 trades and the stop loses -70.63 on 45 trades. The edge depends on `max_hold_bars = 18`,
a config value nobody has tested.

---

## 3. Robustness: each parameter moved -25% and +25% (`robustness.csv`)

Each module constant was monkeypatched in memory. No file was changed. Costs are base costs.
"Latch on" uses the real config. "Latch off" is the diagnostic copy.

| Parameter | Value | Latch on: trades | Return | Sharpe | Max DD | Halted at | Latch off: return | Sharpe | Max DD |
|---|---|---|---|---|---|---|---|---|---|
| baseline | as written | 235 | +5.60% | 0.119 | -15.75% | 2022-11-09 | -10.60% | -0.103 | -29.76% |
| calm.STOP_ATR | 1.5 | 209 | +6.87% | 0.144 | -15.55% | 2021-11-18 | -17.01% | -0.188 | -34.94% |
| calm.STOP_ATR | 2.5 | 227 | +6.25% | 0.140 | -15.02% | 2022-11-09 | -7.25% | -0.076 | -26.96% |
| calm.TRAIL_ATR | 2.25 | 259 | +9.24% | 0.169 | -15.69% | 2023-04-21 | -8.81% | -0.080 | -30.70% |
| calm.TRAIL_ATR | 3.75 | 203 | +3.51% | 0.088 | -14.91% | 2022-02-22 | -15.30% | -0.171 | -31.44% |
| nervous.TRAIL_ATR | 3.375 | 236 | +5.70% | 0.120 | -15.44% | 2022-11-09 | -10.85% | -0.107 | -29.77% |
| nervous.TRAIL_ATR | 5.625 | 235 | +6.21% | 0.128 | -15.32% | 2022-11-09 | -10.27% | -0.099 | -29.56% |
| nervous.STOP_WIDEN | 1.125 | 242 | +8.08% | 0.154 | -15.52% | 2022-11-09 | -9.00% | -0.078 | -29.96% |
| nervous.STOP_WIDEN | 1.875 | 230 | +6.70% | 0.135 | -15.72% | 2022-11-09 | -9.98% | -0.095 | -29.98% |
| **ranging.STOP_ATR** | **1.125** | **30** | **-16.15%** | **-1.131** | -16.15% | **2019-01-11** | -20.88% | -0.246 | -34.89% |
| ranging.STOP_ATR | 1.875 | 251 | +8.26% | 0.156 | -15.06% | 2023-04-19 | -7.44% | -0.061 | -28.33% |
| free_fall.TRAIL_ATR | 0.75 | 235 | +6.75% | 0.136 | -14.86% | 2022-11-09 | -9.94% | -0.094 | -29.28% |
| free_fall.TRAIL_ATR | 1.25 | 235 | +5.65% | 0.120 | -15.30% | 2022-11-09 | -10.98% | -0.108 | -29.72% |
| **calm.EMA_LEN** | **15** | **488** | **+35.04%** | **0.400** | -15.31% | 2026-10-08 | **+37.17%** | **0.418** | -15.30% |
| calm.EMA_LEN | 25 | 230 | +5.45% | 0.116 | -15.35% | 2023-06-26 | -3.60% | -0.009 | -23.61% |
| ranging.BAND_LEN | 15 | 261 | +8.74% | 0.163 | -15.29% | 2023-07-17 | -2.48% | 0.007 | -25.03% |
| **ranging.BAND_LEN** | **25** | **30** | **-16.22%** | **-1.125** | -16.22% | **2019-01-11** | -20.81% | -0.245 | -33.37% |
| ALL ATR multipliers | x0.75 | 32 | -15.86% | -1.070 | -15.86% | 2019-01-11 | -27.29% | -0.335 | -42.67% |
| ALL ATR multipliers | x1.25 | 228 | +2.60% | 0.076 | -16.09% | 2023-04-19 | -11.15% | -0.145 | -28.29% |

Note: `nervous.TRAIL_ATR` is computed once when the file is imported (`calm.TRAIL_ATR * STOP_WIDEN`),
so patching `calm.TRAIL_ATR` does not move it. It was varied separately.

What this shows:
- **No variant beats buy-and-hold BTC's Sharpe of 0.547.** The best is 0.418.
- **The results flip.** One -25% change (`ranging.STOP_ATR`, or `ranging.BAND_LEN` +25%, or all ATRs x0.75)
  turns +5.60% into about -16%, and the bot is switched off by January 2019 after 30 trades.
- **calm.EMA_LEN is a knife edge.** Changing 20 to 15 triples the Sharpe (0.119 to 0.400) and doubles
  the trade count. Changing 20 to 25 does nothing much. That is not a stable edge. If QUANT moves to 15
  because of this table, that is in-sample tuning and the exam must catch it.
- With the latch off, 18 of 19 rows have a negative return. The only positive one is `calm.EMA_LEN` 15 (+37.17%).
  `ranging.BAND_LEN` 15 has a negative return (-2.48%) but a Sharpe just above zero (0.007).
- When the latch is on, the halt date jumps around (Jan 2019 to Oct 2026) with small parameter
  changes. So any latch-on number depends mostly on the path, not on the strategy.

---

## 4. Attacks: what I checked and what I found

| Attack | Result | Source |
|---|---|---|
| Look-ahead, real data: cut the data on 2020-06-01, then check that trades closed before the cut are unchanged | Identical | `attacks.json` `truncation_test_real_data` |
| Look-ahead in entry sizing / brake equity | **BUG, confirmed** (see below) | `repro_mark_lookahead.txt` |
| P&L and fee arithmetic: each trade's pnl = qty·exit·(1-fee) - qty·entry·(1+fee) | Max error 0.0. Final equity = 200 + sum of pnl (off by -1.4e-13) | `attacks.json` |
| Stop fills above the bar's open or outside the bar's range | 0 | `attacks.json` |
| Target fills outside the bar | 0 | `attacks.json` |
| Same-bar entry and exit | 6 trades (5 stop, 1 target). The stop is assumed to hit first, which is the conservative choice | `attacks.json` |
| Gaps: worst trade in R | -0.997R. No stop cost more than 1.2R on these 2 coins | `attacks.json` |
| Sizing: risk taken vs 1% (half for nervous) of equity | Median ratio 1.0000, min 0.9933, max 1.0125. Position size: median 19.3%, max 70.9% of equity | `sizing_check.txt` |
| Brake bypass: wrapped `brake.check` and counted calls | 248 calls: 235 ok = 235 trades, 13 rejected (all "order value" below $6). No entry skipped the brake | `attacks.json` `brake_calls` |
| Entries in an effective free-fall or unknown regime | 0 | `attacks.json` |
| Entries while the *raw* label (coin or BTC) already said free fall, before the 3-bar confirmation | 8 trades, -$4.33 (2018: 2, 2019: 1, 2021: 3, 2022: 2) | `attacks.json` |
| Same-bar re-entry after a time exit (sell at the open, buy again at the same open) | 10 trades, +$5.29 | `reentry_check.txt` |
| Too few trades | 235 in total, but every strategy is under 100 (calm 88, nervous 73, ranging 74). Only 2 coins | `baseline_by_strategy.csv` |
| Daily-loss brake | Never triggered in 9 years (`daily_brakes` 0) | `baseline_summary.json` |

### CONFIRMED BUGS

1. **Look-ahead in entry sizing and in the brake check.** `fund/bot/backtest.py:152`
   (`equity_now = mark(t) if open_pos else cash`), with `mark()` at `fund/bot/backtest.py:103-111`.
   An entry fills at bar t's OPEN. `mark(t)` values the positions already open at bar t's CLOSE,
   which is 4 hours in the future. That future equity sets the new trade's size and goes into
   `brake.check()` as the account equity, so the drawdown and daily-loss checks also see the future.
   - **Reproduction** (`day3_repro_mark_lookahead.py` -> `repro_mark_lookahead.txt`): coin A is open
     and coin B enters at the open of bar 6. Only A's bar-6 close is changed:
     - A closes at 100: B qty 0.3031544187510158, no halt.
     - A closes at 98: B qty 0.30131469261678817. The entry size changed because of a price that
       came after the fill.
     - A crashes to 50 at the close: B is never entered, and the run HALTS at 2020-01-02 00:00, the
       *open* of bar 6, with "drawdown 15.21% >= limit 15%". The brake reacted to a crash before it happened.
   - **Impact on today's run:** small. I swapped in last-known prices in a copy built in memory
     (`day3_attacks.py`, key `no_lookahead_variant`). Return went from +5.60% to +5.53%, Sharpe from
     0.1189 to 0.1180. Trades (235) and the halt date did not change. On a 200-coin universe with
     violent bars, it can bring a halt forward or block entries using future information.
     The existing test `test_no_look_ahead_future_bars_dont_change_past` cannot catch this,
     because the bar-t close exists in both the cut and the full data.

No other engine, strategy or brake bug could be proven. Fees, fills, sizing, stop-first ordering, gap
fills, the free-fall block and the brake call path all checked out (table above).

### SUSPICIONS AND EXAM-DESIGN PROBLEMS (unproven as bugs, but they decide whether the exam means anything)

1. **The drawdown latch makes long backtests meaningless.** It fires once and blocks every later
   test window (here, the last 4 of 9 years). The exam must set a rule before it runs. My suggestion
   is a fresh account at the start of each test window, which is the same as an owner restart. Without
   that rule, the "worst drop" comparison flatters the strategy: sitting in cash has no drawdown.
2. **The drawdown can go past the 15% limit.** The latch only stops *new* entries, and it is checked
   at bar closes. Open trades keep running. Observed max drawdowns were -15.75% (base), -16.22%
   (`ranging.BAND_LEN` 25) and -16.09% (all ATRs x1.25). This is by design, but the owner reads "$170 = full stop".
3. **The 3-bar confirmation lets trades open in free fall.** There were 8 trades while the raw label
   already said free fall (-$4.33). This is a design choice, not a code bug.
4. **Survivorship.** BTC and ETH were chosen because they are today's biggest coins. The exam needs
   the point-in-time universe (top 200 by volume *on the day*). A builder, `fund/bot/universe.py`, landed
   during this session (commit `514da4a`). I have not reviewed it. It needs the 1d download, which is still running.
5. **The edge depends on `max_hold_bars = 18`.** All of the net profit comes from time exits.
   Nobody has stress-tested this value. It should go into the exam's ±25% check.
6. **Small favours in the buy-and-hold benchmark.** `buy_and_hold` charges one fee and no
   slippage or exit cost. This flatters BTC by about 0.15% to 0.25% over 9 years. It does not change any conclusion.
7. **The risk formula counts entry slippage twice.** `per_unit` at `backtest.py:154` applies
   `fee + cost` to an entry price that already includes slippage. This sizes trades slightly smaller,
   which is the safe direction. The effect is too small to matter.

---

## 5. Pass-bar preview (in-sample, 2 coins, NOT the exam)

| Bar | Result today |
|---|---|
| Sharpe above buy-and-hold BTC | No: 0.119 vs 0.547 (latch on), -0.103 (latch off). No robustness variant reaches 0.547 |
| Max drawdown below buy-and-hold | Yes: -15.75% vs -81.18% (latch off: -29.76%) |
| Brake held in 2022 | Mostly. 2022 was -6.92% vs BTC -65.34%. The latch fired 2022-11-09 |
| Double slippage | Worse: +2.97% and Sharpe 0.081 (latch on); -19.47% (latch off) |
| 100+ trades per strategy | No: 88 / 73 / 74 |

---

## Verdict

**NOT READY: (1) confirmed look-ahead bug at fund/bot/backtest.py:152 (sizing and brake use bar-t close at bar-t open), which must be fixed and covered by a test before the exam; (2) the exam has no rule for the drawdown latch, so after the first halt every later test window is empty (here 2023-2026); (3) the point-in-time universe is not ready (the builder in commit 514da4a has not been reviewed, and its 1d data is still downloading), and a BTC+ETH-only exam would be survivorship-biased. Separately, the in-sample preview already misses the Sharpe bar by a wide margin (0.119 vs 0.547), the ranging strategy loses in every variant, and results flip with ±25% parameter moves, so expect FAIL unless the strategies change. That decision belongs to QUANT and the lead, not SKEPTIC.**
