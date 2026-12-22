"""
features.py — Momentum scores, volatility, and correlation features
             for Nifty sector rotation strategy
"""

import numpy as np
import pandas as pd

MOMENTUM_WEIGHTS = {
    "mom_1m": 0.10,
    "mom_3m": 0.25,
    "mom_6m": 0.40,
    "mom_12m": 0.25,
}

MONTHLY_WINDOWS = {"mom_1m": 1, "mom_3m": 3, "mom_6m": 6, "mom_12m": 12}


def realised_vol(prices: pd.DataFrame, window: int = 21) -> pd.DataFrame:
    """Compute annualized rolling volatility from daily log returns."""
    filled = prices.ffill(limit=5)
    log_ret = np.log(filled / filled.shift(1))
    return log_ret.rolling(window).std() * np.sqrt(252)


def rolling_correlation(prices: pd.DataFrame, window: int = 63, date: pd.Timestamp | None = None) -> pd.DataFrame:
    """Compute trailing pairwise log-return correlation matrix ending on `date`."""
    log_ret = np.log(prices / prices.shift(1)).dropna()
    if date is None:
        date = log_ret.index[-1]
    subset = log_ret.loc[:date].tail(window)
    return subset.corr().round(3)


def build_monthly_signals(prices: pd.DataFrame) -> pd.DataFrame:
    """
    Resample to month-end, compute composite momentum per sector.
    Returns long-format DataFrame:
      date | sector | mom_1m | mom_3m | mom_6m | mom_12m | composite | vol_21d | rank
    """
    monthly = prices.resample("ME").last()
    last_day = prices.index[-1]
    if last_day < last_day + pd.offsets.BMonthEnd(0):
        monthly = monthly.iloc[:-1]
    sectors = monthly.columns.tolist()

    mom_raw = {label: np.log(monthly / monthly.shift(window)) for label, window in MONTHLY_WINDOWS.items()}
    ranked = {key: val.rank(axis=1, pct=True) for key, val in mom_raw.items()}
    composite = sum(ranked[key] * weight for key, weight in MOMENTUM_WEIGHTS.items())
    monthly_vol = realised_vol(prices).resample("ME").last()

    rows = []
    for date in composite.index:
        row_comp = composite.loc[date]
        if row_comp.isna().all():
            continue
        for sector in sectors:
            composite_val = row_comp[sector]
            if pd.isna(composite_val):
                continue
            row = {
                "date": date,
                "sector": sector,
                "composite": round(float(composite_val), 4),
                "vol_21d": (
                    round(float(monthly_vol.loc[date, sector]), 4)
                    if date in monthly_vol.index and sector in monthly_vol.columns and not pd.isna(monthly_vol.loc[date, sector])
                    else None
                ),
            }
            for label, mom_df in mom_raw.items():
                val = mom_df.loc[date, sector] if date in mom_df.index else np.nan
                row[label] = round(float(val), 4) if not pd.isna(val) else None
            rows.append(row)

    if not rows:
        return pd.DataFrame(
            columns=["date", "sector", "composite", "vol_21d", "mom_1m", "mom_3m", "mom_6m", "mom_12m", "rank"]
        )

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df["rank"] = df.groupby("date")["composite"].rank(ascending=False, method="first").astype(int)
    return df.sort_values(["date", "rank"]).reset_index(drop=True)
