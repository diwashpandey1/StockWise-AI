"""Preset business metrics over a selected sales history and inventory snapshot."""

import math
import re

import pandas as pd

PRESET_NAMES = (
    "Total Revenue", "Gross Profit", "Gross Margin %", "Effective Discount %",
    "Price vs Competitor Gap %", "Inventory Value", "Days of Cover",
    "Sell-Through Rate", "Promo Lift Ratio", "Epidemic Demand Impact %",
)


def resolve_column(name, columns, mapping=None):
    """Resolve canonical or source names without requiring exact header casing."""
    normalize = lambda value: re.sub(r"[^a-z0-9]", "", str(value).casefold())
    if name in columns:
        return name
    aliases = {}
    for column in columns:
        aliases.setdefault(normalize(column), column)
    for canonical, source in (mapping or {}).items():
        actual = aliases.get(normalize(canonical)) or aliases.get(normalize(source))
        if actual is not None:
            aliases[normalize(canonical)] = actual
            aliases[normalize(source)] = actual
    return aliases.get(normalize(name))


def preset_metrics(history, inventory, mapping=None):
    """Calculate finite values. Undefined ratios are represented by None."""
    fields = ("date", "sku_key", "units_sold", "price", "unit_cost", "discount",
              "competitor_pricing", "promotion", "epidemic")
    renames = {}
    for field in fields:
        actual = resolve_column(field, history.columns, mapping)
        if actual is not None and actual != field:
            renames[actual] = field
    history = history.rename(columns=renames)

    def ratio(numerator, denominator, scale=1):
        if denominator is None or not math.isfinite(denominator) or denominator == 0:
            return None
        value = numerator / denominator * scale
        return round(float(value), 4) if math.isfinite(value) else None

    def column(name):
        if name not in history:
            return None
        return pd.to_numeric(history[name], errors="coerce")

    units, price = column("units_sold"), column("price")
    result = dict.fromkeys(PRESET_NAMES)
    if units is None or price is None or history.empty:
        return result
    revenue = float((units * price).sum())
    total_units = float(units.sum())
    result["Total Revenue"] = round(revenue, 2)
    cost = column("unit_cost")
    if cost is None and "unit_cost" in inventory and "sku_key" in history and "sku_key" in inventory:
        costs = inventory.drop_duplicates("sku_key").set_index("sku_key")["unit_cost"]
        cost = pd.to_numeric(history["sku_key"].map(costs), errors="coerce")
    if cost is not None and cost.notna().all():
        profit = revenue - float((units * cost).sum())
        result["Gross Profit"] = round(profit, 2)
        result["Gross Margin %"] = ratio(profit, revenue, 100)
    discount = column("discount")
    if discount is not None:
        result["Effective Discount %"] = ratio(float((units * price * discount).sum()), revenue)
    competitor = column("competitor_pricing")
    if competitor is not None:
        competitor_revenue = float((units * competitor).sum())
        result["Price vs Competitor Gap %"] = ratio(revenue - competitor_revenue, competitor_revenue, 100)
    stock = None
    if "current_stock" in inventory:
        stock = float(pd.to_numeric(inventory["current_stock"], errors="coerce").sum())
    if "stock_value" in inventory:
        result["Inventory Value"] = round(float(inventory["stock_value"].sum()), 2)
    days = pd.to_datetime(history["date"], errors="coerce").dt.normalize().nunique() if "date" in history else 0
    if stock is not None and days:
        result["Days of Cover"] = ratio(stock, total_units / days)
        result["Sell-Through Rate"] = ratio(total_units, total_units + stock, 100)
    for field, label, scale in (("promotion", "Promo Lift Ratio", 1),
                                ("epidemic", "Epidemic Demand Impact %", 100)):
        flag = column(field)
        if flag is None:
            continue
        baseline = units[flag == 0].mean()
        event = units[flag > 0].mean()
        if pd.notna(baseline) and pd.notna(event):
            result[label] = ratio(event if scale == 1 else event - baseline, baseline, scale)
    return result
