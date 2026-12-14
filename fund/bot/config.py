"""Loads fund/config.yaml. Every setting the bot uses comes from there."""
from pathlib import Path

import yaml

FUND_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = FUND_DIR / "config.yaml"
STATE_DIR = FUND_DIR / "state"


def load_config(path: Path = CONFIG_PATH) -> dict:
    with open(path) as f:
        cfg = yaml.safe_load(f)
    if cfg.get("mode") not in ("paper", "live"):
        raise ValueError(f"config mode must be 'paper' or 'live', got {cfg.get('mode')!r}")
    return cfg
