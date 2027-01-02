"""Inventory scenarios and purchase-order exports."""

from __future__ import annotations

import csv
import io
import sys

from ..core.config import ROOT_DIR
from ..repositories.data_store import DatasetSnapshot, json_safe, records, store
from ..schemas.inventory import ScenarioRequest

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml.src.inventory import calculate_inventory_metrics, summarize

PO_COLUMNS = ["sku_key", "store_id", "store_name", "product_id", "product_name", "category",
              "abc_class", "health_status", "current_stock", "rop", "safety_stock",
              "days_to_stockout", "suggested_order_qty", "unit_cost", "estimated_order_cost",
              "lead_time_days", "recommended_action"]
IMPACT_COLS = ["safety_stock", "rop", "days_to_stockout", "health_status", "suggested_order_qty"]


def simulate_scenario(request: ScenarioRequest, snapshot: DatasetSnapshot | None = None) -> dict:
    """Recalculate a filtered snapshot without mutating cached frames."""
    active = snapshot or store
    metadata = active.frames["sku_metadata"].copy()
    for column in ("sku_key", "store_id", "category"):
        value = getattr(request, column)
        if value is not None:
            metadata = metadata[metadata[column] == value].copy()
    forecasts = active.frames["demand_forecasts"]
    forecasts = forecasts[forecasts["sku_key"].isin(metadata["sku_key"])].copy()
    if metadata.empty:
        raise KeyError("No SKUs match the scenario filters")
    baseline = calculate_inventory_metrics(metadata.copy(), forecasts=forecasts.copy())
    simulated = calculate_inventory_metrics(
        metadata.copy(), service_level=request.service_level, lead_time_shift=request.lead_time_shift,
        demand_multiplier=request.demand_multiplier, holding_cost_rate_override=request.holding_cost_rate,
        forecasts=forecasts.copy())
    metrics = active.reports.get("model_metrics", {
        "best_model": "unknown", "metrics": {"unknown": {"forecast_accuracy_pct": None}}})
    before = summarize(baseline, .95, metrics)
    after = summarize(simulated, request.service_level, metrics)
    numeric_keys = [k for k, v in before.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
                    and isinstance(after.get(k), (int, float))]
    deltas = {k: round(after[k] - before[k], 2) for k in numeric_keys}
    left = baseline.set_index("sku_key")
    right = simulated.set_index("sku_key")
    impacts = []
    for key in left.index:
        a, b = left.loc[key], right.loc[key]
        score = (int(a["health_status"] != b["health_status"]),
                 abs(b["suggested_order_qty"] - a["suggested_order_qty"]),
                 abs(b["rop"] - a["rop"]))
        impacts.append({"sku_key": key, "product_name": a["product_name"], "_score": score,
                        "before": {col: a[col] for col in IMPACT_COLS},
                        "after": {col: b[col] for col in IMPACT_COLS}})
    impacts.sort(key=lambda row: row["_score"], reverse=True)
    for row in impacts:
        del row["_score"]
    return json_safe({"baseline_kpis": before, "simulated_kpis": after, "deltas": deltas,
                      "health_count_comparison": {key: {"before": count, "after": after["health_counts"][key]}
                                                  for key, count in before["health_counts"].items()},
                      "impacted_skus": impacts[:15]})


def purchase_order_csv(include_low_stock: bool, store_id: str | None, snapshot: DatasetSnapshot | None = None) -> str:
    """Build an actionable purchase order in memory."""
    active = snapshot or store
    data = active.frames["inventory_recommendations"]
    statuses = ["Stockout Risk"] + (["Low Stock"] if include_low_stock else [])
    data = data[data["health_status"].isin(statuses) & (data["suggested_order_qty"] > 0)].copy()
    if store_id is not None:
        data = data[data["store_id"] == store_id].copy()
    data["estimated_order_cost"] = (data["suggested_order_qty"] * data["unit_cost"]).round(2)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=PO_COLUMNS)
    writer.writeheader()
    for row in records(data[PO_COLUMNS]):
        writer.writerow(row)
    return stream.getvalue()
