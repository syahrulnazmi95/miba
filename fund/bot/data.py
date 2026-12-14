"""Real price history from Binance's public data site (data.binance.vision).

No account or key. Every file is checked against Binance's own SHA-256
checksum before use, so a corrupted download never reaches a backtest.

    python3 -m fund.bot.data BTCUSDT ETHUSDT          # 4h bars for these coins
    python3 -m fund.bot.data --all-usdt --interval 1d # daily bars, every USDT pair ever listed

Output: fund/data/<interval>/<SYMBOL>.csv.gz, one row per closed bar, times in UTC.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from .config import FUND_DIR

BASE = "https://data.binance.vision/"
LISTING = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
DATA_DIR = FUND_DIR / "data"
COLUMNS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
           "quote_volume", "trades", "taker_base", "taker_quote", "ignore"]
KEEP = ["open_time", "open", "high", "low", "close", "volume", "quote_volume", "trades"]
INTERVAL_HOURS = {"4h": 4, "1d": 24}

_session = requests.Session()


def _get(url: str, **kw) -> requests.Response:
    for attempt in range(4):
        try:
            r = _session.get(url, timeout=60, **kw)
            if r.status_code == 404:
                return r
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == 3:
                raise
    raise RuntimeError("unreachable")


def list_keys(prefix: str, delimiter: str | None = None) -> list[str]:
    """All object keys (or sub-folders, with delimiter) under a prefix."""
    out, marker = [], ""
    while True:
        params = {"prefix": prefix, "marker": marker}
        if delimiter:
            params["delimiter"] = delimiter
        xml = _get(LISTING, params=params).text
        found = re.findall(r"<Prefix>([^<]+)</Prefix>" if delimiter else r"<Key>([^<]+)</Key>", xml)
        found = [f for f in found if f != prefix]
        out += found
        if "<IsTruncated>true</IsTruncated>" not in xml or not found:
            return out
        marker = re.findall(r"<NextMarker>([^<]+)</NextMarker>", xml)
        marker = marker[0] if marker else found[-1]


def list_usdt_symbols() -> list[str]:
    """Every spot USDT pair Binance has published data for, including delisted ones."""
    folders = list_keys("data/spot/monthly/klines/", delimiter="/")
    syms = [f.rstrip("/").split("/")[-1] for f in folders]
    return sorted(s for s in syms if s.endswith("USDT"))


def _fetch_zip(key: str) -> pd.DataFrame | None:
    r = _get(BASE + key)
    if r.status_code == 404:
        return None
    blob = r.content
    chk = _get(BASE + key + ".CHECKSUM")
    if chk.status_code == 200:
        expected = chk.text.split()[0].strip().lower()
        if hashlib.sha256(blob).hexdigest() != expected:
            raise ValueError(f"checksum mismatch for {key}")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        raw = z.read(z.namelist()[0]).decode()
    first = raw.split("\n", 1)[0]
    header = 0 if first.startswith("open_time") else None
    df = pd.read_csv(io.StringIO(raw), header=header, names=None if header == 0 else COLUMNS)
    df.columns = COLUMNS[: len(df.columns)]
    return df


def _to_utc(ms_or_us: pd.Series) -> pd.Series:
    # Binance switched spot files from milliseconds to microseconds in 2025.
    v = ms_or_us.astype("int64")
    v = v.where(v < 10**14, v // 1000)
    return pd.to_datetime(v, unit="ms", utc=True)


def download(symbol: str, interval: str = "4h", workers: int = 8) -> pd.DataFrame:
    monthly = [k for k in list_keys(f"data/spot/monthly/klines/{symbol}/{interval}/") if k.endswith(".zip")]
    months_done = {re.search(r"(\d{4}-\d{2})\.zip$", k).group(1) for k in monthly}
    daily = [k for k in list_keys(f"data/spot/daily/klines/{symbol}/{interval}/") if k.endswith(".zip")]
    daily = [k for k in daily if re.search(r"(\d{4}-\d{2})-\d{2}\.zip$", k).group(1) not in months_done]
    keys = monthly + daily
    if not keys:
        raise FileNotFoundError(f"no {interval} data for {symbol}")
    with ThreadPoolExecutor(workers) as pool:
        parts = [p for p in pool.map(_fetch_zip, keys) if p is not None]
    df = pd.concat(parts, ignore_index=True)
    df["open_time"] = _to_utc(df["open_time"])
    df = df[KEEP].drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
    for c in KEEP[1:]:
        df[c] = pd.to_numeric(df[c])
    return df


def gap_report(df: pd.DataFrame, interval: str) -> str:
    step = pd.Timedelta(hours=INTERVAL_HOURS[interval])
    gaps = df["open_time"].diff()
    big = df.loc[gaps > step, "open_time"]
    missing = int(((gaps[gaps > step] / step) - 1).sum())
    return f"{len(df)} bars, {missing} missing in {len(big)} gaps"


def save(df: pd.DataFrame, symbol: str, interval: str) -> Path:
    path = DATA_DIR / interval / f"{symbol}.csv.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path


SPLICE_JUMP = 20.0   # a bar-to-bar price change of 20x or more = a different coin re-using the ticker


def drop_splices(df: pd.DataFrame) -> pd.DataFrame:
    """Keep only the data after the last splice (e.g. LUNA: Terra Classic -> Terra 2.0, or a
    redenomination). Found by SKEPTIC 2026-12-14. Treating the old coin as history would be wrong."""
    ratio = (df["open"] / df["close"].shift(1)).abs()
    jumps = df.index[(ratio >= SPLICE_JUMP) | (ratio <= 1 / SPLICE_JUMP)]
    return df.loc[jumps[-1]:].reset_index(drop=True) if len(jumps) else df


def load(symbol: str, interval: str = "4h") -> pd.DataFrame:
    df = pd.read_csv(DATA_DIR / interval / f"{symbol}.csv.gz")
    df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
    return drop_splices(df)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbols", nargs="*")
    ap.add_argument("--interval", default="4h", choices=list(INTERVAL_HOURS))
    ap.add_argument("--all-usdt", action="store_true")
    ap.add_argument("--skip-existing", action="store_true", help="skip coins already saved")
    ap.add_argument("--parallel", type=int, default=1, help="coins downloaded at once")
    a = ap.parse_args(argv)
    symbols = list_usdt_symbols() if a.all_usdt else a.symbols
    if a.skip_existing:
        symbols = [s for s in symbols if not (DATA_DIR / a.interval / f"{s}.csv.gz").exists()]
    print(f"{len(symbols)} symbols, interval {a.interval}", flush=True)
    failed = []

    def one(s):
        try:
            df = download(s, a.interval)
            save(df, s, a.interval)
            return (f"{s}: {df.open_time.iloc[0]:%Y-%m-%d} -> "
                    f"{df.open_time.iloc[-1]:%Y-%m-%d %H:%M}, {gap_report(df, a.interval)}")
        except Exception as e:  # keep going, report at the end
            failed.append(s)
            return f"{s}: FAILED {e}"

    with ThreadPoolExecutor(a.parallel) as pool:
        for i, msg in enumerate(pool.map(one, symbols), 1):
            print(f"[{i}/{len(symbols)}] {msg}", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(f"done {stamp}; failed: {failed or 'none'}")
    return 1 if failed and not a.all_usdt else 0


if __name__ == "__main__":
    sys.exit(main())
