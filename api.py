"""
api.py — FastAPI endpoints for Nifty Sector Rotation.
Serves current sector allocation from tracked outputs/run_summary.json (with
data/monthly_weights.csv fallback) so a clean clone never returns HTTP 503.
"""
import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
import pandas as pd

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Nifty Sector Rotation API", version="1.1")

WEIGHTS_PATH = ROOT / "data" / "monthly_weights.csv"
BACKTEST_PATH = ROOT / "outputs" / "run_summary.json"


@app.get("/")
def health():
    return {"status": "ok", "service": "nifty-sector-rotation"}


@app.get("/signals/current")
def current_signals():
    if BACKTEST_PATH.exists():
        data = json.loads(BACKTEST_PATH.read_text(encoding="utf-8"))
        cur = data.get("current_allocation")
        if cur and "month" in cur and "allocation" in cur:
            return {"month": cur["month"], "allocation": cur["allocation"]}
    if WEIGHTS_PATH.exists():
        weights = pd.read_csv(WEIGHTS_PATH, index_col=0)
        latest = {k: float(v) for k, v in weights.iloc[-1].to_dict().items() if v}
        return {"month": str(weights.index[-1]), "allocation": latest}
    raise HTTPException(503, "Run pipeline first: python run.py")


@app.get("/backtest/summary")
def backtest_summary():
    if not BACKTEST_PATH.exists():
        raise HTTPException(503, "Run pipeline first: python run.py")
    data = json.loads(BACKTEST_PATH.read_text(encoding="utf-8"))
    return data["backtest"]
