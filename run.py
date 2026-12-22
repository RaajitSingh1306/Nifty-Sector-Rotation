"""
run.py — Master pipeline entry point for Nifty Sector Rotation.

Usage:
    python run.py              # run offline backtest from cached sector_prices.csv, write outputs & update README.md
    python run.py --no-cache   # force fresh Yahoo Finance download
    python run.py --check      # fast offline check: verify outputs/run_summary.json & README.md sync
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import logging
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent
START_MARK = "<!-- RESULTS:START -->"
END_MARK = "<!-- RESULTS:END -->"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the Nifty Sector Rotation pipeline."""
    parser = argparse.ArgumentParser(description="Nifty Sector Rotation — full pipeline")
    parser.add_argument("--no-cache", action="store_true", help="Force re-download of sector + ^NSEI prices.")
    parser.add_argument("--check", action="store_true", help="Verify README.md matches saved outputs/run_summary.json.")
    return parser.parse_args(argv)


def render_results_block(summary: dict) -> str:
    """Render the README markdown block between RESULTS markers from a run summary."""
    backtest_data = summary["backtest"]
    strategy_metrics = backtest_data["strategy"]
    bench_metrics = backtest_data["benchmark"]
    vol_gate = summary["vol_gate"]
    data_meta = summary["data"]
    current_alloc = summary["current_allocation"]
    env = summary["env"]

    cagr_diff = round(strategy_metrics["CAGR"] - bench_metrics["CAGR"], 2)
    sharpe_diff = round(strategy_metrics["Sharpe"] - bench_metrics["Sharpe"], 2)
    dd_diff = round(strategy_metrics["Max_DD"] - bench_metrics["Max_DD"], 2)
    sortino_diff = round(strategy_metrics["Sortino"] - bench_metrics["Sortino"], 2)
    calmar_diff = round(strategy_metrics["Calmar"] - bench_metrics["Calmar"], 2)
    win_rate_diff = round(strategy_metrics["Win_Rate_Mth"] - bench_metrics["Win_Rate_Mth"], 1)
    total_return_diff = round(strategy_metrics["Total_Return"] - bench_metrics["Total_Return"], 1)

    alloc_str = ", ".join(f"{sector}: {weight:.4f}" for sector, weight in current_alloc["allocation"].items())

    lines = [
        f"### Backtest Performance Comparison ({backtest_data['first_day']} to {backtest_data['last_day']}, {strategy_metrics['Years']:.2f} yrs, $R_f = 6.5\\%$)",
        "",
        "| Metric | Cross-Sectional Momentum Strategy | Nifty 50 Buy & Hold Benchmark | Difference |",
        "|---|:---:|:---:|:---:|",
        f"| **CAGR** | **{strategy_metrics['CAGR']:.2f}%** | {bench_metrics['CAGR']:.2f}% | {cagr_diff:+.2f} pts / yr |",
        f"| **Annualized Sharpe ($R_f=6.5\\%$)** | {strategy_metrics['Sharpe']:.2f} | {bench_metrics['Sharpe']:.2f} | {sharpe_diff:+.2f} |",
        f"| **Sortino (full-sample downside)** | {strategy_metrics['Sortino']:.2f} | {bench_metrics['Sortino']:.2f} | {sortino_diff:+.2f} |",
        f"| **Max Drawdown** | {strategy_metrics['Max_DD']:.2f}% | {bench_metrics['Max_DD']:.2f}% | {dd_diff:+.2f} pts |",
        f"| **Calmar** | {strategy_metrics['Calmar']:.2f} | {bench_metrics['Calmar']:.2f} | {calmar_diff:+.2f} |",
        f"| **Monthly Win Rate (compounded)** | {strategy_metrics['Win_Rate_Mth']:.1f}% | {bench_metrics['Win_Rate_Mth']:.1f}% | {win_rate_diff:+.1f} pts |",
        f"| **Total Return** | {strategy_metrics['Total_Return']:.1f}% | {bench_metrics['Total_Return']:.1f}% | {total_return_diff:+.1f} pts |",
        f"| **Monthly Turnover** | {backtest_data['monthly_turnover_two_way']*100:.1f}% two-way ({backtest_data['monthly_turnover_one_way']*100:.1f}% one-way) | n/a | - |",
        "",
        "### Key Quantitative Findings",
        "",
        f"- Over `{backtest_data['first_day']}` to `{backtest_data['last_day']}` (`{backtest_data['n_days']}` trading sessions, `{strategy_metrics['Years']:.2f}` calendar years), the rotation strategy delivered **{strategy_metrics['CAGR']:.2f}% CAGR** vs **{bench_metrics['CAGR']:.2f}%** for Nifty 50 (`{cagr_diff:+.2f}` pts/yr), with Sharpe `{strategy_metrics['Sharpe']:.2f}` vs `{bench_metrics['Sharpe']:.2f}` and Sortino `{strategy_metrics['Sortino']:.2f}` vs `{bench_metrics['Sortino']:.2f}`, at the cost of deeper Max Drawdown (`{strategy_metrics['Max_DD']:.2f}%` vs `{bench_metrics['Max_DD']:.2f}%`).",
        f"- Latest completed month-end allocation (`{current_alloc['month']}`): `{alloc_str}`.",
        f"- The 45% 21-day volatility gate flagged `{vol_gate['vol_above_threshold']}` of `{vol_gate['sector_months']}` sector-months (`{vol_gate['above_threshold_and_in_top_n']}` in top-3).",
        f"- Provenance: generated from `outputs/run_summary.json` (`{summary['run_utc']}`, Python `{env['python']}`, pandas `{env['pandas']}`, numpy `{env['numpy']}`, cached 9 sectors + `^NSEI` `{data_meta['first_price_date']}` to `{data_meta['last_price_date']}`, SHA-256 `{data_meta['prices_csv_sha256'][:12]}`).",
        "",
        "### Claim Table",
        "",
        "| Claim | Evidence file | Caveat |",
        "|---|---|---|",
        f"| Cross-sectional 9-sector rotation achieves {strategy_metrics['CAGR']:.2f}% CAGR vs {bench_metrics['CAGR']:.2f}% Nifty 50 B&H ({backtest_data['first_day']} to {backtest_data['last_day']}) | `outputs/run_summary.json`, `data/backtest_equity.csv` | Deeper Max DD ({strategy_metrics['Max_DD']:.2f}% vs {bench_metrics['Max_DD']:.2f}%); price indices exclude dividends; single fixed rule |",
        f"| Metrics follow `Finance_KPI` reference formulas (calendar-year CAGR, full-sample Sortino {strategy_metrics['Sortino']:.2f}, compounded monthly win rate {strategy_metrics['Win_Rate_Mth']:.1f}%) | `backtest.py`, `tests/test_rotation.py` | Daily-rebalanced target weights between month-end signals; 10 bps one-way turnover cost |",
        "| Offline cached `^NSEI` + tracked `current_allocation` prevent fresh-clone HTTP 503 on `/signals/current` | `data/sector_prices.csv`, `outputs/run_summary.json`, `api.py` | Final unfinished calendar month dropped until month-end close |",
    ]
    return "\n".join(lines) + "\n"


def sync_readme(summary: dict, check_only: bool = False) -> int:
    """Update or verify the RESULTS block in README.md against `summary`."""
    readme_path = ROOT / "README.md"
    readme_text = readme_path.read_text(encoding="utf-8")
    if START_MARK not in readme_text or END_MARK not in readme_text:
        print("FAIL: README.md missing RESULTS markers.")
        return 1
    block = render_results_block(summary)
    head, rest = readme_text.split(START_MARK, 1)
    tail = rest.split(END_MARK, 1)[1]
    expected = head + START_MARK + "\n" + block + END_MARK + tail
    if check_only:
        if readme_text != expected:
            print("FAIL: README.md out of sync with outputs/run_summary.json. Run `python run.py`.")
            return 1
        print("PASS: Nifty Sector Rotation README.md matches outputs/run_summary.json.")
        return 0
    readme_path.write_text(expected, encoding="utf-8", newline="\n")
    return 0


def main(argv: list[str] | None = None) -> None:
    """Run the end-to-end sector rotation pipeline or validate README sync."""
    args = parse_args(argv)
    summary_path = ROOT / "outputs" / "run_summary.json"

    if args.check:
        if not summary_path.exists():
            print("FAIL: outputs/run_summary.json missing.")
            sys.exit(1)
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        if "current_allocation" not in summary:
            print("FAIL: current_allocation missing from outputs/run_summary.json.")
            sys.exit(1)
        sys.exit(sync_readme(summary, check_only=True))

    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "outputs").mkdir(exist_ok=True)

    from data import CACHE_PATH, SECTORS, START_DATE, fetch_benchmark, fetch_sectors
    from features import MOMENTUM_WEIGHTS, MONTHLY_WINDOWS, build_monthly_signals
    import strategy as strategy_mod
    import backtest as backtest_mod

    prices = fetch_sectors(cache=not args.no_cache)
    bench = fetch_benchmark(cache=not args.no_cache)
    signals = build_monthly_signals(prices)
    weights = strategy_mod.generate_signals(signals)
    alloc = strategy_mod.get_current_allocation(signals)
    strategy_mod.print_allocation(alloc)

    results = backtest_mod.run_backtest(prices, weights, bench_prices=bench)
    backtest_mod.print_metrics(results)
    backtest_mod.plot_results(results, str(ROOT / "outputs" / "backtest.png"))
    backtest_mod.plot_sector_weights(results, str(ROOT / "outputs" / "sector_weights.png"))

    signals.to_csv(ROOT / "data" / "monthly_signals.csv", index=False)
    weights.to_csv(ROOT / "data" / "monthly_weights.csv")

    equity_df = pd.DataFrame(
        {
            "strat_equity": results["strat_equity"],
            "bench_equity": results["bench_equity"],
            "strat_return": results["strat_daily"],
            "bench_return": results["bench_daily"],
        }
    )
    equity_df.to_csv(ROOT / "data" / "backtest_equity.csv")

    high_vol_signals = signals[signals["vol_21d"] > strategy_mod.VOL_THRESHOLD]
    two_way = float(results["monthly_turnover"])
    latest_weights = {sector: float(weight) for sector, weight in weights.iloc[-1].to_dict().items() if weight > 0}

    summary = {
        "run_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "command": "python run.py",
        "env": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "yfinance": getattr(yfinance, "__version__", "unknown"),
        },
        "data": {
            "tickers": SECTORS,
            "benchmark": "^NSEI (cached in data/sector_prices.csv; price index, no dividends)",
            "requested_start": START_DATE,
            "first_price_date": str(prices.index.min().date()),
            "last_price_date": str(prices.index.max().date()),
            "n_days": int(prices.shape[0]),
            "prices_csv_sha256": hashlib.sha256((ROOT / CACHE_PATH).read_bytes()).hexdigest(),
        },
        "params": {
            "top_n": strategy_mod.TOP_N,
            "vol_threshold": strategy_mod.VOL_THRESHOLD,
            "equal_weight": strategy_mod.EQUAL_WEIGHT,
            "momentum_weights": MOMENTUM_WEIGHTS,
            "momentum_windows_months": MONTHLY_WINDOWS,
            "transaction_cost_per_side": backtest_mod.TRANSACTION_COST,
            "risk_free_rate": backtest_mod.RISK_FREE_RATE,
            "trading_days": backtest_mod.TRADING_DAYS,
            "ffill_limit_days": 5,
            "execution": "signal at last trading day of month, held from next trading day; constant weights between rebalances (daily-rebalanced)",
            "randomness": "none (deterministic given data)",
        },
        "current_allocation": {
            "month": str(weights.index[-1].date()),
            "allocation": latest_weights,
            "selected": alloc["selected"],
            "excluded_high_vol": alloc["excluded_high_vol"],
        },
        "backtest": {
            "first_day": str(equity_df.index.min().date()),
            "last_day": str(equity_df.index.max().date()),
            "n_days": int(len(equity_df)),
            "last_signal_date": str(signals["date"].max().date()),
            "strategy": results["metrics_strat"],
            "benchmark": results["metrics_bench"],
            "monthly_turnover_two_way": two_way,
            "monthly_turnover_one_way": round(two_way / 2, 4),
        },
        "vol_gate": {
            "sector_months": int(len(signals)),
            "vol_nan": int(signals["vol_21d"].isna().sum()),
            "vol_above_threshold": int(len(high_vol_signals)),
            "above_threshold_and_in_top_n": int((high_vol_signals["rank"] <= strategy_mod.TOP_N).sum()),
        },
    }
    summary_path.write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8", newline="\n")
    sync_readme(summary, check_only=False)
    log.info("Saved outputs/run_summary.json and synced README.md")


if __name__ == "__main__":
    main()
