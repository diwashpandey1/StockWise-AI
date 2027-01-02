"""Read-only analytics views over the processed snapshot."""

from __future__ import annotations

from ..repositories.data_store import DatasetSnapshot, json_safe, records, store


def abc_analysis(snapshot: DatasetSnapshot | None = None) -> dict:
    """Aggregate revenue and inventory by observed ABC class."""
    active = snapshot or store
    data = active.frames["inventory_recommendations"]
    total = float(data["total_revenue"].sum())
    tiers = []
    for tier in ("A", "B", "C"):
        group = data[data["abc_class"] == tier]
        revenue = float(group["total_revenue"].sum())
        tiers.append({"abc_class": tier, "sku_count": len(group), "total_revenue": revenue,
                      "revenue_share_pct": round(revenue / total * 100, 2) if total else 0.,
                      "inventory_value": round(float(group["stock_value"].sum()), 2),
                      "stockout_risk_count": int(group["health_status"].eq("Stockout Risk").sum())})
    ranked = data.sort_values(["total_revenue", "sku_key"], ascending=[False, True]).copy()
    ranked["cumulative_revenue_pct"] = ranked["total_revenue"].cumsum() / total * 100 if total else 0.
    return json_safe({"tiers": tiers, "pareto": records(ranked[
        ["sku_key", "product_id", "product_name", "total_revenue", "cumulative_revenue_pct"]])})


def dashboard(snapshot: DatasetSnapshot | None = None) -> dict:
    """Assemble dashboard KPIs and model comparison data."""
    active = snapshot or store
    summary = active.reports["inventory_summary"]
    counts = summary["health_counts"]
    kpis = {key: summary[key] for key in ("total_skus", "total_inventory_value", "at_risk_skus",
            "dead_stock_capital", "overstock_capital", "total_idle_capital",
            "total_suggested_order_units", "total_suggested_order_cost")}
    kpis.update({"low_stock_skus": counts.get("Low Stock", 0), "overstock_skus": counts.get("Overstock", 0),
                 "dead_stock_skus": counts.get("Dead Stock", 0), "healthy_skus": counts.get("Healthy", 0)})
    metrics = active.reports.get("model_metrics", {})
    name = metrics.get("best_model")
    scores = metrics.get("metrics", {})
    best = scores.get(name, {})
    model = {"model_name": name, "accuracy_pct": best.get("forecast_accuracy_pct"),
             "rmse": best.get("rmse"), "mae": best.get("mae"), "r2": best.get("r2"),
             "baseline_comparisons": metrics.get("rmse_improvement_pct", {}),
             "metrics": scores, "active_rows_comparison": metrics.get("active_rows_comparison", {}),
             "is_partial_benchmark": active.is_partial_benchmark}
    return json_safe({"kpis": kpis, "health_breakdown": counts, "abc_summary": abc_analysis(active)["tiers"],
                      "model_summary": model, "forecast_summary": active.reports["forecast_summary"],
                      "top_features": metrics.get("top_features", [])})


def products(search: str | None = None, category: str | None = None, store_id: str | None = None,
             abc_class: str | None = None, health_status: str | None = None,
             sort_by: str = "sku_key", sort_order: str = "asc", limit: int = 100, offset: int = 0,
             snapshot: DatasetSnapshot | None = None) -> dict:
    """Filter and paginate product recommendations."""
    active = snapshot or store
    base = active.frames["inventory_recommendations"]
    filters = {key: sorted(base[col].dropna().astype(str).unique().tolist())
               for key, col in (("stores", "store_id"), ("categories", "category"),
                                ("abc_classes", "abc_class"), ("health_statuses", "health_status"))}
    if sort_by not in base.columns or sort_order not in ("asc", "desc"):
        raise ValueError("Invalid sort_by or sort_order")
    data = base
    for col, value in (("category", category), ("store_id", store_id),
                       ("abc_class", abc_class), ("health_status", health_status)):
        if value is not None:
            data = data[data[col] == value]
    if search:
        match = data[["sku_key", "product_id", "product_name", "store_name"]].astype(str).apply(
            lambda col: col.str.contains(search, case=False, regex=False)).any(axis=1)
        data = data[match]
    total = len(data)
    data = data.sort_values(sort_by, ascending=sort_order == "asc", na_position="last")
    return {"items": records(data.iloc[offset:offset + limit]), "total": total, "filters": filters}


def stockout_risk(snapshot: DatasetSnapshot | None = None) -> dict:
    """Return prioritized reorder and excess inventory lists."""
    active = snapshot or store
    data = active.frames["inventory_recommendations"]
    urgent = data[data["health_status"].isin(["Stockout Risk", "Low Stock"])].copy()
    urgent["_priority"] = urgent["health_status"].map({"Stockout Risk": 0, "Low Stock": 1})
    urgent = urgent.sort_values(["_priority", "days_to_stockout", "total_revenue"],
                                ascending=[True, True, False], na_position="last").drop(columns="_priority")
    excess = data[data["health_status"].isin(["Dead Stock", "Overstock"])].sort_values("idle_capital", ascending=False)
    return json_safe({"urgent_reorders": records(urgent), "excess_inventory": records(excess),
                      "summary": {"urgent_count": len(urgent), "excess_count": len(excess),
                                  "suggested_order_units": int(urgent["suggested_order_qty"].sum()),
                                  "idle_capital": round(float(excess["idle_capital"].sum()), 2)}})


def product_forecast(sku_key: str, history_days: int, snapshot: DatasetSnapshot | None = None) -> dict:
    """Combine inventory, historical sales, forecasts, and evaluation overlays."""
    active = snapshot or store
    data = active.frames["inventory_recommendations"]
    match = data[data["sku_key"] == sku_key]
    if match.empty:
        raise KeyError(f"Unknown SKU: {sku_key}")
    product = records(match)[0]
    history = active.frames["featured_sales"]
    history = history[history["sku_key"] == sku_key].sort_values("date").tail(history_days)
    future = active.frames["demand_forecasts"]
    future = future[future["sku_key"] == sku_key].sort_values("horizon_day")
    comparison = []
    if "test_predictions" in active.frames:
        test = active.frames["test_predictions"]
        test = test[test["sku_key"] == sku_key].sort_values("date").rename(
            columns={"units_sold": "actual", "best_model_pred": "predicted", "baseline_ma28_pred": "baseline_ma28"})
        comparison = records(test[["date", "actual", "predicted", "baseline_ma28"]])
    sku_metrics = None
    if "sku_metrics" in active.frames:
        scores = active.frames["sku_metrics"]
        rows = records(scores[scores["sku_key"] == sku_key])
        sku_metrics = rows[0] if rows else None
    return {"product": product, "history": records(history[["date", "units_sold", "promotion", "price"]]),
            "forecast": records(future[["date", "horizon_day", "predicted_demand", "lower_bound", "upper_bound"]]),
            "test_comparison": comparison, "sku_metrics": sku_metrics,
            "model_info": {"model_name": active.reports.get("model_metrics", {}).get("best_model"),
                           "is_partial_benchmark": active.is_partial_benchmark},
            "is_dormant_warning": product["recent_60d_units_sold"] == 0}
