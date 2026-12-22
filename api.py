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
    """Return service health status."""
    return {"status": "ok", "service": "nifty-sector-rotation"}


@app.get("/signals/current")
def current_signals():
    """Return the latest completed month-end sector allocation."""
    if BACKTEST_PATH.exists():
        summary_data = json.loads(BACKTEST_PATH.read_text(encoding="utf-8"))
        current = summary_data.get("current_allocation")
        if current and "month" in current and "allocation" in current:
            return {"month": current["month"], "allocation": current["allocation"]}
    if WEIGHTS_PATH.exists():
        weights = pd.read_csv(WEIGHTS_PATH, index_col=0)
        latest = {sector: float(val) for sector, val in weights.iloc[-1].to_dict().items() if val}
        return {"month": str(weights.index[-1]), "allocation": latest}
    raise HTTPException(503, "Run pipeline first: python run.py")


@app.get("/backtest/summary")
def backtest_summary():
    """Return the saved backtest metrics summary from outputs/run_summary.json."""
    if not BACKTEST_PATH.exists():
        raise HTTPException(503, "Run pipeline first: python run.py")
    summary_data = json.loads(BACKTEST_PATH.read_text(encoding="utf-8"))
    return summary_data["backtest"]
