"""Calculate inventory recommendations from current stock and daily forecasts."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = ROOT / "Data" / "processed"
STATUSES = ("Dead Stock", "Stockout Risk", "Low Stock", "Overstock", "Healthy")
TURNOVER_NOTE = "Annualized last 90 days of units sold divided by max(current stock, 1)."


def calculate_inventory_metrics(df: pd.DataFrame, service_level: float = .95,
                                lead_time_shift: int = 0, demand_multiplier: float = 1.,
                                holding_cost_rate_override: float | None = None,
                                forecasts: pd.DataFrame | None = None) -> pd.DataFrame:
    """Calculate recommendations without modifying inputs or reading files."""
    if not 0 < service_level < 1:
        raise ValueError("service_level must be between 0 and 1")
    if not math.isfinite(demand_multiplier) or demand_multiplier < 0:
        raise ValueError("demand_multiplier must be finite and nonnegative")
    if holding_cost_rate_override is not None and (
            not math.isfinite(holding_cost_rate_override) or holding_cost_rate_override < 0):
        raise ValueError("holding cost rate must be finite and nonnegative")
    if forecasts is None:
        raise ValueError("Daily forecasts are required")
    if df["sku_key"].duplicated().any():
        raise ValueError("Duplicate metadata SKU keys")
    if set(df["sku_key"]) != set(forecasts["sku_key"]):
        raise ValueError("Forecast and metadata SKU keys differ")
    z = NormalDist().inv_cdf(service_level)
    result = df.copy()
    groups = {key: group.sort_values("horizon_day") for key, group in forecasts.groupby("sku_key")}
    rows = []
    for _, item in result.iterrows():
        daily = groups[item["sku_key"]]
        if daily["horizon_day"].tolist() != list(range(1, len(daily) + 1)):
            raise ValueError(f"Invalid forecast horizon for {item['sku_key']}")
        values = daily["predicted_demand"].to_numpy(dtype=float) * demand_multiplier
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("Forecasts must be finite and nonnegative")
        lead = max(1, int(round(item["lead_time_days"] + lead_time_shift)))
        avg = float(values[:30].mean())
        lead_demand = float(values[:lead].sum() + max(0, lead - len(values)) * avg)
        dead = item["recent_60d_units_sold"] == 0 and item["current_stock"] > 0
        volatility = 0. if item["recent_60d_units_sold"] == 0 else float(item["recent_30d_std_sales"])
        safety = round(z * volatility * math.sqrt(lead), 1)
        rop = lead_demand + safety
        position = item["current_stock"] + item["pending_units"]
        holding = (item["unit_cost"] * holding_cost_rate_override
                   if holding_cost_rate_override is not None else item["annual_holding_cost"])
        annual = avg * 365
        eoq = math.sqrt(2 * annual * item["ordering_cost"] / holding) if annual > 0 and holding > 0 else 0.
        days = round(item["current_stock"] / avg, 1) if avg > .05 else None
        stockout_date = (pd.Timestamp(item["last_date"]) + pd.Timedelta(days=round(days))
                         if days is not None and days <= 365 else pd.NaT)
        stock_value = round(item["current_stock"] * item["unit_cost"], 2)
        if dead:
            status = "Dead Stock"
        elif avg > .1 and (item["current_stock"] == 0 or
                           (days is not None and days <= max(3., lead * .5)) or position <= lead_demand):
            status = "Stockout Risk"
        elif position <= rop:
            status = "Low Stock"
        elif item["current_stock"] > max(1.5 * rop, avg * 35):
            status = "Overstock"
        else:
            status = "Healthy"
        excess = 0
        if status == "Dead Stock":
            excess = int(item["current_stock"])
        elif status == "Overstock":
            excess = max(0, round(item["current_stock"] - max(1.5 * rop, avg * 25)))
        idle = round(excess * item["unit_cost"], 2)
        qty = math.ceil(max(rop - position, eoq)) if status in ("Stockout Risk", "Low Stock") else 0
        if status == "Stockout Risk":
            action = f"Order {qty} units immediately (stockout in {days}d)"
        elif status == "Low Stock":
            action = f"Reorder {qty} units soon"
        elif status == "Dead Stock":
            action = "Pause orders; run 30–50% clearance markdown or bundle"
        elif status == "Overstock":
            action = "Freeze reordering; promote or discount to clear excess"
        else:
            action = "No action needed; monitor weekly"
        rows.append({"effective_lead_time_days": lead, "avg_forecast_daily_30d": avg,
                     "forecast_total_30d": float(values[:30].sum()),
                     "forecast_total_60d": float(values[:60].sum()),
                     "lead_time_demand": lead_demand, "daily_demand_std": volatility,
                     "safety_stock": safety, "rop": rop, "inventory_position": position,
                     "annual_demand": annual, "effective_holding_cost": holding, "eoq": eoq,
                     "days_to_stockout": days, "projected_stockout_date": stockout_date,
                     "inventory_turnover": round(item["recent_90d_units_sold"] * (365 / 90) /
                                                 max(item["current_stock"], 1.), 2),
                     "stock_value": stock_value, "health_status": status, "excess_units": excess,
                     "idle_capital": idle, "suggested_order_qty": qty, "recommended_action": action})
    derived = pd.DataFrame(rows, index=result.index)
    result = result.drop(columns=derived.columns, errors="ignore").join(derived)
    ranked = result.sort_values(["total_revenue", "sku_key"], ascending=[False, True])
    total = ranked["total_revenue"].sum()
    ranked["revenue_share_pct"] = ranked["total_revenue"] / total * 100 if total else 0.
    ranked["cumulative_revenue_pct"] = ranked["revenue_share_pct"].cumsum()
    cum = ranked["cumulative_revenue_pct"]
    ranked["abc_class"] = np.where((cum <= 80) | (np.arange(len(ranked)) == 0), "A",
                                   np.where(cum <= 95, "B", "C"))
    return ranked.sort_index()


def summarize(result: pd.DataFrame, service_level: float, metrics: dict) -> dict:
    """Create executive KPIs from the same recommendation table."""
    counts = {status: int(result["health_status"].eq(status).sum()) for status in STATUSES}
    abc = {tier: {"sku_count": int(result["abc_class"].eq(tier).sum()),
                  "revenue_share_pct": round(float(result.loc[result["abc_class"].eq(tier), "revenue_share_pct"].sum()), 2)}
           for tier in ("A", "B", "C")}
    capital = result.groupby("health_status")["idle_capital"].sum()
    return {"total_skus": len(result), "total_inventory_value": round(float(result["stock_value"].sum()), 2),
            "health_counts": counts, "at_risk_skus": counts["Stockout Risk"],
            "dead_stock_capital": round(float(capital.get("Dead Stock", 0)), 2),
            "overstock_capital": round(float(capital.get("Overstock", 0)), 2),
            "total_idle_capital": round(float(result["idle_capital"].sum()), 2),
            "total_suggested_order_units": int(result["suggested_order_qty"].sum()),
            "total_suggested_order_cost": round(float((result["suggested_order_qty"] * result["unit_cost"]).sum()), 2),
            "abc_breakdown": abc, "service_level": service_level, "model_name": metrics["best_model"],
            "comparison_complete": metrics.get("comparison_complete"),
            "forecast_accuracy_pct": metrics["metrics"][metrics["best_model"]]["forecast_accuracy_pct"],
            "inventory_turnover_note": TURNOVER_NOTE,
            "order_cost_note": "Suggested units multiplied by unit cost, excluding fixed ordering costs."}


def main() -> None:
    """Read forecast artifacts and write inventory recommendations."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service-level", type=float, default=.95)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    output = PROCESSED_DIR / "partial_training" if args.allow_partial else PROCESSED_DIR
    metadata = pd.read_csv(PROCESSED_DIR / "sku_metadata.csv")
    forecasts = pd.read_csv(output / "demand_forecasts.csv")
    metrics = json.loads((output / "model_metrics.json").read_text(encoding="utf-8"))
    result = calculate_inventory_metrics(metadata, args.service_level, forecasts=forecasts)
    summary = summarize(result, args.service_level, metrics)
    assert len(result) == len(metadata) and result["health_status"].isin(STATUSES).all()
    assert result["abc_class"].isin(["A", "B", "C"]).all()
    required = ["safety_stock", "rop", "eoq", "stock_value", "suggested_order_qty", "inventory_turnover"]
    assert np.isfinite(result[required].to_numpy(dtype=float)).all()
    csv, report = output / "inventory_recommendations.csv", output / "inventory_summary.json"
    result.to_csv(csv, index=False, float_format="%.2f", date_format="%Y-%m-%d")
    report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    for status, sort_col, ascending in (("Stockout Risk", "days_to_stockout", True),
                                         ("Dead Stock", "stock_value", False)):
        print(f"Top 5 {status}")
        print(result[result["health_status"] == status].sort_values(sort_col, ascending=ascending).head(5)[
            ["sku_key", "product_name", "current_stock", sort_col, "suggested_order_qty"]].to_string(index=False))
    for path in (csv, report):
        print(f"{path} | {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
