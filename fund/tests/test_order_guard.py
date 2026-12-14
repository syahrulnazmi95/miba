"""Tests for the Claude Code hook in .claude/hooks/order_guard.py."""
import json
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "order_guard.py"


def run_hook(payload: dict) -> int:
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                          capture_output=True, text=True).returncode


def bash(cmd):
    return run_hook({"tool_name": "Bash", "tool_input": {"command": cmd}})


def write(path, content, transcript=None):
    p = {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}
    if transcript:
        p["transcript_path"] = str(transcript)
    return run_hook(p)


def test_normal_commands_pass():
    assert bash("python3 -m pytest fund/tests -q") == 0
    assert bash("ls fund") == 0


def test_direct_order_command_blocked():
    assert bash("curl -X POST https://api.binance.com/api/v3/order?symbol=BTCUSDT") == 2
    assert bash("python -c 'client.create_order(symbol=\"BTCUSDT\")'") == 2
    assert bash("python -c 'client.withdraw(coin=\"USDT\")'") == 2
    assert bash("curl https://fapi.binance.com/fapi/v1/order") == 2


def test_order_code_only_in_broker():
    assert write("fund/bot/sneaky.py", "client.create_order(symbol='X')") == 2
    assert write("fund/bot/broker.py", "client.create_order(symbol='X')") == 0


def test_secrets_blocked():
    fake_key = "A1b2" * 16  # 64 chars, same shape as a Binance key
    assert write("fund/bot/settings.py", f"KEY = '{fake_key}'") == 2
    assert write("fund/bot/settings.py", "api_secret = 'abcdefghijklmnop123'") == 2
    assert bash(f"echo {fake_key}") == 2
    assert write("fund/bot/settings.py", "api_key = os.environ['BINANCE_API_KEY']") == 0


def test_live_mode_blocked_without_go_live(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"type": "user", "message": {"content": "switch to live please"}}) + "\n")
    assert write("fund/config.yaml", "mode: live\n", transcript=t) == 2


def test_live_mode_blocked_before_30_paper_days(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"type": "user", "message": {"content": "go live"}}) + "\n")
    # no paper_started.txt with 30+ days in this repo yet -> still blocked
    assert write("fund/config.yaml", "mode: live\n", transcript=t) == 2


def test_paper_mode_edit_passes():
    assert write("fund/config.yaml", "mode: paper\n") == 0
