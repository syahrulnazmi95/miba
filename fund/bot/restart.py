"""Owner-only restart after the drawdown brake.

Run on the server:   python3 -m fund.bot.restart
You must type RESTART. This clears the HALTED latch and resets the peak
equity to today's equity, so the 15% limit is measured from here.
"""
import json
import sys
from datetime import datetime, timezone

from .brake import HALT_FILE
from .config import STATE_DIR

ACCOUNT_STATE = STATE_DIR / "account.json"


def main() -> int:
    if not HALT_FILE.exists():
        print("The bot is not halted. Nothing to do.")
        return 0
    print("Halt reason:", HALT_FILE.read_text().strip())
    if not sys.stdin.isatty():
        print("Refusing: restart must be typed by a person at a terminal.")
        return 1
    if input("Type RESTART to clear the brake and reset peak equity: ").strip() != "RESTART":
        print("Cancelled. The bot stays halted.")
        return 1
    if ACCOUNT_STATE.exists():
        state = json.loads(ACCOUNT_STATE.read_text())
        state["peak_equity"] = state.get("equity", state.get("peak_equity"))
        state["restarted_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ACCOUNT_STATE.write_text(json.dumps(state, indent=2))
    HALT_FILE.unlink()
    print("Brake cleared. Start the bot again with: sudo systemctl start fund-bot")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
