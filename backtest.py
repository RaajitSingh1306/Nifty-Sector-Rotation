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


def run_backtest(
    prices: pd.DataFrame,
    weights: pd.DataFrame,
    bench_prices: pd.Series | None = None,
    transaction_cost: float = TRANSACTION_COST,
) -> dict:
    sectors = [c for c in weights.columns if c in prices.columns]
    prices = prices[sectors]
    weights = weights[sectors]

    prices = prices.ffill(limit=5)
    daily_ret = (prices / prices.shift(1) - 1.0).dropna()

    w_all = weights.reindex(daily_ret.index.union(weights.index)).ffill().shift(1)
    w_daily = w_all.reindex(daily_ret.index).fillna(0.0)

    row_sums = w_daily.sum(axis=1).replace(0, np.nan)
    w_daily = w_daily.div(row_sums, axis=0).fillna(0.0)

    strat_daily = (w_daily * daily_ret).sum(axis=1)
    w_change = w_daily.diff().abs().sum(axis=1)
    cost_daily = w_change * transaction_cost
    strat_daily = strat_daily - cost_daily

    strat_equity = (1.0 + strat_daily).cumprod().rename("Strategy")

    if bench_prices is None:
        bench_raw = fetch_nifty50(str(prices.index[0].date()), str(prices.index[-1].date()), cache=True)
    else:
        bench_raw = bench_prices.copy()
    bench_ret = (bench_raw / bench_raw.shift(1) - 1.0).reindex(daily_ret.index).dropna()
    bench_equity = (1.0 + bench_ret).cumprod().rename("Nifty50 B&H")

    held_mask = w_daily.sum(axis=1) > 0
    if not held_mask.any():
        raise ValueError("Strategy never holds any non-zero sector weight.")
    first_held = w_daily.index[held_mask][0]
    common = strat_equity.index.intersection(bench_equity.index)
    common = common[common >= first_held]
    strat_daily = strat_daily.loc[common]
    bench_ret = bench_ret.loc[common]
    strat_equity = (1.0 + strat_daily).cumprod().rename("Strategy")
    bench_equity = (1.0 + bench_ret).cumprod().rename("Nifty50 B&H")

    metrics_strat = _calc_metrics(strat_daily, "Rotation Strategy")
    metrics_bench = _calc_metrics(bench_ret, "Nifty 50 B&H")

    monthly_turnover = float(w_daily.loc[common].diff().abs().sum(axis=1).resample("ME").sum().mean())

    return {
        "strat_equity": strat_equity,
        "bench_equity": bench_equity,
        "strat_daily": strat_daily,
        "bench_daily": bench_ret,
        "weights_daily": w_daily,
        "metrics_strat": metrics_strat,
        "metrics_bench": metrics_bench,
        "monthly_turnover": round(monthly_turnover, 4),
    }


def print_metrics(results: dict):
    keys = ["CAGR", "Sharpe", "Sortino", "Max_DD", "Calmar", "Win_Rate_Mth", "Total_Return"]
    labels = ["CAGR (%)", "Sharpe", "Sortino", "Max Drawdown (%)", "Calmar", "Win Rate Monthly (%)", "Total Return (%)"]
    ms, mb = results["metrics_strat"], results["metrics_bench"]
    print(f"\n  {'Metric':<22} {'Strategy':>16} {'B&H':>12}")
    print("  " + "-" * 52)
    for k, lbl in zip(keys, labels):
        print(f"  {lbl:<22} {ms[k]:>16} {mb[k]:>12}")
    print(f"\n  Monthly Turnover: {results['monthly_turnover']*100:.1f}%")


def plot_results(results: dict, save_path: str = "outputs/backtest.png"):
    fig, axes = plt.subplots(3, 1, figsize=(14, 12))
    fig.suptitle("Nifty Sector Rotation Strategy — Backtest", fontsize=14, fontweight="bold")

    se = results["strat_equity"]
    be = results["bench_equity"]
    sd = results["strat_daily"]
    bd = results["bench_daily"]

    ax = axes[0]
    ax.plot(se.index, se.values, color="#27ae60", lw=1.4, label="Rotation Strategy")
    ax.plot(be.index, be.values, color="#e74c3c", lw=1.0, ls="--", label="Nifty 50 B&H")
    ax.set_ylabel("Cumulative Return (x)")
    ax.set_title("Equity Curve")
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.2)

    ax = axes[1]
    strat_dd = (se - se.cummax()) / se.cummax() * 100
    bench_dd = (be - be.cummax()) / be.cummax() * 100
    ax.fill_between(strat_dd.index, strat_dd.values, 0, color="#27ae60", alpha=0.4, label="Strategy DD")
    ax.fill_between(bench_dd.index, bench_dd.values, 0, color="#e74c3c", alpha=0.3, label="B&H DD")
    ax.set_ylabel("Drawdown (%)")
    ax.set_title("Drawdown Comparison")
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.2)

    ax = axes[2]
    daily_rf = RISK_FREE_RATE / TRADING_DAYS
    roll_sharpe_s = (sd - daily_rf).rolling(TRADING_DAYS).mean() / sd.rolling(TRADING_DAYS).std() * np.sqrt(TRADING_DAYS)
    roll_sharpe_b = (bd - daily_rf).rolling(TRADING_DAYS).mean() / bd.rolling(TRADING_DAYS).std() * np.sqrt(TRADING_DAYS)
    ax.plot(roll_sharpe_s.index, roll_sharpe_s.values, color="#27ae60", lw=0.9, label="Strategy")
    ax.plot(roll_sharpe_b.index, roll_sharpe_b.values, color="#e74c3c", lw=0.9, ls="--", label="B&H")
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
    w = results["weights_daily"].resample("ME").last()
    w = w.loc[:, (w > 0).any()]
    colors = ["#3498db", "#e74c3c", "#2ecc71", "#f39c12", "#9b59b6", "#1abc9c", "#e67e22", "#e91e63", "#00bcd4", "#8bc34a"]

    fig, ax = plt.subplots(figsize=(14, 5))
    ax.stackplot(w.index, [w[c] * 100 for c in w.columns], labels=w.columns.tolist(), colors=colors[: len(w.columns)], alpha=0.85)
    ax.set_ylabel("Portfolio Weight (%)")
    ax.set_title("Monthly Sector Allocation — Rotation Strategy")
    ax.legend(loc="upper left", fontsize=8, ncol=2)
    ax.set_ylim(0, 100)
    ax.grid(True, alpha=0.2)
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
