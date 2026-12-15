"""Live market data from Binance's public market-data API (no account, no key).

Default host: data-api.binance.vision, Binance's official market-data-only endpoint.
Override with the BINANCE_DATA_URL environment variable if needed.
Only CLOSED bars are returned: the bar still forming is dropped.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd
import requests

BASE = os.environ.get("BINANCE_DATA_URL", "https://data-api.binance.vision")
_session = requests.Session()


def _get(path: str, **params):
    for attempt in range(4):
        try:
            r = _session.get(BASE + path, params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == 3:
                raise


def klines(symbol: str, interval: str = "4h", bars: int = 1500, now: datetime | None = None) -> pd.DataFrame:
    """The last `bars` CLOSED bars, same columns as fund.bot.data.load()."""
    now = now or datetime.now(timezone.utc)
    rows, end = [], None
    while len(rows) < bars:
        params = {"symbol": symbol, "interval": interval, "limit": min(1000, bars - len(rows) + 1)}
        if end is not None:
            params["endTime"] = end
        page = _get("/api/v3/klines", **params)
        if not page:
            break
        rows = page + rows
        end = page[0][0] - 1
        if len(page) < params["limit"]:
            break
    df = pd.DataFrame([r[:9] for r in rows], columns=["open_time", "open", "high", "low", "close",
                                                       "volume", "close_time", "quote_volume", "trades"])
    df = df.drop_duplicates("open_time")
    df = df[df["close_time"] < now.timestamp() * 1000]             # closed bars only
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    for c in ["open", "high", "low", "close", "volume", "quote_volume"]:
        df[c] = pd.to_numeric(df[c])
    return df.drop(columns="close_time").tail(bars).reset_index(drop=True)


def usdt_symbols() -> list[str]:
    info = _get("/api/v3/exchangeInfo")
    return sorted(s["symbol"] for s in info["symbols"]
                  if s["quoteAsset"] == "USDT" and s["status"] == "TRADING" and s.get("isSpotTradingAllowed", True))


def daily_tables(symbols: list[str], days: int = 130, workers: int = 8) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Wide tables of daily USDT volume and daily close, the shapes fund.bot.universe.build() expects."""
    def one(sym):
        df = klines(sym, "1d", bars=days)
        idx = df["open_time"].dt.normalize()
        return sym, (pd.Series(df["quote_volume"].to_numpy(), index=idx), pd.Series(df["close"].to_numpy(), index=idx))
    with ThreadPoolExecutor(workers) as pool:
        got = dict(pool.map(one, symbols))
    vol = pd.DataFrame({s: v[0] for s, v in got.items()}).sort_index()
    close = pd.DataFrame({s: v[1] for s, v in got.items()}).sort_index()
    return vol, close


def price(symbol: str) -> float:
    """Latest traded price right now."""
    return float(_get("/api/v3/ticker/price", symbol=symbol)["price"])
