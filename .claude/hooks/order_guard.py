#!/usr/bin/env python3
"""Claude Code PreToolUse hook: the fund's guard rail.

Blocks (exit code 2, reason shown to Claude):
  1. Shell commands that talk to exchange order / margin / futures / withdrawal
     endpoints directly. Orders only go out through fund/bot/gate.py, which runs the brake.
  2. Exchange order calls written into any file except fund/bot/broker.py
     (the one connector, which must call gate.require_approval).
  3. API keys or secrets written into files (they live in server env vars only).
  4. Switching config to `mode: live` unless the owner's last message is exactly
     "go live" AND 30+ days of paper trading are recorded.
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
PAPER_START = PROJECT / "fund" / "state" / "paper_started.txt"
PAPER_DAYS_REQUIRED = 30

ORDER_PATTERNS = re.compile(
    r"api/v3/order|/sapi/|/fapi/|/dapi/|/papi/|create_?order|new_?order|order_(market|limit)"
    r"|withdraw|futures_|margin_",
    re.IGNORECASE,
)
SECRET_PATTERNS = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z0-9]{64}(?![A-Za-z0-9])"                      # Binance-style key
    r"|(api[_-]?(key|secret)|bot[_-]?token|secret)\s*[:=]\s*['\"][^'\"\s$]{12,}['\"]"
    r"|\d{8,10}:[A-Za-z0-9_-]{35}",                                       # Telegram bot token
    re.IGNORECASE,
)
LIVE_PATTERN = re.compile(r"^\s*mode\s*:\s*['\"]?live", re.MULTILINE)
ORDER_FILE_ALLOWED = {"fund/bot/broker.py", ".claude/hooks/order_guard.py",
                      "fund/tests/test_order_guard.py"}


def block(reason: str) -> None:
    print(f"BLOCKED by fund guard: {reason}", file=sys.stderr)
    sys.exit(2)


def last_owner_message(transcript_path: str | None) -> str:
    if not transcript_path or not Path(transcript_path).exists():
        return ""
    last = ""
    for line in Path(transcript_path).read_text(errors="ignore").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("type") != "user":
            continue
        content = entry.get("message", {}).get("content")
        if isinstance(content, str):
            last = content
        elif isinstance(content, list):
            texts = [c.get("text", "") for c in content
                     if isinstance(c, dict) and c.get("type") == "text"]
            if texts and not any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
                last = "\n".join(texts)
    return last.strip()


def paper_days_done() -> int:
    try:
        start = datetime.fromisoformat(PAPER_START.read_text().strip())
    except (OSError, ValueError):
        return 0
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - start).days


def rel(path: str) -> str:
    try:
        return str(Path(path).resolve().relative_to(PROJECT))
    except ValueError:
        return path


def written_text(tool_input: dict) -> str:
    parts = [tool_input.get("content", ""), tool_input.get("new_string", ""),
             tool_input.get("new_source", "")]
    for e in tool_input.get("edits", []) or []:
        parts.append(e.get("new_string", ""))
    return "\n".join(p for p in parts if p)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError:
        return
    tool = data.get("tool_name", "")
    tin = data.get("tool_input", {}) or {}

    if tool == "Bash":
        cmd = tin.get("command", "")
        if ORDER_PATTERNS.search(cmd):
            block("direct exchange order/withdrawal/margin/futures commands are not allowed. "
                  "Orders go only through fund/bot/gate.py (brake first).")
        if SECRET_PATTERNS.search(cmd):
            block("this command contains what looks like an API key or token. Secrets never go in commands or chat.")
        return

    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = rel(tin.get("file_path", "") or tin.get("notebook_path", ""))
        text = written_text(tin)

        if SECRET_PATTERNS.search(text) and path != ".claude/hooks/order_guard.py":
            block(f"{path}: looks like an API key or token. Secrets live in server environment variables only.")

        if path not in ORDER_FILE_ALLOWED and ORDER_PATTERNS.search(text):
            block(f"{path}: exchange order calls belong only in fund/bot/broker.py behind the brake.")

        if path == "fund/config.yaml" and LIVE_PATTERN.search(text):
            owner = last_owner_message(data.get("transcript_path")).lower()
            days = paper_days_done()
            if owner != "go live":
                block("switching to live needs the owner's message to be exactly: go live")
            if days < PAPER_DAYS_REQUIRED:
                block(f"only {days} of {PAPER_DAYS_REQUIRED} paper-trading days done. Live is locked.")


if __name__ == "__main__":
    main()
