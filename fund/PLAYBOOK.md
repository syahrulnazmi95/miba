# My One-Person Crypto Fund: Playbook

Status: **v2 trend-hold passed the exam (SKEPTIC: passes, with caveats). PAPER mode (v2) LIVE ON SERVER since 2026-12-15 (DigitalOcean Singapore). 30-day paper clock running. No real money.**

| Part | Where | Status |
|---|---|---|
| Config (your answers) | `fund/config.yaml` | done |
| Team (7 agents) | `.claude/agents/` | done |
| Emergency brake | `fund/bot/brake.py`, `fund/bot/gate.py` | done, 23 tests |
| Brake guard hook | `.claude/hooks/order_guard.py` | done, 7 tests |
| Owner restart | `python3 -m fund.bot.restart` | done |
| Price data (real, checked) | `fund/bot/data.py` | done |
| Regime detector | `fund/bot/regime.py` | done, fix 1 awaiting you |
| Backtest engine | `fund/bot/backtest.py` | done, audited by SKEPTIC |
| Strategies | `fund/strategies/` | v1 (ranging off, fix 4) |
| Exam results | `fund/reports/exam_2026-12-14.md` | FAIL: return/risk 0.44 vs BTC 0.82 |
| Trade refusal on failed exam | `fund/bot/gate.py` | done |
| v2 trend-hold exam | `fund/reports/exam_2026-12-15_v2.md` (re-run, stablecoin fix) | PASS, 1.01 vs BTC 0.82; worst drop -18% vs -77% |
| SKEPTIC on v2 | `fund/reports/skeptic_v2_2026-12-14.md` | passes, with caveats |
| Paper broker | `fund/bot/paper.py` | ON (owner: "start paper", 2026-12-14) |
| Watch-only bot + Telegram + reports | `fund/bot/watch.py`, `report.py`, `feed.py` | done, tested on live data |
| Server setup guide | `fund/DEPLOY.md` | done |
| Paper trading starts | | Day 7 |

## Team map
You talk only to the lead (Claude). The lead hands work out like this:
SCOUT (what to look at) -> REGIME (what the market is doing) -> QUANT (the rules) ->
SKEPTIC (tries to break them) -> RISK (the brake) -> ENGINEER (builds it) -> AUDITOR (writes it all down)

## How the brake protects you
1. Every order passes `brake.check()`. The code checks drawdown, today's loss, risk per trade, the stop, fresh data and the trade limits.
2. Only `gate.submit()` can hand an order to the broker, and the broker refuses anything without a passed check.
3. A Claude Code hook blocks any attempt to place orders some other way, blocks secrets in files, and locks `mode: live` until you type "go live" after 30 paper days.
4. Down 15% from peak sets a HALTED latch. Only you clear it, by typing RESTART on the server.

## Run the safety tests yourself
    python3 -m pytest fund/tests -q
