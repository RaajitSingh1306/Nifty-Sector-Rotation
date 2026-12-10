"""
run.py
------
Master pipeline entry point for P3: Nifty Sector Rotation.

Steps:
  1. Fetch 9 Nifty sector indices (cached after first run)
  2. Compute momentum features and monthly signals
  3. Generate rotation weights
  4. Run fixed-rule historical backtest vs Nifty 50 B&H
  5. Print current allocation and metrics, save plots and CSVs

Usage:
    python run.py
    python run.py --no-cache    # force fresh data download
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="P3 Nifty Sector Rotation — full pipeline"
    )
    parser.add_argument(
        "--no-cache", action="store_true",
        help="Force re-download of sector prices (ignore disk cache).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    Path("data").mkdir(exist_ok=True)
    Path("outputs").mkdir(exist_ok=True)

    log.info("=" * 58)
    log.info("  P3: Nifty Sector Rotation — Full Pipeline")
    log.info("=" * 58)

    # Step 1 — Data
    log.info("[1/4] Fetching sector data …")
    from data import fetch_sectors
    prices = fetch_sectors(cache=not args.no_cache)
    log.info("      %d days × %d sectors loaded", prices.shape[0], prices.shape[1])

    # Step 2 — Features
    log.info("[2/4] Computing momentum features …")
    from features import build_monthly_signals
    signals = build_monthly_signals(prices)
    log.info(
        "      %d monthly observations across %d sectors",
        len(signals), signals["sector"].nunique(),
    )

    # Step 3 — Strategy signals
    log.info("[3/4] Generating rotation signals …")
    from strategy import generate_signals, get_current_allocation, print_allocation
    weights = generate_signals(signals)
    alloc   = get_current_allocation(signals)
    print_allocation(alloc)

    # Step 4 — Backtest
    log.info("[4/4] Running fixed-rule historical backtest …")
    from backtest import run_backtest, print_metrics, plot_results, plot_sector_weights
    results = run_backtest(prices, weights)
    print_metrics(results)
    plot_results(results)
    plot_sector_weights(results)

    # Persist outputs
    signals.to_csv("data/monthly_signals.csv", index=False)
    weights.to_csv("data/monthly_weights.csv")

    # One summary per run: every README number must come from this file
    import json, hashlib, platform, sys, datetime
    import numpy as np, pandas as pd, yfinance
    import backtest as bt
    import strategy as st
    from features import MOMENTUM_WEIGHTS, MONTHLY_WINDOWS
    from data import SECTORS, START_DATE, CACHE_PATH

    eq = pd.DataFrame({
        "strat_equity": results["strat_equity"],
        "bench_equity": results["bench_equity"],
        "strat_return": results["strat_daily"],
        "bench_return": results["bench_daily"],
    })
    eq.to_csv("data/backtest_equity.csv")

    hi = signals[signals["vol_21d"] > st.VOL_THRESHOLD]
    two_way = float(results["monthly_turnover"])
    summary = {
        "run_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "command": " ".join(sys.argv),
        "env": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "yfinance": getattr(yfinance, "__version__", "unknown"),
        },
        "data": {
            "tickers": SECTORS,
            "benchmark": "^NSEI (price index, no dividends)",
            "requested_start": START_DATE,
            "first_price_date": str(prices.index.min().date()),
            "last_price_date": str(prices.index.max().date()),
            "n_days": int(prices.shape[0]),
            "prices_csv_sha256": hashlib.sha256(Path(CACHE_PATH).read_bytes()).hexdigest(),
        },
        "params": {
            "top_n": st.TOP_N,
            "vol_threshold": st.VOL_THRESHOLD,
            "momentum_weights": MOMENTUM_WEIGHTS,
            "momentum_windows_months": MONTHLY_WINDOWS,
            "transaction_cost_per_side": bt.TRANSACTION_COST,
            "risk_free_rate": bt.RISK_FREE_RATE,
            "trading_days": bt.TRADING_DAYS,
            "ffill_limit_days": 5,
            "execution": "signal at last trading day of month, held from next trading day; constant weights between rebalances (daily-rebalanced)",
            "randomness": "none (deterministic given data)",
        },
        "backtest": {
            "first_day": str(eq.index.min().date()),
            "last_day": str(eq.index.max().date()),
            "n_days": int(len(eq)),
            "last_signal_date": str(signals["date"].max().date()),
            "strategy": results["metrics_strat"],
            "benchmark": results["metrics_bench"],
            "monthly_turnover_two_way": two_way,
            "monthly_turnover_one_way": round(two_way / 2, 4),
        },
        "vol_gate": {
            "sector_months": int(len(signals)),
            "vol_nan": int(signals["vol_21d"].isna().sum()),
            "vol_above_threshold": int(len(hi)),
            "above_threshold_and_in_top_n": int((hi["rank"] <= st.TOP_N).sum()),
        },
    }
    with open("outputs/run_summary.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=2, default=str)
    log.info("Saved outputs/run_summary.json and data/backtest_equity.csv")

    log.info("=" * 58)
    log.info("Pipeline complete. Outputs:")
    log.info("  data/monthly_signals.csv      — sector momentum scores")
    log.info("  data/monthly_weights.csv      — rotation weights by month")
    log.info("  data/backtest_equity.csv      — daily equity curves")
    log.info("  outputs/backtest.png          — equity + drawdown + Sharpe")
    log.info("  outputs/sector_weights.png    — allocation history")
    log.info("=" * 58)


if __name__ == "__main__":
    main()