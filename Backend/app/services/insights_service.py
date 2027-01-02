"""Supply-chain chart calculations over a processed snapshot."""

import pandas as pd

from ..repositories.data_store import json_safe, records
from .custom_metrics import preset_metrics


def discount_band(value):
    if value <= 0:
        return "0%"
    if value <= 5:
        return "0\u20135%"
    if value <= 10:
        return "5\u201310%"
    if value <= 20:
        return "10\u201320%"
    return "20%+"


def daily_groups(history):
    """Compact daily aggregates for the demo chart export."""
    data = history.copy()
    data["revenue"] = data["units_sold"] * data["price"]
    data["band"] = data["discount"].fillna(0).map(discount_band)
    result = []
    for (date, store_id, category), group in data.groupby(["date", "store_id", "category"], dropna=False):
        x, y = group["discount"].fillna(0), group["units_sold"]
        bands = [[band, float(rows["units_sold"].sum()), len(rows)]
                 for band, rows in group.groupby("band")]
        result.append([str(date)[:10], str(store_id), str(category), float(y.sum()),
                       float(group["revenue"].sum()), float(group["price"].sum()), len(group),
                       float(x.sum()), float((x*x).sum()), float((y*y).sum()), float((x*y).sum()), bands])
    return json_safe(result)


def build_insights(frames, days=90, store_id=None, category=None, start_date=None, end_date=None):
    """Calculate chart series for a selected snapshot and date window."""
    if not 14 <= days <= 730:
        raise ValueError("days must be between 14 and 730")
    history = frames["featured_sales"].copy()
    skus = frames["inventory_recommendations"].copy()
    latest = pd.to_datetime(history["date"]).max()
    history["_date"] = pd.to_datetime(history["date"])
    if start_date and end_date and pd.Timestamp(start_date) > pd.Timestamp(end_date):
        raise ValueError("start_date must be on or before end_date")
    if start_date or end_date:
        if start_date:
            history = history[history["_date"] >= pd.Timestamp(start_date)]
        if end_date:
            history = history[history["_date"] < pd.Timestamp(end_date) + pd.Timedelta(days=1)]
    else:
        history = history[history["_date"] >= latest - pd.Timedelta(days=days - 1)]
    for col, value in (("store_id", store_id), ("category", category)):
        if value:
            history = history[history[col] == value]
            skus = skus[skus[col] == value]
    history = history.copy()
    history["revenue"] = history["units_sold"] * history["price"]
    trend = history.groupby("date").agg(units_sold=("units_sold", "sum"),
                                        revenue=("revenue", "sum"), avg_price=("price", "mean")).reset_index()
    timeline = skus[(skus["recent_60d_units_sold"] > 0) & skus["days_to_stockout"].between(0, 60)]
    timeline = timeline.sort_values("days_to_stockout")[["sku_key", "product_name", "store_id",
                                                        "days_to_stockout", "lead_time_days"]]
    scatter = skus[["sku_key", "product_name", "store_id", "category", "abc_class", "health_status",
                    "inventory_turnover", "stock_value", "idle_capital", "total_revenue"]]
    matrix = []
    for (sid, cat), group in skus.groupby(["store_id", "category"]):
        risk = int(group["health_status"].isin(["Stockout Risk", "Low Stock"]).sum())
        matrix.append({"store_id": sid, "store_name": group["store_name"].iloc[0], "category": cat,
                       "sku_count": len(group), "at_risk_count": risk,
                       "dead_stock_count": int(group["health_status"].eq("Dead Stock").sum()),
                       "stockout_pct": 100 * group["health_status"].eq("Stockout Risk").sum() / len(group),
                       "revenue": group["total_revenue"].sum(), "idle_capital": group["idle_capital"].sum()})
    entity_columns = ["sku_key"] if "sku_key" in history else ["store_id", "category"]
    reference = history.groupby(entity_columns)["price"].transform("median")
    history["price_ratio"] = history["price"] / reference.where(reference > 0)
    history["price_ratio"] = history["price_ratio"].replace([float("inf"), float("-inf")], float("nan"))
    if history["price_ratio"].nunique() > 1:
        history["price_band"] = pd.cut(history["price_ratio"], bins=[0, .8, .9, 1., 1.1, float("inf")],
                                       include_lowest=True, labels=["<=0.8", "0.8-0.9", "0.9-1.0", "1.0-1.1", ">1.1"])
        daily = history.groupby(["price_band", "date", *entity_columns], observed=True)["units_sold"].sum()
        bands = daily.groupby(level=0, observed=True).agg(["mean", "size"]).reset_index()
        bands = bands.rename(columns={"mean": "avg_daily_units_sold", "size": "sku_days"})
        bands["price_band"] = bands["price_band"].astype(str)
        elasticity = records(bands)
        note = "Observed SKU-day sales by price relative to each SKU's median. Association only."
    else:
        elasticity = []
        note = "Price variation is unavailable in this selection."
    correlation = history["discount"].corr(history["units_sold"]) if len(history) > 1 else None
    return json_safe({"daily_trend": records(trend), "stockout_timeline": records(timeline),
                      "turnover_scatter": records(scatter), "store_category_matrix": matrix,
                      "price_elasticity": elasticity, "price_elasticity_note": note,
                      "custom_metrics": preset_metrics(history, skus),
                      "discount_correlation": correlation})
