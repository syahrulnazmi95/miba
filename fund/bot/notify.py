"""Telegram alerts. Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from the server's
environment (never from code or git). Without them, messages are printed instead."""
from __future__ import annotations

import os

import requests


class Telegram:
    def __init__(self, token: str | None = None, chat_id: str | None = None):
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID")

    def send(self, text: str) -> None:
        if not (self.token and self.chat_id):
            print(f"[telegram not configured] {text}", flush=True)
            return
        try:
            requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                          json={"chat_id": self.chat_id, "text": text[:4000]}, timeout=20)
        except requests.RequestException as e:      # an alert failing must never stop the bot
            print(f"[telegram failed: {e.__class__.__name__}] {text}", flush=True)


class Memory:
    """For tests: keeps messages in a list."""
    def __init__(self):
        self.messages: list[str] = []

    def send(self, text: str) -> None:
        self.messages.append(text)
