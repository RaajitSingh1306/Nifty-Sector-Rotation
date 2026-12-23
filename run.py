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
    ew_metrics = backtest_data["equal_weight_9"]
    nogate_metrics = backtest_data["no_vol_gate"]
    ci_bench = backtest_data["sharpe_diff_ci_vs_bench"]
    ci_ew = backtest_data["sharpe_diff_ci_vs_ew9"]
    vol_gate = summary["vol_gate"]
    data_meta = summary["data"]
    current_alloc = summary["current_allocation"]
    env = summary["env"]

    cagr_diff = round(strategy_metrics["CAGR"] - bench_metrics["CAGR"], 2)
    sharpe_diff = round(strategy_metrics["Sharpe"] - bench_metrics["Sharpe"], 2)
    cagr_vs_ew = round(strategy_metrics["CAGR"] - ew_metrics["CAGR"], 2)
    sharpe_vs_ew = round(strategy_metrics["Sharpe"] - ew_metrics["Sharpe"], 2)

    alloc_str = ", ".join(f"{sector}: {weight:.4f}" for sector, weight in current_alloc["allocation"].items())

    lines = [
        f"### Backtest Performance Comparison ({backtest_data['first_day']} to {backtest_data['last_day']}, {strategy_metrics['Years']:.2f} yrs, $R_f = 6.5\\%$)",
        "",
        "| Metric | Momentum + Vol Gate | All 9 Equal Weight | Momentum (No Gate) | Nifty 50 B&H |",
        "|---|:---:|:---:|:---:|:---:|",
        f"| **CAGR** | **{strategy_metrics['CAGR']:.2f}%** | {ew_metrics['CAGR']:.2f}% | {nogate_metrics['CAGR']:.2f}% | {bench_metrics['CAGR']:.2f}% |",
        f"| **Annualized Sharpe ($R_f=6.5\\%$)** | {strategy_metrics['Sharpe']:.2f} | {ew_metrics['Sharpe']:.2f} | {nogate_metrics['Sharpe']:.2f} | {bench_metrics['Sharpe']:.2f} |",
        f"| **Sortino (full-sample downside)** | {strategy_metrics['Sortino']:.2f} | {ew_metrics['Sortino']:.2f} | {nogate_metrics['Sortino']:.2f} | {bench_metrics['Sortino']:.2f} |",
        f"| **Max Drawdown** | {strategy_metrics['Max_DD']:.2f}% | {ew_metrics['Max_DD']:.2f}% | {nogate_metrics['Max_DD']:.2f}% | {bench_metrics['Max_DD']:.2f}% |",
        f"| **Calmar** | {strategy_metrics['Calmar']:.2f} | {ew_metrics['Calmar']:.2f} | {nogate_metrics['Calmar']:.2f} | {bench_metrics['Calmar']:.2f} |",
        f"| **Monthly Win Rate (compounded)** | {strategy_metrics['Win_Rate_Mth']:.1f}% | {ew_metrics['Win_Rate_Mth']:.1f}% | {nogate_metrics['Win_Rate_Mth']:.1f}% | {bench_metrics['Win_Rate_Mth']:.1f}% |",
        f"| **Total Return** | {strategy_metrics['Total_Return']:.1f}% | {ew_metrics['Total_Return']:.1f}% | {nogate_metrics['Total_Return']:.1f}% | {bench_metrics['Total_Return']:.1f}% |",
        f"| **Monthly Turnover** | {backtest_data['monthly_turnover_two_way']*100:.1f}% two-way ({backtest_data['monthly_turnover_one_way']*100:.1f}% one-way) | n/a | n/a | n/a |",
        "",
        "### Key Quantitative Findings",
        "",
        f"- **Null result vs. equal weight and Nifty 50:** Plain equal-weight across all 9 sectors delivered **{ew_metrics['CAGR']:.2f}% CAGR** (Sharpe `{ew_metrics['Sharpe']:.2f}`, Max DD `{ew_metrics['Max_DD']:.2f}%`), beating the momentum + vol-gate strategy (**{strategy_metrics['CAGR']:.2f}% CAGR**, Sharpe `{strategy_metrics['Sharpe']:.2f}`, Max DD `{strategy_metrics['Max_DD']:.2f}%`; delta `{cagr_vs_ew:+.2f}` pts/yr, Sharpe `{sharpe_vs_ew:+.2f}`, 95% block-bootstrap CI `[{ci_ew[0]:.2f}, {ci_ew[1]:.2f}]`).",
        f"- **Volatility gate ablation:** Removing the 45% 21-day volatility gate improved CAGR from **{strategy_metrics['CAGR']:.2f}%** to **{nogate_metrics['CAGR']:.2f}%** (Sharpe `{nogate_metrics['Sharpe']:.2f}`, Max DD `{nogate_metrics['Max_DD']:.2f}%`).",
        f"- **Vs. Nifty 50 B&H:** The strategy beat Nifty 50 (`{bench_metrics['CAGR']:.2f}%` CAGR, Sharpe `{bench_metrics['Sharpe']:.2f}`) by `{cagr_diff:+.2f}` pts/yr, but the Sharpe difference (`{sharpe_diff:+.2f}`) is **not statistically significant** (95% circular block-bootstrap CI `[{ci_bench[0]:.2f}, {ci_bench[1]:.2f}]`). The edge over Nifty 50 comes from broad sector exposure, not momentum or the volatility gate.",
        f"- Latest completed month-end allocation (`{current_alloc['month']}`): `{alloc_str}`.",
        f"- The 45% 21-day volatility gate flagged `{vol_gate['vol_above_threshold']}` of `{vol_gate['sector_months']}` sector-months (`{vol_gate['above_threshold_and_in_top_n']}` in top-3).",
        f"- Provenance: generated from `outputs/run_summary.json` (`{summary['run_utc']}`, Python `{env['python']}`, pandas `{env['pandas']}`, numpy `{env['numpy']}`, cached 9 sectors + `^NSEI` `{data_meta['first_price_date']}` to `{data_meta['last_price_date']}`, SHA-256 `{data_meta['prices_csv_sha256'][:12]}`).",
        "",
        "### Claim Table",
        "",
        "| Claim | Evidence file | Caveat |",
        "|---|---|---|",
        f"| Plain equal-weight all-9 sectors ({ew_metrics['CAGR']:.2f}% CAGR, Sharpe {ew_metrics['Sharpe']:.2f}, Max DD {ew_metrics['Max_DD']:.2f}%) beats the momentum + vol-gate strategy ({strategy_metrics['CAGR']:.2f}% CAGR, Sharpe {strategy_metrics['Sharpe']:.2f}, Max DD {strategy_metrics['Max_DD']:.2f}%) | `outputs/run_summary.json`, `backtest.py` | Price indices exclude dividends; single fixed rule |",
        f"| Sharpe difference vs Nifty 50 ({sharpe_diff:+.2f}) has 95% block-bootstrap CI [{ci_bench[0]:.2f}, {ci_bench[1]:.2f}] (includes 0) | `outputs/run_summary.json`, `backtest.py` | 2,000 circular block resamples (block length 20 sessions) |",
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

    results = backtest_mod.run_baselines(prices, signals, weights, bench_prices=bench)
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
            "equal_weight_9": results["equal_weight_9"],
            "no_vol_gate": results["no_vol_gate"],
            "benchmark": results["metrics_bench"],
            "sharpe_diff_ci_vs_bench": results["sharpe_diff_ci_vs_bench"],
            "sharpe_diff_ci_vs_ew9": results["sharpe_diff_ci_vs_ew9"],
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
