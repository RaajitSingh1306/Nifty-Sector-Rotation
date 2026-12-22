"""
data.py
-------
Fetch and cache daily close prices for 9 Nifty sector indices + Nifty 50 (^NSEI) benchmark.

Sectors: Auto, Bank, IT, Pharma, FMCG, Metal, Energy, Realty, MNC (9; Media dropped, no Yahoo history)
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

SECTORS: dict[str, str] = {
    "Auto": "^CNXAUTO",
    "Bank": "^NSEBANK",
    "IT": "^CNXIT",
    "Pharma": "^CNXPHARMA",
    "FMCG": "^CNXFMCG",
    "Metal": "^CNXMETAL",
    "Energy": "^CNXENERGY",
    "Realty": "^CNXREALTY",
    "MNC": "^CNXMNC",
}
BENCHMARK_COL = "Nifty50"
BENCHMARK_TICKER = "^NSEI"
ALL_TICKERS: dict[str, str] = {**SECTORS, BENCHMARK_COL: BENCHMARK_TICKER}

START_DATE = "2014-01-01"
CACHE_TTL_DAYS = 7
DATA_DIR = Path("data")
CACHE_PATH = DATA_DIR / "sector_prices.csv"


def _inclusive_end(end: str | None) -> str | None:
    """yfinance treats `end` as exclusive; add +1 day so the final session is included."""
    if end is None:
        return None
    next_day = datetime.strptime(end, "%Y-%m-%d") + timedelta(days=1)
    return next_day.strftime("%Y-%m-%d")


def _load_full_cache(
    start: str = START_DATE,
    end: str | None = None,
    cache: bool = True,
    ttl_days: int | None = None,
) -> pd.DataFrame:
    """Load validated sector + benchmark prices from disk cache or download via yfinance."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cached_df: pd.DataFrame | None = None

    if cache and CACHE_PATH.exists():
        age_days = (time.time() - CACHE_PATH.stat().st_mtime) / 86400.0
        cached = pd.read_csv(CACHE_PATH, index_col="Date", parse_dates=True)
        has_sectors = set(SECTORS) <= set(cached.columns) and (cached[list(SECTORS)].notna().sum() >= 1000).all()
        has_bench = BENCHMARK_COL in cached.columns and cached[BENCHMARK_COL].notna().sum() >= 1000
        if has_sectors and has_bench:
            cached_df = cached
            if ttl_days is None or age_days <= ttl_days:
                log.info("Loading cached sector + ^NSEI data from %s", CACHE_PATH)
                return cached

    log.info("Downloading Nifty sector indices + ^NSEI ...")
    frames: dict[str, pd.Series] = {}
    inclusive_end = _inclusive_end(end)

    for name, ticker in ALL_TICKERS.items():
        try:
            raw_df = yf.download(ticker, start=start, end=inclusive_end, auto_adjust=True, progress=False)
            if raw_df.empty:
                log.warning("%s (%s) — no data returned", name, ticker)
                continue
            if isinstance(raw_df.columns, pd.MultiIndex):
                raw_df.columns = raw_df.columns.get_level_values(0)
            frames[name] = raw_df["Close"].rename(name)
            log.info("  ok  %-8s  %d rows", name, len(raw_df))
        except Exception as exc:  # noqa: BLE001
            log.error("  err %s (%s) — %s", name, ticker, exc)

    if not frames:
        if cached_df is not None:
            log.warning("Download unavailable; falling back to existing cache %s", CACHE_PATH)
            return cached_df
        raise RuntimeError("Download failed and no valid cache available.")

    df = pd.concat(frames.values(), axis=1).dropna(how="all")
    df.index.name = "Date"
    incomplete_cols = [col for col in ALL_TICKERS if col in df.columns and df[col].notna().sum() < 1000]
    missing_cols = [name for name in ALL_TICKERS if name not in df.columns]
    if incomplete_cols or missing_cols:
        if cached_df is not None:
            log.warning("Incomplete download (thin=%s missing=%s); keeping existing cache.", incomplete_cols, missing_cols)
            return cached_df
        raise RuntimeError(f"Incomplete download, cache NOT written. thin={incomplete_cols} missing={missing_cols}")
    df.to_csv(CACHE_PATH)
    log.info("Saved %d rows x %d series -> %s", df.shape[0], df.shape[1], CACHE_PATH)
    return df


def fetch_sectors(
    start: str = START_DATE,
    end: str | None = None,
    cache: bool = True,
    ttl_days: int | None = None,
) -> pd.DataFrame:
    """Return daily close prices for all 9 Nifty sector indices."""
    df = _load_full_cache(start=start, end=end, cache=cache, ttl_days=ttl_days)
    return df[list(SECTORS)].copy()


def fetch_benchmark(
    start: str = START_DATE,
    end: str | None = None,
    cache: bool = True,
    ttl_days: int | None = None,
) -> pd.Series:
    """Return cached daily close prices for Nifty 50 (^NSEI)."""
    df = _load_full_cache(start=start, end=end, cache=cache, ttl_days=ttl_days)
    bench_series = df[BENCHMARK_COL].dropna().rename(BENCHMARK_COL)
    if start:
        bench_series = bench_series[bench_series.index >= pd.Timestamp(start)]
    if end:
        bench_series = bench_series[bench_series.index <= pd.Timestamp(end)]
    return bench_series


def monthly_log_returns(df: pd.DataFrame) -> pd.DataFrame:
    """Month-end log returns computed from daily close prices."""
    monthly = df.resample("ME").last()
    return np.log(monthly / monthly.shift(1)).dropna(how="all")


if __name__ == "__main__":
    df = fetch_sectors(cache=False)
    print("\nSector price preview:")
    print(df.tail(3).round(1))
    print(f"\nDate range : {df.index[0].date()} -> {df.index[-1].date()}")
    print(f"Sectors    : {df.columns.tolist()}")
