import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import api as api_mod  # noqa: E402
import backtest as bt  # noqa: E402
import data as data_mod  # noqa: E402
import features as feat_mod  # noqa: E402
import strategy as strat_mod  # noqa: E402


def test_metrics_sortino_cagr_and_monthly_compounding():
    # 1) Sortino matches Finance_KPI full-sample downside semi-deviation formula
    rets = pd.Series(
        [0.02, -0.01, 0.03, -0.03],
        index=pd.to_datetime(["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-04"]),
    )
    expected_sortino = (0.0025 * 252) / (math.sqrt(0.00025) * math.sqrt(252))
    assert math.isclose(bt.sortino_ratio_ref(rets, rf=0.0, trading_days=252), expected_sortino, rel_tol=1e-9)

    # 2) Monthly win rate uses compounding (1+r).prod()-1, NOT arithmetic sum!
    # Example: +20% day followed by -18% day -> arithmetic sum = +2% (>0), compounded = 1.20*0.82 - 1 = -1.6% (<0)!
    m_idx = pd.to_datetime(["2025-01-10", "2025-01-11", "2025-02-10", "2025-02-11"])
    m_rets = pd.Series([0.20, -0.18, 0.05, 0.05], index=m_idx)
    m_stats = bt._calc_metrics(m_rets, "CompoundCheck")
    # Jan compounded = -1.6% (loss), Feb compounded = +10.25% (win) -> win rate = 50.0%, NOT 100.0%!
    assert m_stats["Win_Rate_Mth"] == 50.0

    # 3) Calendar elapsed years used for CAGR
    yr_idx = pd.to_datetime(["2020-01-01", "2022-01-01"])  # 731 days = 2.0013689 yrs
    yr_rets = pd.Series([0.0, 0.21], index=yr_idx)
    yr_stats = bt._calc_metrics(yr_rets, "CalendarCAGR")
    exp_cagr = round(((1.21 ** (365.25 / 731.0)) - 1.0) * 100, 2)
    assert yr_stats["CAGR"] == exp_cagr


def test_equal_vs_score_weighted_signals():
    prices = data_mod.fetch_sectors(cache=True)
    signals = feat_mod.build_monthly_signals(prices.iloc[:600])
    w_eq = strat_mod.generate_signals(signals, top_n=3, equal_weight=True)
    w_sc = strat_mod.generate_signals(signals, top_n=3, equal_weight=False)
    assert np.allclose(w_eq.sum(axis=1), 1.0, atol=1e-4)
    assert np.allclose(w_sc.sum(axis=1), 1.0, atol=1e-4)
    # Composite-weighted should not be identical to 1/3 equal weights
    assert not np.allclose(w_eq.to_numpy(), w_sc.to_numpy())


def test_offline_backtest_uses_cached_benchmark(monkeypatch):
    # Forbid live yfinance download to prove 100% offline execution
    def _forbid(*args, **kwargs):
        raise AssertionError("yfinance.download should not be called during cached backtest")

    monkeypatch.setattr(data_mod.yf, "download", _forbid)
    prices = data_mod.fetch_sectors(cache=True)
    bench = data_mod.fetch_benchmark(cache=True)
    signals = feat_mod.build_monthly_signals(prices)
    weights = strat_mod.generate_signals(signals)
    res = bt.run_backtest(prices, weights, bench_prices=bench)
    assert str(res["strat_equity"].index[-1].date()) == "2026-11-27"
    assert len(res["strat_equity"]) >= 2900


def test_api_endpoints_and_fresh_clone_resilience(monkeypatch, tmp_path):
    client = TestClient(api_mod.app)
    assert client.get("/").status_code == 200

    r_sig = client.get("/signals/current")
    assert r_sig.status_code == 200
    body = r_sig.json()
    assert "month" in body and len(body["allocation"]) == 3
    assert math.isclose(sum(body["allocation"].values()), 1.0, rel_tol=1e-3)

    # Even if monthly_weights.csv is missing on disk, /signals/current still succeeds from run_summary.json!
    monkeypatch.setattr(api_mod, "WEIGHTS_PATH", tmp_path / "nonexistent.csv")
    r_sig_no_csv = client.get("/signals/current")
    assert r_sig_no_csv.status_code == 200
    assert r_sig_no_csv.json() == body

    r_bt = client.get("/backtest/summary")
    assert r_bt.status_code == 200
    assert "strategy" in r_bt.json() and "benchmark" in r_bt.json()


def test_readme_sync_check():
    r = subprocess.run([sys.executable, "run.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
