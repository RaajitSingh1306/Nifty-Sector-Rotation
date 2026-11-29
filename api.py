"""
api.py
------
FastAPI endpoints for P3: Nifty Sector Rotation.

Endpoints:
    GET /signals/current    — current month sector allocation
    GET /backtest/summary   — CAGR, Sharpe, Max DD vs Nifty 50 B&H

Usage:
    uvicorn api:app --reload
"""
import json
from fastapi import FastAPI, HTTPException
from pathlib import Path
import pandas as pd

app = FastAPI(title="Nifty Sector Rotation API", version="1.0")

WEIGHTS_PATH = Path("data/monthly_weights.csv")
BACKTEST_PATH = Path("outputs/run_summary.json")


@app.get("/")
def health():
    return {"status": "ok", "service": "nifty-sector-rotation"}


@app.get("/signals/current")
def current_signals():
    if not WEIGHTS_PATH.exists():
        raise HTTPException(503, "Run pipeline first: python run.py")
    weights = pd.read_csv(WEIGHTS_PATH, index_col=0)
    latest = {k: v for k, v in weights.iloc[-1].to_dict().items() if v}
    return {"month": weights.index[-1], "allocation": latest}


@app.get("/backtest/summary")
def backtest_summary():
    if not BACKTEST_PATH.exists():
        raise HTTPException(503, "Run pipeline first: python run.py")
    with open(BACKTEST_PATH, encoding="utf-8") as f:
        return json.load(f)["backtest"]
