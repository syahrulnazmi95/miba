"""The tradable universe, measured on each day (no hindsight). Used by SCOUT and the exam.

For every date D, a coin is in the universe if, using only days BEFORE D:
  - it has traded on Binance spot for at least `min_listing_days` days (config: 90)
  - its average daily USDT volume over the last 30 days is at least min_daily_volume_usdt ($5M)
  - it ranks in the top `top_n` (200) by that 30-day average volume
  - it is not a stablecoin (by name, or by price stuck near $1 for 30 days), leveraged token
    (BTCUP/BTCDOWN...), wrapped coin, fiat pair or tokenized stock

Coins that were later delisted are included while they were trading, so the
backtest suffers the same losers the real fund would have.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .data import DATA_DIR

STABLE_OR_FIAT = {
    "USDC", "BUSD", "TUSD", "USDP", "PAX", "DAI", "FDUSD", "USDS", "USDSB", "SUSD", "PYUSD",
    "AEUR", "EURI", "EUR", "GBP", "AUD", "USDE", "XUSD", "RLUSD", "BFUSD", "USD1", "UST",
    "IDRT", "BKRW", "TRY", "BRL", "RUB", "UAH", "NGN", "ZAR", "BIDR", "VAI", "PAXG", "XAUT", "USTC",
}
WRAPPED = {"WBTC", "WBETH", "WETH", "BETH", "BNSOL", "STETH", "WSTETH"}
# Tokenized stocks / stock funds (owner wants crypto only). Found in the 2025-26 lists.
STOCK_TOKENS = {"CRCLB", "GOOGLB", "INTCB", "MSTRB", "NBISB", "NVDAB", "QQQB", "SKHYB", "SNDKB",
                "SNXXB", "SOXLB", "SOXSB", "SPCXB", "TQQQB", "TSLAB", "KORUB", "MUB"}
RULES_VERSION = 2          # bump when the rules change, so a cached daily list is rebuilt
TOP_N, VOLUME_DAYS, MIN_LISTING_DAYS = 200, 30, 90
# Any coin whose price stayed within 3% for 30 days around $1 is treated as a stablecoin,
# so new ones (e.g. "U", listed 2026) are caught without a name list. Found 2026-12-15.
STABLE_BAND, STABLE_DAYS, STABLE_NEAR = 1.03, 30, (0.9, 1.1)


def is_excluded(symbol: str, all_bases: set[str]) -> bool:
    base = symbol[:-4] if symbol.endswith("USDT") else symbol
    if base in STABLE_OR_FIAT or base in WRAPPED or base in STOCK_TOKENS:
        return True
    for suffix in ("UP", "DOWN", "BULL", "BEAR"):        # leveraged tokens, e.g. BTCUP, ETHBEAR
        if base.endswith(suffix) and base[: -len(suffix)] in all_bases:
            return True
    return False


def daily_volumes(data_dir: Path = DATA_DIR / "1d", field: str = "quote_volume") -> pd.DataFrame:
    """Wide table: rows = dates (UTC), columns = symbols, values = daily USDT volume (or `field`)."""
    cols = {}
    for f in sorted(data_dir.glob("*USDT.csv.gz")):
        df = pd.read_csv(f, usecols=["open_time", field])
        idx = pd.to_datetime(df["open_time"], utc=True).dt.normalize()
        cols[f.name.removesuffix(".csv.gz")] = pd.Series(df[field].to_numpy(), index=idx)
    return pd.DataFrame(cols).sort_index()


def daily_closes(data_dir: Path = DATA_DIR / "1d") -> pd.DataFrame:
    return daily_volumes(data_dir, field="close")


def stable_like(closes: pd.DataFrame) -> pd.DataFrame:
    """True where, over the STABLE_DAYS days BEFORE that date, the price stayed in a 3% band near $1."""
    hi = closes.rolling(STABLE_DAYS, min_periods=STABLE_DAYS).max().shift(1)
    lo = closes.rolling(STABLE_DAYS, min_periods=STABLE_DAYS).min().shift(1)
    med = closes.rolling(STABLE_DAYS, min_periods=STABLE_DAYS).median().shift(1)
    near = (med >= STABLE_NEAR[0]) & (med <= STABLE_NEAR[1])
    return (hi / lo < STABLE_BAND) & near


def build(vol: pd.DataFrame, cfg: dict, top_n: int = TOP_N, closes: pd.DataFrame | None = None) -> dict:
    """{date -> set(symbols)} using only data from days before each date."""
    bases = {s[:-4] for s in vol.columns}
    keep = [s for s in vol.columns if not is_excluded(s, bases)]
    vol = vol[keep]
    if closes is not None:
        stable = stable_like(closes.reindex(index=vol.index, columns=keep))
        vol = vol.mask(stable.fillna(False))
    age = vol.notna().cumsum().shift(1)                                  # days traded before D
    avg = vol.rolling(VOLUME_DAYS, min_periods=VOLUME_DAYS).mean().shift(1)
    min_vol = cfg["universe"]["min_daily_volume_usdt"]
    eligible = avg.where((age >= MIN_LISTING_DAYS) & (avg >= min_vol))
    ranks = eligible.rank(axis=1, ascending=False, method="first")
    top = ranks <= top_n
    return {d.date(): set(row.index[row]) for d, row in top.iterrows()}


def summary(universe: dict) -> pd.Series:
    return pd.Series({d: len(s) for d, s in universe.items()}).sort_index()
