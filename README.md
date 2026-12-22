# Nifty Sector Rotation Strategy — Quantitative Momentum Pipeline

[![FastAPI Serving](https://img.shields.io/badge/FastAPI-REST%20API-009688)](#11-api-reference)
[![Momentum Strategy](https://img.shields.io/badge/Strategy-Composite%20Momentum%20%281%2F3%2F6%2F12m%29-blue)](#6-step-by-step-pipeline)
[![Backtest](https://img.shields.io/badge/Backtest-Fixed--Rule%20Historical-10b981)](#8-results--evaluation)
[![Risk Filter](https://img.shields.io/badge/Risk%20Gate-21d%20Vol%20%E2%89%A4%2045%25-orange)](#6-step-by-step-pipeline)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](#15-license--disclaimer)

An institutional quantitative sector rotation strategy operating on Indian equity markets. Every month, **9 Nifty sector indices** are evaluated across multiple lookback windows and cross-sectionally ranked by a composite momentum score. The top 3 qualifying sectors are allocated at equal weight (33.3% each) subject to a 21-day realized volatility risk gate. A fixed-rule historical backtest measures strategy performance against the broad market Nifty 50 buy-and-hold benchmark under realistic friction (signal at month-end close, earning returns from the next session, and 0.1% per-side transaction costs), served from saved files via a **FastAPI REST service**.

---

## Quick Start & Repo Layout

```bash
pip install -r requirements.txt
python run.py              # run offline backtest & sync README metrics
python run.py --check      # verify README.md matches outputs/run_summary.json
python -m pytest -q        # run offline unit & API tests
uvicorn api:app --reload   # serve FastAPI on http://localhost:8000
```

- `data.py` — fetch & cache 9 Nifty sector indices + `^NSEI` benchmark (`data/sector_prices.csv`).
- `features.py` — multi-horizon log-return momentum, 21-day realized volatility, and cross-sectional ranks.
- `strategy.py` — volatility risk gate, top-N selection, and monthly portfolio weights.
- `backtest.py` — fixed-rule historical backtest engine, performance metrics, and matplotlib plots.
- `run.py` — CLI pipeline orchestrator, `outputs/run_summary.json` writer, and README sync check.
- `api.py` — FastAPI service exposing `/`, `/signals/current`, and `/backtest/summary`.
- `tests/` — offline unit, backtest, API, and README sync tests.

---

## Table of Contents

- [1. What This Project Does](#1-what-this-project-does)
- [2. Why It Was Built](#2-why-it-was-built)
- [3. System Architecture](#3-system-architecture)
- [4. Tech Stack & Libraries](#4-tech-stack--libraries)
- [5. Data](#5-data)
- [6. Step-by-Step Pipeline](#6-step-by-step-pipeline)
- [7. Problems Faced & How We Solved Them](#7-problems-faced--how-we-solved-them)
- [8. Results & Evaluation](#8-results--evaluation)
- [9. Project Structure](#9-project-structure)
- [10. Getting Started](#10-getting-started)
- [11. API Reference](#11-api-reference)
- [12. Connected Portfolio Projects](#12-connected-portfolio-projects)
- [13. Limitations & Known Issues](#13-limitations--known-issues)
- [14. Roadmap / Future Expansion](#14-roadmap--future-expansion)
- [15. License & Disclaimer](#15-license--disclaimer)

---

## 1. What This Project Does

Operating on daily historical and live sector data from Yahoo Finance, this pipeline:

- **Ingests 9 Nifty Sector Indices**: Auto, Bank, Energy, FMCG, IT, Metal, Pharma, Realty, and MNC indices (Nifty Media dropped: Yahoo returns 1 row).
- **Computes Multi-Horizon Cross-Sectional Momentum**: Measures 1-month, 3-month, 6-month, and 12-month log returns and ranks them cross-sectionally between `0.0` (weakest) and `1.0` (strongest).
- **Applies Volatility Risk Management**: Calculates 21-day annualized realized volatility; disqualifies any sector exhibiting $\sigma_{\text{realized}} > 45\%$ before portfolio inclusion.
- **Executes Fixed-Rule Historical Backtest**: Simulates monthly signals against Nifty 50 buy-and-hold with:
  - Signal at month-end close, earning returns from the next session (weights from the last trading day of month $T$ are held from the next trading day; weights are held constant between signals, i.e. daily-rebalanced).
  - 0.1% one-way transaction friction per rebalanced weight delta.
- **Serves Live Signals via REST API**: Exposes current portfolio allocations and historical performance via FastAPI endpoints.

---

## 2. Why It Was Built

- **Macro Sector Dispersion**: At any point in the Indian macroeconomic cycle, individual sectors diverge drastically from the headline index. Metals may surge during commodity expansions while IT consolidates; FMCG outperforms during defensives while Banking leads rate cut rallies.
- **Exploiting Cross-Sectional Alpha Over Random Walks**: While individual daily index returns behave close to random walks (see my separate [Nifty-Time-Series](https://github.com/RaajitSingh1306/Nifty-Time-Series) project; not re-verified here), **cross-sectional relative momentum** is documented in US equities by Jegadeesh & Titman (1993) as persisting over multi-quarter horizons; this project does not test it separately on Indian sectors.
- **Downside Drawdown Mitigation (hypothesis, not supported by the backtest)**: the idea was that volatility gates and rotation would limit drawdowns, but the saved run shows a deeper maximum drawdown than Nifty 50 (-45.1% vs -38.4%).

---

## 3. System Architecture

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        DATA INGESTION & CACHING                        │
│                                (data.py)                               │
│                                                                        │
│   - Fetches  9 Sector Indices + ^NSEI from Yahoo Finance               │
│   - Local CSV cache in data/ (rejected if a sector has <1000 rows)     │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                      FEATURE ENGINEERING LAYER                         │
│                              (features.py)                             │
│                                                                        │
│   - Computes 1m, 3m, 6m, 12m Log Returns for all  9 Sectors            │
│   - Normalized Cross-Sectional Percentile Ranking (pandas rank)        │
│   - Composite Score: 0.10*R_1m + 0.25*R_3m + 0.40*R_6m + 0.25*R_12m   │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                      STRATEGY & RISK MANAGEMENT                        │
│                              (strategy.py)                             │
│                                                                        │
│   - 21-Day Realized Volatility Filter: σ_21d <= 45% (annualized)       │
│   - Select Top 3 Qualifying Sectors                                    │
│   - Equal Portfolio Weighting (33.3% each)                             │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                     HISTORICAL BACKTEST ENGINE                         │
│                              (backtest.py)                             │
│                                                                        │
│   - Vectorized fixed-rule backtest vs Nifty 50 Buy & Hold              │
│   - Signal at Month-End Close (no lookahead)                           │
│   - 0.1% One-Way Transaction Friction on Portfolio Deltas              │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
┌───────────────────────────────────────┐ ┌──────────────────────────────┐
│           GENERATED ARTIFACTS         │ │       FASTAPI REST API       │
│                (outputs/)             │ │           (api.py)           │
│                                       │ │          Port :8000          │
│  - backtest.png                       │ │                              │
│  - run_summary.json                   │ │  GET /                       │
│  - (curves: data/)                    │ │  GET /signals/current        │
│  - sector_weights.png                 │ │  GET /backtest/summary       │
└───────────────────────────────────────┘ └──────────────────────────────┘
```

---

## 4. Tech Stack & Libraries

| Library / Tool | Version | Purpose | Rationale |
|---|---|---|---|
| **Python** | `tested on 3.15.2` | Core programming runtime | High-performance quantitative scripting ecosystem |
| **yfinance** | `>=0.2.38` (tested 1.8.0) | Market data ingestion | 9 NSE sector indices (Media unavailable) + `^NSEI` benchmark |
| **pandas** | `>=2.2.0` (tested 3.1.1; the `ME` alias needs 2.2) | Time series & tabular analysis | Vectorized rolling window returns and rebalance schedules |
| **numpy** | `>=1.24.0` (tested 2.5.5) | Numerical array operations | Vectorized return compounding and backtest simulations |
| **FastAPI** | `>=0.111.0` | REST API service | Lightweight asynchronous endpoints delivering monthly rotation weights |
| **uvicorn** | `>=0.29.0` | ASGI web server | Production ASGI server powering FastAPI |
| **matplotlib** | `>=3.7.0` | Performance visualization | Multi-panel equity curves, drawdowns, and stacked allocation history |

---

## 5. Data

- **Universe**: 9 Sector Indices + 1 Benchmark Index:
  - `^CNXAUTO` (Nifty Auto)
  - `^NSEBANK` (Nifty Bank)
  - `^CNXENERGY` (Nifty Energy)
  - `^CNXFMCG` (Nifty FMCG)
  - `^CNXIT` (Nifty IT)
  - (Nifty Media `^CNXMEDIA` dropped: Yahoo returns 1 row)
  - `^CNXMETAL` (Nifty Metal)
  - `^CNXPHARMA` (Nifty Pharma)
  - `^CNXREALTY` (Nifty Realty)
  - `^CNXMNC` (Nifty MNC)
  - `^NSEI` (Nifty 50 Benchmark)
- **Time Horizon**: prices 2014-01-01 to 2026-11-27 (3,177 daily rows); backtest 2015-02-02 to 2026-11-27 (2,909 days, 11.82 calendar years; the first 12 months are the momentum warm-up).
- **Format**: Daily close prices (no OHLCV) in a local CSV cache (`data/sector_prices.csv`).
- **Preprocessing Applied**:
  - Price-index closes: no dividends (`auto_adjust` has no effect on indices); the `^NSEI` benchmark is also a price index.
  - Momentum: log returns of month-end closes over 1, 3, 6 and 12 monthly periods. Backtest returns are daily simple returns.
  - Gaps of up to 5 days are forward-filled in the backtest only (`prices.ffill(limit=5)`).

---

## 6. Step-by-Step Pipeline

1. **Market Ingestion & Cache Check**: `data.py` inspects `data/sector_prices.csv`; reuses it only if every sector has at least 1,000 rows; otherwise, or with `--no-cache`, downloads from Yahoo Finance.
2. **Multi-Horizon Return Computation**: `features.py` calculates log returns across 4 monthly lookbacks (on month-end closes):
   $$r_{\tau} = \ln\left(\frac{P_t}{P_{t - \tau}}\right), \quad \tau \in \{1, 3, 6, 12\} \text{ months}$$
3. **Cross-Sectional Rank Normalization**: Compute percentile ranks $R_{i, \tau} \in [0.0, 1.0]$ across all 9 sectors for each horizon using `DataFrame.rank(pct=True)`.
4. **Composite Score Assembly**: Weight percentile ranks into a single composite momentum metric:
   $$\text{Composite Score}_i = 0.10 R_{i, 1\text{m}} + 0.25 R_{i, 3\text{m}} + 0.40 R_{i, 6\text{m}} + 0.25 R_{i, 12\text{m}}$$
5. **Realized Volatility Risk Gate**: Calculate 21-day annualized volatility:
   $$\sigma_{21\text{d}} = \text{std}(r_{1\text{d}}) \times \sqrt{252}$$
   Disqualify any sector with $\sigma_{21\text{d}} > 45\%$.
6. **Portfolio Selection & Weight Assignment**: Sort qualifying sectors by composite score; allocate equal 33.33% weights to the top 3 candidates.
7. **Fixed-Rule Historical Backtesting**: `backtest.py` applies each month-end signal from the next trading day, holds weights constant between signals, and applies 0.1% per side on weight changes, against the Nifty 50 benchmark.
8. **Export & Serving**: Write `outputs/run_summary.json` (every reported number), `data/backtest_equity.csv` and charts in `outputs/`; the FastAPI server (`api.py`) reads `outputs/run_summary.json`.

---

## 7. Problems Faced & How We Solved Them

| Problem | Impact | How We Got Around It |
|---|---|---|
| **Partial Yahoo downloads cached silently** (`^CNXBANK` returned 404, `^CNXMEDIA` 1 row) | A partial download was cached and reused, so only 2 of 9 sectors had history and the strategy ran on IT/Pharma 50/50 | Added **row-coverage validation of the CSV cache** in `data.py` (>=1,000 rows per sector), moved Bank to `^NSEBANK`, dropped Media; the cache is rebuilt when incomplete or with `--no-cache` |
| **Lookahead bias in backtest** | Naively applying month-end signals on the same day inflated performance unrealistically | Signals from the last trading day of month $T$ are held from the next trading day (a double shift had delayed them a full extra month; found with a one-hot test) |
| **Cross-sectional rank normalization edge cases** | When sectors had identical returns (e.g. flat market periods), standard rank calculations produced ties | Used `DataFrame.rank(axis=1, pct=True)`, which averages tied ranks; the final pick order uses `rank(method="first")`, so exact composite ties break by column order |
| **Volatile sectors gaming the momentum score** | High-volatility sectors (Metal, Realty) could rank high on momentum purely from extreme single-day speculative surges | Added a **21-day realized volatility gate** ($\sigma_{21\text{d}} \le 45\%$ annualized) that disqualifies any sector exhibiting crisis-level volatility before it enters the portfolio (28 of 1,278 sector-months exceeded the threshold; 5 of those would otherwise have been top-3 picks; the effect on returns is not isolated) |
| **Heuristic momentum weights** (10/25/40/25) lacking empirical calibration | No initial guarantee the chosen weights were optimal specifically for the Indian market | Chosen heuristically; not tuned and not tested out-of-sample; a sensitivity check and Bayesian weight optimization are on the roadmap |

---

## 8. Results & Evaluation

<!-- RESULTS:START -->
### Backtest Performance Comparison (2015-02-02 to 2026-11-27, 11.82 yrs, $R_f = 6.5\%$)

| Metric | Cross-Sectional Momentum Strategy | Nifty 50 Buy & Hold Benchmark | Difference |
|---|:---:|:---:|:---:|
| **CAGR** | **11.12%** | 9.45% | +1.67 pts / yr |
| **Annualized Sharpe ($R_f=6.5\%$)** | 0.33 | 0.25 | +0.08 |
| **Sortino (full-sample downside)** | 0.43 | 0.34 | +0.09 |
| **Max Drawdown** | -45.11% | -38.44% | -6.67 pts |
| **Calmar** | 0.25 | 0.25 | +0.00 |
| **Monthly Win Rate (compounded)** | 59.2% | 56.3% | +2.9 pts |
| **Total Return** | 247.4% | 190.7% | +56.7 pts |
| **Monthly Turnover** | 54.0% two-way (27.0% one-way) | n/a | - |

### Key Quantitative Findings

- Over `2015-02-02` to `2026-11-27` (`2909` trading sessions, `11.82` calendar years), the rotation strategy delivered **11.12% CAGR** vs **9.45%** for Nifty 50 (`+1.67` pts/yr), with Sharpe `0.33` vs `0.25` and Sortino `0.43` vs `0.34`, at the cost of deeper Max Drawdown (`-45.11%` vs `-38.44%`).
- Latest completed month-end allocation (`2026-10-31`): `Bank: 0.3333, Pharma: 0.3333, IT: 0.3333`.
- The 45% 21-day volatility gate flagged `28` of `1278` sector-months (`5` in top-3).
- Provenance: generated from `outputs/run_summary.json` (`2026-12-13T15:10:16+00:00`, Python `3.15.2`, pandas `3.1.1`, numpy `2.5.5`, cached 9 sectors + `^NSEI` `2014-01-01` to `2026-11-27`, SHA-256 `55e149cac7ed`).

### Claim Table

| Claim | Evidence file | Caveat |
|---|---|---|
| Cross-sectional 9-sector rotation achieves 11.12% CAGR vs 9.45% Nifty 50 B&H (2015-02-02 to 2026-11-27) | `outputs/run_summary.json`, `data/backtest_equity.csv` | Deeper Max DD (-45.11% vs -38.44%); price indices exclude dividends; single fixed rule |
| Metrics follow `Finance_KPI` reference formulas (calendar-year CAGR, full-sample Sortino 0.43, compounded monthly win rate 59.2%) | `backtest.py`, `tests/test_rotation.py` | Daily-rebalanced target weights between month-end signals; 10 bps one-way turnover cost |
| Offline cached `^NSEI` + tracked `current_allocation` prevent fresh-clone HTTP 503 on `/signals/current` | `data/sector_prices.csv`, `outputs/run_summary.json`, `api.py` | Final unfinished calendar month dropped until month-end close |
<!-- RESULTS:END -->

---

## 9. Project Structure

```text
Nifty Sector Rotation/
├── .github/workflows/
│   └── ci.yml                 # GitHub Actions CI (run.py --check & pytest)
├── data/
│   ├── sector_prices.csv      # tracked: cached 9 sectors + ^NSEI closes
│   ├── monthly_weights.csv    # tracked: historical monthly target weights
│   ├── monthly_signals.csv    # generated by run.py (untracked)
│   └── backtest_equity.csv    # generated by run.py (untracked)
├── outputs/
│   ├── run_summary.json       # tracked: source of truth for README & API
│   ├── backtest.png           # generated by run.py (untracked)
│   └── sector_weights.png     # generated by run.py (untracked)
├── tests/
│   └── test_rotation.py       # Offline unit & README sync tests
├── api.py                     # FastAPI service exposing signals & backtest summaries
├── backtest.py                # Vectorized fixed-rule historical backtesting engine
├── data.py                    # Data fetching module with disk caching
├── features.py                # Momentum feature engineering & cross-sectional ranking
├── strategy.py                # Portfolio construction, vol filters, and weight generation
├── run.py                     # Master pipeline CLI orchestrator
├── fresh_clone_test.sh        # Clean-clone verification script
├── requirements.txt           # Python dependencies
├── LICENSE                    # MIT License
└── README.md                  # Project documentation
```

---

## 10. Getting Started

### Step 1: Environment Setup

```bash
git clone https://github.com/RaajitSingh1306/Nifty-Sector-Rotation.git
cd Nifty-Sector-Rotation

# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux / macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Step 2: Run Master Pipeline

Execute the end-to-end quantitative pipeline (writes `outputs/run_summary.json`; the same `data/sector_prices.csv` reproduces the numbers, compare `prices_csv_sha256` in the JSON):

```bash
python run.py
```

*To force a fresh data download from Yahoo Finance ignoring the local disk cache (numbers will then differ from Section 8):*

```bash
python run.py --no-cache
```

### Step 3: Verify & Test

Run the fast offline README-sync check and the test suite (both run in GitHub Actions CI):

```bash
python run.py --check
python -m pytest -q
```

### Step 4: Start FastAPI Server

Launch the REST service:

```bash
uvicorn api:app --reload --port 8000
```

- API Base URL: **`http://localhost:8000`**
- Interactive Swagger UI: **`http://localhost:8000/docs`**

---

## 11. API Reference

### Endpoints

| Method | Endpoint | Description | Sample Output |
|---|---|---|---|
| `GET` | `/` | Health check & service info | `{"status": "ok", "service": "nifty-sector-rotation"}` |
| `GET` | `/signals/current` | Last completed month-end allocation (non-zero weights; key order may vary) | `{"month": "2026-10-31", "allocation": {"Pharma": 0.333333, "IT": 0.333333, "Bank": 0.333333}}` |
| `GET` | `/backtest/summary` | The `backtest` section of `outputs/run_summary.json` (metrics in percent) | `{"first_day": "2015-02-02", "last_day": "2026-11-27", "n_days": 2909, "strategy": {"CAGR": 11.12, "Sharpe": 0.33, ...}, "benchmark": {"CAGR": 9.45, "Sharpe": 0.25, ...}, ...}` |

---

## 12. Connected Portfolio Projects

- [Nifty Time Series](https://github.com/RaajitSingh1306/Nifty-Time-Series)
- [Finance KPI](https://github.com/RaajitSingh1306/Finance_Kpi)
- [Volatility Intelligence Platform](https://github.com/RaajitSingh1306/volatility-intelligence-platform)

---

## 13. Limitations & Known Issues

- **Equal Allocation Assumption**: Selected top 3 sectors receive an equal 33.33% portfolio weight, ignoring risk-parity or inverse-volatility weighting across sectors with diverse risk profiles (e.g. Metal vs FMCG).
- **Fixed Monthly Rebalancing**: Allocations adjust only on the final trading day of each month; sharp mid-month macro shocks cannot trigger emergency rebalancing.
- **Execution at Close**: Backtest assumes execution at market close, omitting intraday bid-ask spread friction and cash drag.
- **Heuristic Momentum Weights**: Lookback weights (10% 1M, 25% 3M, 40% 6M, 25% 12M) are heuristic: not tuned, not tested out-of-sample, and sensitivity to top-N, weights and the vol threshold has not been run.
- **Daily-rebalanced weights**: the backtest holds target weights constant every day (no drift); costs are charged only when the monthly targets change.
- **Single period, single parameter set**: no walk-forward re-estimation and no statistical test of the 1.67 pt CAGR gap; the strategy's drawdown is deeper than the benchmark's.
- **Price indices only**: sector and benchmark series exclude dividends; ETF tracking error, impact cost and slippage are not modelled.
- **Unfinished final month**: dropped by `features.py`; the signal shown is the last completed month-end (2026-10-31) until November closes.
- **Two entry points**: `python run.py` is the source of truth; `python backtest.py` re-runs the backtest on its own and writes `data/backtest_summary.csv`, which nothing reads.

---

## 14. Roadmap / Future Expansion

- [ ] **Risk-Parity Weighting**: Add inverse-volatility and hierarchical risk parity (HRP) allocation options across selected sectors.
- [ ] **VIP Regime Integration**: Directly connect to VIP's `/current` regime endpoint to scale gross exposure down during high-volatility regimes.
- [ ] **Bayesian Weight Optimization**: Calibrate momentum lookback weights using Bayesian optimization with walk-forward cross-validation.
- [ ] **Broker API Integration**: Integrate Zerodha Kite Connect / Dhan APIs for automated one-click sector ETF basket rebalancing.

---

## 15. License & Disclaimer

### License
This project is licensed under the [MIT License](LICENSE).

### Disclaimer
This software is intended strictly for quantitative research, backtesting education, and portfolio analytics. It does not constitute investment advice.
