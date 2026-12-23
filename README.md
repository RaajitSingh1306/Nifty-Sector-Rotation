# Nifty Sector Rotation — Quantitative Momentum Strategy

**Status:** Working   ·   **Demo:** none (local FastAPI service `api.py` reading `outputs/run_summary.json`)   ·   **Repo:** [GitHub](https://github.com/RaajitSingh1306/Nifty-Sector-Rotation)

Backtests a monthly cross-sectional momentum strategy across 9 Nifty sector indices with a 45% 21-day volatility risk gate against equal-weight-all-9, no-gate momentum, and Nifty 50 buy-and-hold (`2015-02-02` to `2026-11-27`, `11.82` yrs, `R_f = 6.5%`). **Key finding (null result):** plain equal-weight across all 9 sectors beats the strategy (**11.66% CAGR**, Sharpe `0.37`, Max DD `-40.49%` vs **11.12%**, Sharpe `0.33`, Max DD `-45.11%`), removing the volatility gate raises CAGR to **12.04%**, and the Sharpe difference vs Nifty 50 (`+0.08`) is not statistically significant (`95%` bootstrap CI includes `0`).

## Problem

Indian equity allocators want a systematic, rules-based way to rotate capital toward stronger sectors and avoid crisis-level volatility without discretionary market timing. This project supports **monthly sector-allocation backtesting and signal inspection**.

## Dataset

- **Source:** Yahoo Finance (`yfinance`) adjusted daily closes for 9 NSE sector indices + `^NSEI` benchmark, cached in `data/sector_prices.csv`.
- **Size & time range:** `2014-01-01` to `2026-11-27` (`2,909` backtest trading sessions from `2015-02-02`).
- **Target:** Monthly portfolio weight allocation (top 3 qualifying sectors, equal 33.33% weight).
- **License:** Yahoo Finance public market data terms.

## Data transformations

- **Cache validation** (`data.py`): requires ≥1,000 rows per sector before caching; replaced missing/partial Yahoo symbols (`^CNXBANK` → `^NSEBANK`, dropped `^CNXMEDIA`).
- **Momentum score** (`features.py`): weighted composite `0.10·R_1m + 0.25·R_3m + 0.40·R_6m + 0.25·R_12m` with a **21-day realized volatility gate** (`σ_21d ≤ 45%` annualized).
- **Leakage & look-ahead checks:** Month-end signals take effect on the **next trading day** (verified with a one-hot shift test), and the final unfinished calendar month is dropped.

## Data limitations

- **Survivorship & index coverage:** Uses 9 current sector indices (`^CNXMEDIA` dropped due to missing Yahoo history) and excludes dividends (price indices).
- **Heuristic weights:** The 10/25/40/25 momentum weights and 45% vol gate were chosen heuristically, not out-of-sample optimized.
- **No tax/impact model:** Assumes flat 10 bps one-way turnover cost and daily-rebalanced target weights between month-ends.

## Approach

- **Baseline:** Nifty 50 (`^NSEI`) buy-and-hold.
- **Strategy:** Top-3 equal-weight cross-sectional momentum with volatility gating (`strategy.py`, `backtest.py`).
- **Why chosen:** Simple, transparent, zero ML overfitting risk, and directly comparable to `Finance_KPI` return/risk formulas.

## System design and implementation

```mermaid
flowchart LR
    A[Yahoo Finance<br/>9 Sectors + ^NSEI] --> B[Cache & Validate<br/>data.py]
    B --> C[Momentum & Vol Gate<br/>features.py / strategy.py]
    C --> D[Vectorized Backtest<br/>backtest.py]
    D --> E[outputs/run_summary.json]
    E --> F[FastAPI Service<br/>api.py]
```

| Layer | Stack |
| --- | --- |
| Pipeline & Backtest | Python, pandas, numpy, yfinance, matplotlib |
| Serving & Tests | FastAPI, uvicorn, pytest, GitHub Actions CI (`run.py --check`) |

## Repository layout

```text
Nifty Sector Rotation/
├── data.py, features.py, strategy.py, backtest.py  # Core pipeline modules
├── run.py         # Offline backtest runner & --check verifier
├── api.py         # FastAPI reading outputs/run_summary.json
├── data/          # Cached sector_prices.csv & monthly_weights.csv
├── outputs/       # run_summary.json & generated charts
└── tests/         # Offline unit & README sync tests (test_rotation.py)
```

## How to run

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Offline check & unit tests (matches CI)
python run.py --check
python -m pytest -q

# 3. Re-run backtest from cached CSV
python run.py

# 4. Serve API
uvicorn api:app --port 8000
```

**Expected output:** `run.py --check` prints `PASS: Nifty Sector Rotation README.md matches outputs/run_summary.json.`

## Results and findings

<!-- RESULTS:START -->
### Backtest Performance Comparison (2015-02-02 to 2026-11-27, 11.82 yrs, $R_f = 6.5\%$)

| Metric | Momentum + Vol Gate | All 9 Equal Weight | Momentum (No Gate) | Nifty 50 B&H |
|---|:---:|:---:|:---:|:---:|
| **CAGR** | **11.12%** | 11.66% | 12.04% | 9.45% |
| **Annualized Sharpe ($R_f=6.5\%$)** | 0.33 | 0.37 | 0.37 | 0.25 |
| **Sortino (full-sample downside)** | 0.43 | 0.50 | 0.49 | 0.34 |
| **Max Drawdown** | -45.11% | -40.49% | -45.11% | -38.44% |
| **Calmar** | 0.25 | 0.29 | 0.27 | 0.25 |
| **Monthly Win Rate (compounded)** | 59.2% | 59.9% | 59.9% | 56.3% |
| **Total Return** | 247.4% | 268.0% | 283.0% | 190.7% |
| **Monthly Turnover** | 54.0% two-way (27.0% one-way) | n/a | n/a | n/a |

### Key Quantitative Findings

- **Null result vs. equal weight and Nifty 50:** Plain equal-weight across all 9 sectors delivered **11.66% CAGR** (Sharpe `0.37`, Max DD `-40.49%`), beating the momentum + vol-gate strategy (**11.12% CAGR**, Sharpe `0.33`, Max DD `-45.11%`; delta `-0.54` pts/yr, Sharpe `-0.04`, 95% block-bootstrap CI `[-0.33, 0.27]`).
- **Volatility gate ablation:** Removing the 45% 21-day volatility gate improved CAGR from **11.12%** to **12.04%** (Sharpe `0.37`, Max DD `-45.11%`).
- **Vs. Nifty 50 B&H:** The strategy beat Nifty 50 (`9.45%` CAGR, Sharpe `0.25`) by `+1.67` pts/yr, but the Sharpe difference (`+0.08`) is **not statistically significant** (95% circular block-bootstrap CI `[-0.27, 0.44]`). The edge over Nifty 50 comes from broad sector exposure, not momentum or the volatility gate.
- Latest completed month-end allocation (`2026-10-31`): `Bank: 0.3333, Pharma: 0.3333, IT: 0.3333`.
- The 45% 21-day volatility gate flagged `28` of `1278` sector-months (`5` in top-3).
- Provenance: generated from `outputs/run_summary.json` (`2026-12-23T05:29:14+00:00`, Python `3.15.2`, pandas `3.1.1`, numpy `2.5.5`, cached 9 sectors + `^NSEI` `2014-01-01` to `2026-11-27`, SHA-256 `55e149cac7ed`).

### Claim Table

| Claim | Evidence file | Caveat |
|---|---|---|
| Plain equal-weight all-9 sectors (11.66% CAGR, Sharpe 0.37, Max DD -40.49%) beats the momentum + vol-gate strategy (11.12% CAGR, Sharpe 0.33, Max DD -45.11%) | `outputs/run_summary.json`, `backtest.py` | Price indices exclude dividends; single fixed rule |
| Sharpe difference vs Nifty 50 (+0.08) has 95% block-bootstrap CI [-0.27, 0.44] (includes 0) | `outputs/run_summary.json`, `backtest.py` | 2,000 circular block resamples (block length 20 sessions) |
| Metrics follow `Finance_KPI` reference formulas (calendar-year CAGR, full-sample Sortino 0.43, compounded monthly win rate 59.2%) | `backtest.py`, `tests/test_rotation.py` | Daily-rebalanced target weights between month-end signals; 10 bps one-way turnover cost |
| Offline cached `^NSEI` + tracked `current_allocation` prevent fresh-clone HTTP 503 on `/signals/current` | `data/sector_prices.csv`, `outputs/run_summary.json`, `api.py` | Final unfinished calendar month dropped until month-end close |
<!-- RESULTS:END -->

**What didn't work / trade-offs:**
- **Momentum and vol gate do not beat equal weight:** Plain equal-weight across all 9 sectors achieves higher CAGR, higher Sharpe, and shallower drawdown than the momentum + vol-gate strategy.
- **Drawdown:** Deeper max drawdown (`-45.11%`) than Nifty 50 (`-38.44%`) and equal-weight-9 (`-40.49%`) despite the 45% vol gate.

## Project limitations

- **Single fixed rule:** No walk-forward parameter tuning; heuristic 10/25/40/25 weights.
- **Price indices only:** Excludes dividends and Indian capital-gains/STT taxes.

## Possible upgrades

1. **Compare inverse-volatility weighting** vs equal 33.33% weights.
2. **Include total-return indices (TRI)** and realistic STT/brokerage/tax drag.
3. **Add cash/trend filter** (e.g., `^NSEI` 200-DMA) to evaluate drawdown reduction.
4. **Expand universe** to Nifty thematic/factor indices once clean long histories are available.

## License

[MIT License](LICENSE). Research code, not investment advice.
