# Strategies changelog

## v1 - 2026-12-14 - created
- What: first version of the four regime strategies, following the contract in `__init__.py`.
  - `calm.py`: buy the pullback to the 20 EMA in an uptrend (close > 50 SMA > 200 SMA). Stop 2 ATR, trail 3 ATR, no target.
  - `ranging.py`: buy when RSI(14) turns up from below 30 while close is under the 20-bar middle band. Stop lower band - 1.5 ATR, target middle band, breakeven once the middle band is reached.
  - `nervous.py`: calm or ranging signal (calm wins if both), half risk, stop distance 1.5x the source's, trail 4.5 ATR.
  - `free_fall.py`: no entries; trails open stops to close - 1 ATR.
- Why: starting ideas from QUANT's brief, written before any test. No parameter was tuned; the exam and SKEPTIC decide what survives.

## 2026-12-14: fix 4 (owner: "apply 4")
- `ranging.ENABLED = False`: the ranging signal is off, in ranging.py and inside nervous.py (which reuses it). Reason: lost money in every SKEPTIC day-3 variant. In ranging markets the bot now waits. Nervous trades now come only from the calm signal, at half size.
