"""
backtest.py — Fixed-rule historical backtest for Nifty Sector Rotation strategy.
Uses Finance_KPI-compatible calendar CAGR, full-sample downside Sortino, and
compounded monthly win rate, with offline cached ^NSEI benchmark support.
"""

import math
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

os.makedirs("outputs", exist_ok=True)

TRANSACTION_COST = 0.001  # 0.1% one-way per position change
RISK_FREE_RATE = 0.065    # annualised INR 10Y G-Sec proxy
TRADING_DAYS = 252


def fetch_nifty50(start: str, end: str, cache: bool = True) -> pd.Series:
    """Fetch Nifty 50 benchmark close prices via data.fetch_benchmark."""
    from data import fetch_benchmark
    return fetch_benchmark(start=start, end=end, cache=cache)


def sortino_ratio_ref(
    returns: pd.Series,
    rf: float = RISK_FREE_RATE,
    trading_days: int = TRADING_DAYS,
) -> float:
    """Finance_KPI reference Sortino: full-sample downside semi-deviation below daily rf."""
    clean = pd.Series(returns, dtype=float).replace([np.inf, -np.inf], np.nan).dropna()
    if clean.empty:
        return 0.0
    excess = clean - (rf / trading_days)
    downside_sq = np.minimum(excess.to_numpy(dtype=float), 0.0) ** 2
    downside_std = float(np.sqrt(downside_sq.mean()) * np.sqrt(trading_days))
    if downside_std <= 0.0 or math.isnan(downside_std):
        return 0.0
    return float((excess.mean() * trading_days) / downside_std)


def _calc_metrics(returns: pd.Series, label: str) -> dict:
    """Compute CAGR, Sharpe, Sortino, max drawdown, Calmar, and monthly win rate."""
    returns = pd.Series(returns, dtype=float).dropna()
    if returns.empty:
        raise ValueError(f"Empty returns series for {label!r}")

    total = float((1.0 + returns).prod() - 1.0)
    elapsed_days = (returns.index[-1] - returns.index[0]).days
    years = elapsed_days / 365.25 if elapsed_days > 0 else (len(returns) / TRADING_DAYS)
    cagr = float((1.0 + total) ** (1.0 / years) - 1.0) if years > 0 else 0.0

    daily_rf = RISK_FREE_RATE / TRADING_DAYS
    excess = returns - daily_rf
    ret_std = float(excess.std(ddof=1)) if len(excess) > 1 else 0.0
    sharpe = float((excess.mean() / ret_std) * np.sqrt(TRADING_DAYS)) if ret_std > 0 else 0.0

    sortino = sortino_ratio_ref(returns, rf=RISK_FREE_RATE, trading_days=TRADING_DAYS)

    equity = (1.0 + returns).cumprod()
    drawdown = (equity - equity.cummax()) / equity.cummax()
    max_dd = float(drawdown.min())
    calmar = float(cagr / abs(max_dd)) if max_dd != 0 else 0.0

    # Compounded monthly simple returns (not arithmetic sum)
    monthly = (1.0 + returns).resample("ME").prod() - 1.0
    win_rate = float((monthly > 0).mean()) if len(monthly) > 0 else 0.0

    return {
        "label": label,
        "CAGR": round(cagr * 100, 2),
        "Sharpe": round(sharpe, 2),
        "Sortino": round(sortino, 2),
        "Max_DD": round(max_dd * 100, 2),
        "Calmar": round(calmar, 2),
        "Win_Rate_Mth": round(win_rate * 100, 1),
        "Total_Return": round(total * 100, 1),
        "Years": round(years, 2),
    }


def _equal_weight_signals(prices: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Monthly equal-weight baseline across all available sectors (no momentum, no vol gate)."""
    monthly_dates = prices.resample("ME").last().index
    eq = pd.DataFrame(1.0 / len(prices.columns), index=monthly_dates, columns=prices.columns)
    return eq[eq.index.isin(index) | (eq.index >= index.min())].reindex(index, method="ffill").dropna()


def block_bootstrap_sharpe_diff_ci(
    ret_a: pd.Series,
    ret_b: pd.Series,
    n_boot: int = 2000,
    block_len: int = 20,
    seed: int = 42,
) -> tuple[float, float]:
    """Circular block-bootstrap 95% CI for annualized Sharpe(ret_a) - Sharpe(ret_b)."""
    aligned = pd.concat([ret_a.rename("a"), ret_b.rename("b")], axis=1).dropna()
    a = aligned["a"].to_numpy(dtype=float) - RISK_FREE_RATE / TRADING_DAYS
    b = aligned["b"].to_numpy(dtype=float) - RISK_FREE_RATE / TRADING_DAYS
    n = len(a)
    if n < block_len:
        return (0.0, 0.0)
    rng = np.random.default_rng(seed)
    n_blocks = int(math.ceil(n / block_len))
    diffs = np.empty(n_boot, dtype=float)
    sqrt_ann = np.sqrt(TRADING_DAYS)
    for i in range(n_boot):
        starts = rng.integers(0, n, size=n_blocks)
        idx = np.concatenate([(s + np.arange(block_len)) % n for s in starts])[:n]
        sa = a[idx]
        sb = b[idx]
        std_a = sa.std(ddof=1)
        std_b = sb.std(ddof=1)
        sh_a = (sa.mean() / std_a) * sqrt_ann if std_a > 0 else 0.0
        sh_b = (sb.mean() / std_b) * sqrt_ann if std_b > 0 else 0.0
        diffs[i] = sh_a - sh_b
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return (round(float(lo), 2), round(float(hi), 2))


def run_backtest(
    prices: pd.DataFrame,
    weights: pd.DataFrame,
    bench_prices: pd.Series | None = None,
    transaction_cost: float = TRANSACTION_COST,
) -> dict:
    """Run fixed-rule monthly sector rotation backtest against the benchmark."""
    sectors = [col for col in weights.columns if col in prices.columns]
    prices = prices[sectors]
    weights = weights[sectors]

    prices = prices.ffill(limit=5)
    daily_returns = (prices / prices.shift(1) - 1.0).dropna()

    weights_aligned = weights.reindex(daily_returns.index.union(weights.index)).ffill().shift(1)
    daily_weights = weights_aligned.reindex(daily_returns.index).fillna(0.0)

    row_sums = daily_weights.sum(axis=1).replace(0, np.nan)
    daily_weights = daily_weights.div(row_sums, axis=0).fillna(0.0)

    strategy_daily_returns = (daily_weights * daily_returns).sum(axis=1)
    weight_turnover = daily_weights.diff().abs().sum(axis=1)
    cost_daily = weight_turnover * transaction_cost
    strategy_daily_returns = strategy_daily_returns - cost_daily

    strategy_equity = (1.0 + strategy_daily_returns).cumprod().rename("Strategy")

    if bench_prices is None:
        benchmark_prices = fetch_nifty50(str(prices.index[0].date()), str(prices.index[-1].date()), cache=True)
    else:
        benchmark_prices = bench_prices.copy()
    benchmark_daily_returns = (benchmark_prices / benchmark_prices.shift(1) - 1.0).reindex(daily_returns.index).dropna()
    benchmark_equity = (1.0 + benchmark_daily_returns).cumprod().rename("Nifty50 B&H")

    held_mask = daily_weights.sum(axis=1) > 0
    if not held_mask.any():
        raise ValueError("Strategy never holds any non-zero sector weight.")
    first_held = daily_weights.index[held_mask][0]
    common_dates = strategy_equity.index.intersection(benchmark_equity.index)
    common_dates = common_dates[common_dates >= first_held]
    strategy_daily_returns = strategy_daily_returns.loc[common_dates]
    benchmark_daily_returns = benchmark_daily_returns.loc[common_dates]
    strategy_equity = (1.0 + strategy_daily_returns).cumprod().rename("Strategy")
    benchmark_equity = (1.0 + benchmark_daily_returns).cumprod().rename("Nifty50 B&H")

    strategy_metrics = _calc_metrics(strategy_daily_returns, "Rotation Strategy")
    bench_metrics = _calc_metrics(benchmark_daily_returns, "Nifty 50 B&H")

    monthly_turnover = float(daily_weights.loc[common_dates].diff().abs().sum(axis=1).resample("ME").sum().mean())

    return {
        "strat_equity": strategy_equity,
        "bench_equity": benchmark_equity,
        "strat_daily": strategy_daily_returns,
        "bench_daily": benchmark_daily_returns,
        "weights_daily": daily_weights,
        "metrics_strat": strategy_metrics,
        "metrics_bench": bench_metrics,
        "monthly_turnover": round(monthly_turnover, 4),
    }


def run_baselines(
    prices: pd.DataFrame,
    signals: pd.DataFrame,
    weights: pd.DataFrame,
    bench_prices: pd.Series | None = None,
    transaction_cost: float = TRANSACTION_COST,
) -> dict:
    """Evaluate strategy alongside equal-weight-all-9 and no-volatility-gate baselines plus Sharpe CIs."""
    import strategy as strategy_mod

    main_res = run_backtest(prices, weights, bench_prices=bench_prices, transaction_cost=transaction_cost)
    common_idx = main_res["strat_daily"].index

    # Equal-weight all 9 sectors (rebalanced monthly on the same dates as strategy weights)
    ew_weights = pd.DataFrame(1.0 / len(weights.columns), index=weights.index, columns=weights.columns)
    ew_res = run_backtest(prices, ew_weights, bench_prices=bench_prices, transaction_cost=transaction_cost)
    ew_daily = ew_res["strat_daily"].reindex(common_idx).dropna()
    ew_metrics = _calc_metrics(ew_daily, "All 9 Equal Weight")

    # Same momentum strategy with volatility gate disabled
    nogate_weights = strategy_mod.generate_signals(signals, vol_threshold=None)
    nogate_res = run_backtest(prices, nogate_weights, bench_prices=bench_prices, transaction_cost=transaction_cost)
    nogate_daily = nogate_res["strat_daily"].reindex(common_idx).dropna()
    nogate_metrics = _calc_metrics(nogate_daily, "No Volatility Gate")

    ci_vs_bench = block_bootstrap_sharpe_diff_ci(main_res["strat_daily"], main_res["bench_daily"])
    ci_vs_ew = block_bootstrap_sharpe_diff_ci(main_res["strat_daily"], ew_daily)

    main_res["equal_weight_9"] = ew_metrics
    main_res["no_vol_gate"] = nogate_metrics
    main_res["sharpe_diff_ci_vs_bench"] = list(ci_vs_bench)
    main_res["sharpe_diff_ci_vs_ew9"] = list(ci_vs_ew)
    return main_res


def print_metrics(results: dict):
    """Print a side-by-side summary table of strategy vs. benchmark metrics."""
    keys = ["CAGR", "Sharpe", "Sortino", "Max_DD", "Calmar", "Win_Rate_Mth", "Total_Return"]
    labels = ["CAGR (%)", "Sharpe", "Sortino", "Max Drawdown (%)", "Calmar", "Win Rate Monthly (%)", "Total Return (%)"]
    strategy_metrics, bench_metrics = results["metrics_strat"], results["metrics_bench"]
    print(f"\n  {'Metric':<22} {'Strategy':>16} {'B&H':>12}")
    print("  " + "-" * 52)
    for key, label in zip(keys, labels):
        print(f"  {label:<22} {strategy_metrics[key]:>16} {bench_metrics[key]:>12}")
    print(f"\n  Monthly Turnover: {results['monthly_turnover']*100:.1f}%")


def plot_results(results: dict, save_path: str = "outputs/backtest.png"):
    """Plot equity curve, drawdown comparison, and rolling 1-year Sharpe ratio."""
    fig, axes = plt.subplots(3, 1, figsize=(14, 12))
    fig.suptitle("Nifty Sector Rotation Strategy — Backtest", fontsize=14, fontweight="bold")

    strategy_equity = results["strat_equity"]
    bench_equity = results["bench_equity"]
    strategy_daily = results["strat_daily"]
    bench_daily = results["bench_daily"]

    ax = axes[0]
    ax.plot(strategy_equity.index, strategy_equity.values, color="#27ae60", lw=1.4, label="Rotation Strategy")
    ax.plot(bench_equity.index, bench_equity.values, color="#e74c3c", lw=1.0, ls="--", label="Nifty 50 B&H")
    ax.set_ylabel("Cumulative Return (x)")
    ax.set_title("Equity Curve")
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.2)

    ax = axes[1]
    strat_dd = (strategy_equity - strategy_equity.cummax()) / strategy_equity.cummax() * 100
    bench_dd = (bench_equity - bench_equity.cummax()) / bench_equity.cummax() * 100
    ax.fill_between(strat_dd.index, strat_dd.values, 0, color="#27ae60", alpha=0.4, label="Strategy DD")
    ax.fill_between(bench_dd.index, bench_dd.values, 0, color="#e74c3c", alpha=0.3, label="B&H DD")
    ax.set_ylabel("Drawdown (%)")
    ax.set_title("Drawdown Comparison")
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.2)

    ax = axes[2]
    daily_rf = RISK_FREE_RATE / TRADING_DAYS
    strategy_rolling_sharpe = (strategy_daily - daily_rf).rolling(TRADING_DAYS).mean() / strategy_daily.rolling(TRADING_DAYS).std() * np.sqrt(TRADING_DAYS)
    bench_rolling_sharpe = (bench_daily - daily_rf).rolling(TRADING_DAYS).mean() / bench_daily.rolling(TRADING_DAYS).std() * np.sqrt(TRADING_DAYS)
    ax.plot(strategy_rolling_sharpe.index, strategy_rolling_sharpe.values, color="#27ae60", lw=0.9, label="Strategy")
    ax.plot(bench_rolling_sharpe.index, bench_rolling_sharpe.values, color="#e74c3c", lw=0.9, ls="--", label="B&H")
    ax.axhline(0, color="gray", lw=0.8, ls=":")
    ax.axhline(1, color="gray", lw=0.5, ls="--", alpha=0.5)
    ax.set_ylabel("Rolling Sharpe (1yr)")
    ax.set_title("Rolling 1-Year Sharpe Ratio")
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.2)

    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_sector_weights(results: dict, save_path: str = "outputs/sector_weights.png"):
    """Plot stacked monthly sector allocation weights over the backtest period."""
    monthly_weights = results["weights_daily"].resample("ME").last()
    monthly_weights = monthly_weights.loc[:, (monthly_weights > 0).any()]
    colors = ["#3498db", "#e74c3c", "#2ecc71", "#f39c12", "#9b59b6", "#1abc9c", "#e67e22", "#e91e63", "#00bcd4", "#8bc34a"]

    fig, ax = plt.subplots(figsize=(14, 5))
    ax.stackplot(monthly_weights.index, [monthly_weights[col] * 100 for col in monthly_weights.columns], labels=monthly_weights.columns.tolist(), colors=colors[: len(monthly_weights.columns)], alpha=0.85)
    ax.set_ylabel("Portfolio Weight (%)")
    ax.set_title("Monthly Sector Allocation — Rotation Strategy")
    ax.legend(loc="upper left", fontsize=8, ncol=2)
    ax.set_ylim(0, 100)
    ax.grid(True, alpha=0.2)
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
