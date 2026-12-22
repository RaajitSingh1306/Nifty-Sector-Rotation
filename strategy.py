"""
strategy.py — Nifty Sector Rotation Strategy
"""

import pandas as pd

TOP_N = 3
VOL_THRESHOLD = 0.45
EQUAL_WEIGHT = True  # True = 1/N equal weight; False = composite-score-proportional weight


def _compute_weights_map(selected_df: pd.DataFrame, equal_weight: bool = EQUAL_WEIGHT) -> dict[str, float]:
    """Compute equal or composite-score-proportional weights for selected sectors."""
    if selected_df.empty:
        return {}
    if equal_weight:
        equal_w = 1.0 / len(selected_df)
        return {str(sector): round(equal_w, 6) for sector in selected_df["sector"].tolist()}
    scores = selected_df.set_index("sector")["composite"].clip(lower=1e-6).astype(float)
    total = float(scores.sum())
    return {str(sector): round(float(score / total), 6) for sector, score in scores.items()}


def generate_signals(
    signals_df: pd.DataFrame,
    top_n: int = TOP_N,
    vol_threshold: float = VOL_THRESHOLD,
    equal_weight: bool = EQUAL_WEIGHT,
) -> pd.DataFrame:
    """Return wide monthly weights DataFrame (index=month-end date, columns=sectors)."""
    rows = []
    sectors = signals_df["sector"].unique()

    for date, group in signals_df.groupby("date"):
        if vol_threshold and "vol_21d" in group.columns:
            group = group[group["vol_21d"].notna() & (group["vol_21d"] <= vol_threshold)]

        selected = group.nsmallest(top_n, "rank")
        weight_map = _compute_weights_map(selected, equal_weight=equal_weight)
        row = {"date": date}
        for sector in sectors:
            row[sector] = weight_map.get(sector, 0.0)
        rows.append(row)

    weights = pd.DataFrame(rows).set_index("date")
    weights.index = pd.to_datetime(weights.index)
    return weights


def get_current_allocation(
    signals_df: pd.DataFrame,
    top_n: int = TOP_N,
    vol_threshold: float = VOL_THRESHOLD,
    equal_weight: bool = EQUAL_WEIGHT,
) -> dict:
    """Return the latest completed month-end sector allocation as a dict."""
    latest_date = signals_df["date"].max()
    latest = signals_df[signals_df["date"] == latest_date].copy()

    if vol_threshold and "vol_21d" in latest.columns:
        excluded = latest[latest["vol_21d"].isna() | (latest["vol_21d"] > vol_threshold)]["sector"].tolist()
        latest = latest[latest["vol_21d"].notna() & (latest["vol_21d"] <= vol_threshold)]
    else:
        excluded = []

    selected = latest.nsmallest(top_n, "rank")
    weight_map = _compute_weights_map(selected, equal_weight=equal_weight)
    top_records = selected[["sector", "composite", "mom_1m", "mom_3m", "mom_6m", "rank", "vol_21d"]].to_dict(orient="records")
    for record in top_records:
        record["weight"] = weight_map.get(record["sector"], 0.0)

    return {
        "date": str(latest_date.date()),
        "top_n": top_n,
        "equal_weight": equal_weight,
        "selected": top_records,
        "weights": weight_map,
        "excluded_high_vol": excluded,
        "weight_per_sector": round(1 / len(top_records), 4) if (equal_weight and top_records) else None,
    }


def print_allocation(allocation: dict):
    """Pretty-print the selected sectors and excluded high-volatility sectors."""
    print(f"\n-- Sector Rotation Signal — {allocation['date']} --")
    if allocation.get("excluded_high_vol"):
        print(f"   Excluded (high vol): {', '.join(allocation['excluded_high_vol'])}")
    for entry in allocation["selected"]:
        print(
            f"   #{entry['rank']:2d}  {entry['sector']:<10}  w={entry.get('weight', 0)*100:5.1f}%  "
            f"composite={entry['composite']:.3f}  vol={entry.get('vol_21d') or 0:.2f}"
        )
