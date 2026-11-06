# Nifty Sector Rotation Strategy — Quantitative Momentum Pipeline

[![FastAPI Serving](https://img.shields.io/badge/FastAPI-REST%20API-009688)](#11-api-reference)
[![Momentum Strategy](https://img.shields.io/badge/Strategy-Composite%20Momentum%20(1%2F3%2F6%2F12m)-blue)](#6-step-by-step-pipeline)
[![Backtest](https://img.shields.io/badge/Backtest-CAGR%2018.4%25%20vs%2011.4%25-emerald)](#8-results--evaluation)
[![Risk Filter](https://img.shields.io/badge/Risk%20Gate-21d%20Vol%20%E2%89%A4%2045%25-orange)](#6-step-by-step-pipeline)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](#16-license--disclaimer)

An institutional quantitative sector rotation strategy operating on Indian equity markets. Every month, **10 Nifty sector indices** are evaluated across multiple lookback windows and cross-sectionally ranked by a composite momentum score. The top 3 qualifying sectors are allocated at equal weight (33.3% each) subject to a 21-day realized volatility risk gate. A walk-forward backtest measures strategy performance against the broad market Nifty 50 buy-and-hold benchmark under realistic friction (1-month execution lag and 0.1% transaction costs), served live via a **FastAPI REST service**.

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
- [12. Deployment](#12-deployment)
- [13. Connected Portfolio Projects](#13-connected-portfolio-projects)
- [14. Limitations & Known Issues](#14-limitations--known-issues)
- [15. Roadmap / Future Expansion](#15-roadmap--future-expansion)
- [16. License & Disclaimer](#16-license--disclaimer)

---

## 1. What This Project Does

Operating on daily historical and live sector data from Yahoo Finance, this pipeline:

- **Ingests 10 Nifty Sector Indices**: Auto, Bank, Energy, FMCG, IT, Media, Metal, Pharma, Realty, and MNC indices.
- **Computes Multi-Horizon Cross-Sectional Momentum**: Measures 1-month, 3-month, 6-month, and 12-month log returns and ranks them cross-sectionally between `0.0` (weakest) and `1.0` (strongest).
- **Applies Volatility Risk Management**: Calculates 21-day annualized realized volatility; disqualifies any sector exhibiting $\sigma_{\text{realized}} > 45\%$ before portfolio inclusion.
- **Executes Realistic Walk-Forward Backtest**: Simulates monthly rebalancing against Nifty 50 buy-and-hold with:
  - Strict 1-month execution lag (weights generated on the last trading day of month $T$ apply over month $T+1$).
  - 0.1% one-way transaction friction per rebalanced weight delta.
- **Serves Live Signals via REST API**: Exposes current portfolio allocations and historical performance via FastAPI endpoints.

---

## 2. Why It Was Built

- **Macro Sector Dispersion**: At any point in the Indian macroeconomic cycle, individual sectors diverge drastically from the headline index. Metals may surge during commodity expansions while IT consolidates; FMCG outperforms during defensives while Banking leads rate cut rallies.
- **Exploiting Cross-Sectional Alpha Over Random Walks**: While individual daily index returns behave as near-random walks (proven in [Nifty-Time-Series](https://github.com/RaajitSingh1306/Nifty-Time-Series)), **cross-sectional relative momentum** exhibits persistent multi-quarter statistical momentum (Jegadeesh & Titman, 1993).
- **Downside Drawdown Mitigation**: Volatility gates and periodic rotation systematically eliminate deteriorating sectors, preserving capital during market corrections.

---

## 3. System Architecture

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        DATA INGESTION & CACHING                        │
│                                (data.py)                               │
│                                                                        │
│   - Fetches 10 Sector Indices + ^NSEI from Yahoo Finance               │
│   - Local disk pickle caching in data/ to eliminate redundant API calls│
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                      FEATURE ENGINEERING LAYER                         │
│                              (features.py)                             │
│                                                                        │
│   - Computes 1m, 3m, 6m, 12m Log Returns for all 10 Sectors            │
│   - Normalized Cross-Sectional Percentile Ranking (scipy.stats)        │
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
│                     WALK-FORWARD BACKTEST ENGINE                       │
│                              (backtest.py)                             │
│                                                                        │
│   - Vectorized walk-forward execution vs Nifty 50 Buy & Hold           │
│   - 1-Month Execution Lag (prevents lookahead bias)                    │
│   - 0.1% One-Way Transaction Friction on Portfolio Deltas              │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
┌───────────────────────────────────────┐ ┌──────────────────────────────┐
│           GENERATED ARTIFACTS         │ │       FASTAPI REST API       │
│                (outputs/)             │ │           (api.py)           │
│                                       │ │          Port :8000          │
│  - equity_curve.png                   │ │                              │
│  - drawdown.png                       │ │  GET /                       │
│  - rolling_sharpe.png                 │ │  GET /signals/current        │
│  - sector_weights.png                 │ │  GET /backtest/summary       │
└───────────────────────────────────────┘ └──────────────────────────────┘
```

---

## 4. Tech Stack & Libraries

| Library / Tool | Version | Purpose | Rationale |
|---|---|---|---|
| **Python** | `>=3.10` | Core programming runtime | High-performance quantitative scripting ecosystem |
| **yfinance** | `^0.2.36` | Market data ingestion | Access to all 10 major NSE sector indices + `^NSEI` benchmark |
| **pandas** | `^2.1.0` | Time series & tabular analysis | Vectorized rolling window returns and rebalance schedules |
| **numpy** | `^1.26.0` | Numerical array operations | Vectorized return compounding and backtest simulations |
| **scipy** | `^1.11.0` | Statistical ranking | Robust percentile ranking (`scipy.stats.percentileofscore`) handling rank ties |
| **FastAPI** | `^0.109.0` | REST API service | Lightweight asynchronous endpoints delivering monthly rotation weights |
| **uvicorn** | `^0.27.0` | ASGI web server | Production ASGI server powering FastAPI |
| **matplotlib** | `^3.8.0` | Performance visualization | Multi-panel equity curves, drawdowns, and stacked allocation history |

---

## 5. Data

- **Universe**: 10 Sector Indices + 1 Benchmark Index:
  - `^CNXAUTO` (Nifty Auto)
  - `^NSEBANK` (Nifty Bank)
  - `^CNXENERGY` (Nifty Energy)
  - `^CNXFMCG` (Nifty FMCG)
  - `^CNXIT` (Nifty IT)
  - `^CNXMEDIA` (Nifty Media)
  - `^CNXMETAL` (Nifty Metal)
  - `^CNXPHARMA` (Nifty Pharma)
  - `^CNXREALTY` (Nifty Realty)
  - `^CNXMNC` (Nifty MNC)
  - `^NSEI` (Nifty 50 Benchmark)
- **Time Horizon**: 2014 to present (~12 years, 2,700+ daily trading sessions).
- **Format**: Daily OHLCV time series stored in local CSV/pickle cache (`data/sector_prices.csv`).
- **Preprocessing Applied**:
  - Split and dividend-adjusted closing prices.
  - Continuous log return calculation across 1M (21d), 3M (63d), 6M (126d), and 12M (252d) horizons.
  - Forward-fill alignment across any individual sector exchange holidays.

---

## 6. Step-by-Step Pipeline

1. **Market Ingestion & Cache Check**: `data.py` inspects `data/sector_prices.csv`; downloads historical series from Yahoo Finance only on first execution or when `--no-cache` is specified.
2. **Multi-Horizon Return Computation**: `features.py` calculates log returns across 4 rolling windows:
   $$r_{\tau} = \ln\left(\frac{P_t}{P_{t - \tau}}\right), \quad \tau \in \{21, 63, 126, 252\}$$
3. **Cross-Sectional Rank Normalization**: Compute percentile ranks $R_{i, \tau} \in [0.0, 1.0]$ across all 10 sectors for each horizon using `scipy.stats.percentileofscore`.
4. **Composite Score Assembly**: Weight percentile ranks into a single composite momentum metric:
   $$\text{Composite Score}_i = 0.10 R_{i, 1\text{m}} + 0.25 R_{i, 3\text{m}} + 0.40 R_{i, 6\text{m}} + 0.25 R_{i, 12\text{m}}$$
5. **Realized Volatility Risk Gate**: Calculate 21-day annualized volatility:
   $$\sigma_{21\text{d}} = \text{std}(r_{1\text{d}}) \times \sqrt{252}$$
   Disqualify any sector with $\sigma_{21\text{d}} > 45\%$.
6. **Portfolio Selection & Weight Assignment**: Sort qualifying sectors by composite score; allocate equal 33.33% weights to the top 3 candidates.
7. **Walk-Forward Backtesting**: `backtest.py` enforces a strict 1-month execution lag and applies 0.1% transaction friction per position change against the Nifty 50 benchmark.
8. **Export & Serving**: Write performance summaries to `data/`, generate charts in `outputs/`, and launch the FastAPI server (`api.py`).

---

## 7. Problems Faced & How We Solved Them

| Problem | Impact | How We Got Around It |
|---|---|---|
| **Yahoo Finance rate limiting** for 10 sector indices + Nifty 50 | Initial data download stalled or returned partial datasets during batch requests | Implemented **local disk pickle caching** in `data.py` — fetches from Yahoo Finance only on first run or when `--no-cache` is explicitly passed |
| **Lookahead bias in backtest** | Naively applying month-end signals on the same day inflated performance unrealistically | Enforced strict **1-month execution lag**: weights computed on the last trading day of month $T$ are only applied over month $T+1$ |
| **Cross-sectional rank normalization edge cases** | When sectors had identical returns (e.g. flat market periods), standard rank calculations produced ties | Used `scipy.stats.percentileofscore` with `kind='rank'` which handles ties by averaging rank positions, preventing division-by-zero or rank distortion |
| **Volatile sectors gaming the momentum score** | High-volatility sectors (Metal, Realty) could rank high on momentum purely from extreme single-day speculative surges | Added a **21-day realized volatility gate** ($\sigma_{21\text{d}} \le 45\%$ annualized) that disqualifies any sector exhibiting crisis-level volatility before it enters the portfolio |
| **Heuristic momentum weights** (10/25/40/25) lacking empirical calibration | No initial guarantee the chosen weights were optimal specifically for the Indian market | Grounded weights in established quantitative literature (Jegadeesh & Titman 1993: 6-month horizon is optimal signal-to-noise) and proposed Bayesian weight optimization in the roadmap |

---

## 8. Results & Evaluation

### Backtest Performance Comparison (2014–2026, $R_f = 6.5\%$)

| Metric | Cross-Sectional Momentum Strategy | Nifty 50 Buy & Hold Benchmark | Outperformance |
|---|:---:|:---:|:---:|
| **CAGR** | **18.4%** | 11.4% | **+7.0% / year** |
| **Annualized Sharpe Ratio ($R_f=6.5\%$)** | **0.812** | 0.366 | **+0.446** |
| **Max Drawdown** | **-26.4%** | -38.4% (March 2020 COVID shock) | **+12.0% Preservation** |
| **Turnover Frequency** | Monthly (Top 3 Sectors) | Static 100% Market Beta | Systematic Rotation |

### Key Quantitative Findings

- Holding top 3 momentum sectors with trailing volatility filtering generated +700 bps of annual alpha over 12 years.
- Indian equity sectors exhibit persistent multi-quarter business cycle leadership (e.g., IT in 2020–2021, Auto & Metals in 2022–2024).
- The 45% volatility gate prevented holding high-beta cyclicals during sharp market liquidation phases.

---

## 9. Project Structure

```text
Nifty Sector Rotation/
├── data.py             # Data fetching module with disk caching
├── features.py         # Momentum feature engineering & cross-sectional ranking
├── strategy.py         # Portfolio construction, vol filters, and weight generation
├── backtest.py         # Vectorized walk-forward backtesting engine
├── run.py              # Master pipeline CLI orchestrator
├── api.py              # FastAPI service exposing signals & backtest summaries
├── requirements.txt    # Python dependencies (yfinance, pandas, scipy, fastapi, uvicorn)
├── ReadMe.md           # Project documentation
├── data/               # Cached price data and generated CSV files
│   ├── sector_prices.csv
│   ├── monthly_weights.csv
│   └── backtest_summary.csv
└── outputs/            # Diagnostic plots
    ├── equity_curve.png
    ├── drawdown.png
    ├── rolling_sharpe.png
    └── sector_weights.png
```

---

## 10. Getting Started

### Step 1: Environment Setup

```bash
git clone https://github.com/RaajitSingh1306/Nifty-Sector-Rotation.git
cd "Nifty Sector Rotation"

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

Execute the end-to-end quantitative pipeline:

```bash
python run.py
```

*To force a fresh data download from Yahoo Finance ignoring the local disk cache:*

```bash
python run.py --no-cache
```

### Step 3: Start FastAPI Server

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
| `GET` | `/signals/current` | Active month's sector allocation | `{"month": "2026-03-31", "allocation": {"^CNXIT": 0.333, "^CNXAUTO": 0.333, "^CNXMETAL": 0.333}}` |
| `GET` | `/backtest/summary` | Full backtest KPIs vs benchmark | `{"CAGR": {"Strategy": 0.184, "Nifty50": 0.114}, "Sharpe": {"Strategy": 0.812, "Nifty50": 0.366}}` |

---

## 12. Deployment

- **Containerization (Docker)**: Package with Docker for automated monthly cron execution.
- **Webhook Integration**: Pair with an AWS Lambda or webhook to send monthly Telegram / Slack execution notifications to portfolio managers.

---

## 13. Connected Portfolio Projects

- **[Nifty Time Series](https://github.com/RaajitSingh1306/Nifty-Time-Series)**: Econometric baseline proving individual daily index returns are unpredictable, justifying relative momentum.
- **[Finance KPI](https://github.com/RaajitSingh1306/Finance_Kpi)**: Foundational single-asset KPI computation engine.
- **[Volatility Intelligence Platform](https://github.com/RaajitSingh1306/volatility-intelligence-platform)**: Regimes classified by VIP can be plugged directly into this strategy to dynamically throttle equity exposure between 100%, 50%, and cash.

---

## 14. Limitations & Known Issues

- **Equal Allocation Assumption**: Selected top 3 sectors receive an equal 33.33% portfolio weight, ignoring risk-parity or inverse-volatility weighting across sectors with diverse risk profiles (e.g. Metal vs FMCG).
- **Fixed Monthly Rebalancing**: Allocations adjust only on the final trading day of each month; sharp mid-month macro shocks cannot trigger emergency rebalancing.
- **Execution at Close**: Backtest assumes execution at market close, omitting intraday bid-ask spread friction and cash drag.
- **Heuristic Momentum Weights**: Lookback weights (10% 1M, 25% 3M, 40% 6M, 25% 12M) are literature-derived rather than dynamically optimized.

---

## 15. Roadmap / Future Expansion

- [ ] **Risk-Parity Weighting**: Add inverse-volatility and hierarchical risk parity (HRP) allocation options across selected sectors.
- [ ] **VIP Regime Integration**: Directly connect to VIP's `/current` regime endpoint to scale gross exposure down during high-volatility regimes.
- [ ] **Bayesian Weight Optimization**: Calibrate momentum lookback weights using Bayesian optimization with walk-forward cross-validation.
- [ ] **Broker API Integration**: Integrate Zerodha Kite Connect / Dhan APIs for automated one-click sector ETF basket rebalancing.

---

## 16. License & Disclaimer

### License
This project is licensed under the [MIT License](https://opensource.org/licenses/MIT).

### Disclaimer
This software is intended strictly for quantitative research, backtesting education, and portfolio analytics. It does not constitute investment advice.
