"""Dataset profiling and compute recommendations from in-memory sales tables."""

import hashlib
import json
import re

import numpy as np
import pandas as pd

REQUIRED_FIELDS = ("date", "store_id", "product_id", "units_sold", "price", "inventory_level")

ALIASES = {
    "date": ("date", "sales_date", "transaction_date", "day", "ds"),
    "store_id": ("store_id", "store", "location_id", "location", "branch", "branch_id"),
    "product_id": ("product_id", "sku", "sku_id", "item_id", "item"),
    "units_sold": ("units_sold", "sales", "quantity", "qty", "demand", "units"),
    "price": ("price", "unit_price", "selling_price"),
    "inventory_level": ("inventory_level", "stock", "on_hand", "onhand", "inventory", "stock_on_hand"),
    "product_name": ("product_name", "item_name"),
    "store_name": ("store_name", "branch_name"),
    "category": ("category",),
    "region": ("region",),
    "competitor_pricing": ("competitor_pricing", "competitor_price"),
    "discount": ("discount",),
    "promotion": ("promotion", "promo"),
    "weather_condition": ("weather_condition", "weather"),
    "epidemic": ("epidemic",),
    "unit_cost": ("unit_cost", "cost"),
    "lead_time_days": ("lead_time_days", "lead_time"),
    "ordering_cost": ("ordering_cost",),
    "holding_cost_rate": ("holding_cost_rate",),
}


def canonical_name(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def suggest_mapping(frame):
    """Map canonical fields to original headers where a known alias matches."""
    names = {canonical_name(c): c for c in frame.columns}
    used = set()
    mapping = {}
    for field, aliases in ALIASES.items():
        match = next((names[a] for a in aliases if a in names and names[a] not in used), None)
        if match is not None:
            mapping[field] = match
            used.add(match)
    return mapping


def _clean_mapping(mapping):
    cleaned = {}
    for field, source in (mapping or {}).items():
        if source is None:
            continue
        source_str = str(source)
        if not source_str.strip():
            continue
        cleaned[str(field).strip()] = source_str
    return cleaned


def _clean_defaults(defaults):
    cleaned = {}
    for field, value in (defaults or {}).items():
        if value is None:
            continue
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                continue
            cleaned[str(field).strip()] = stripped
        else:
            cleaned[str(field).strip()] = value
    return cleaned


def _coerce_numeric_scalar(field, value, *, positive=False):
    numeric = pd.to_numeric(value, errors="coerce")
    if not np.isfinite(numeric) or numeric < 0 or (positive and numeric == 0):
        qualifier = "positive" if positive else "nonnegative"
        raise ValueError(f"{field} default must be a finite {qualifier} number")
    return float(numeric)


def profile_dataset(frame, mapping=None, references=None):
    """Summarize schema, entities and dates against supplied comparison tables."""
    mapping = mapping or suggest_mapping(frame)
    references = references or {}
    canonical = frame.rename(columns={source: field for field, source in mapping.items()})
    signature = sorted(canonical_name(c) for c in canonical.columns)
    sample = canonical.head(100).copy()
    sample = sample.reindex(sorted(sample.columns, key=str), axis=1)
    digest = hashlib.sha256((json.dumps(signature) + sample.to_json(
        orient="split", date_format="iso", index=False)).encode()).hexdigest()

    def entities(data):
        if not {"store_id", "product_id"}.issubset(data.columns):
            return set()
        return set(map(tuple, data[["store_id", "product_id"]].dropna().astype(str).to_numpy()))

    def dates(data):
        if "date" not in data:
            return set()
        return set(pd.to_datetime(data["date"], errors="coerce", format="mixed").dropna().dt.date)

    current_entities, current_dates = entities(canonical), dates(canonical)
    overlaps = {}
    for label, reference in references.items():
        other_entities, other_dates = entities(reference), dates(reference)
        union = current_entities | other_entities
        overlaps[label] = {
            "entity_jaccard": len(current_entities & other_entities) / len(union) if union else None,
            "date_overlap_days": len(current_dates & other_dates),
            "date_jaccard": len(current_dates & other_dates) / len(current_dates | other_dates)
            if current_dates | other_dates else None,
        }
    ratio = None
    if {"units_sold", "price"}.issubset(canonical.columns):
        units = pd.to_numeric(canonical["units_sold"], errors="coerce")
        price = pd.to_numeric(canonical["price"], errors="coerce")
        values = (units / price.where(price > 0)).replace([np.inf, -np.inf], np.nan).dropna()
        ratio = float(values.median()) if len(values) else None
    sku_count = len(current_entities)
    days = len(current_dates)
    if len(frame) <= 5000 and days >= 35:
        mode, reason = "fast", "Small dataset with enough daily history for a lightweight run."
    elif len(frame) <= 100000 and days >= 35:
        mode, reason = "standard", "Moderate dataset size supports balanced model training."
    else:
        mode, reason = "full", "Large or short-history dataset warrants broader evaluation."
    return {"fingerprint": {"column_signature": signature, "sample_schema_sha256": digest,
                            "entity_count": sku_count, "date_count": days,
                            "overlaps": overlaps, "median_units_price_ratio": ratio},
            "recommended_mode": mode, "routing_reasons": [reason]}


def inspect_frame(frame, references=None):
    """Return inspection results for an already parsed CSV."""
    mapping = suggest_mapping(frame)
    result = profile_dataset(frame, mapping, references)
    dates = pd.to_datetime(frame[mapping["date"]], errors="coerce", format="mixed") if "date" in mapping else None
    sample = json.loads(frame.head(5).to_json(orient="records", date_format="iso"))
    return {"headers": list(frame.columns), "row_count": len(frame), "sample_rows": sample,
            "inferred_date_format": "parseable" if dates is not None and dates.notna().all() else None,
            "missing_counts": {str(k): int(v) for k, v in frame.isna().sum().items()},
            "suggested_mapping": mapping, **result}


def aggregate_daily_sales(sales):
    """Collapse validated observations into daily store/product records."""
    keys = ["date", "store_id", "product_id"]
    raw_rows = len(sales)
    grouped = sales.groupby(keys, sort=False, dropna=False)
    daily = grouped.first()
    daily["units_sold"] = grouped["units_sold"].sum()
    if "units_ordered" in sales:
        daily["units_ordered"] = grouped["units_ordered"].sum()
    daily["inventory_level"] = grouped["inventory_level"].last()
    weighted_fields = ("price", "discount", "unit_cost", "competitor_pricing",
                       "ordering_cost", "holding_cost_rate")
    weights = sales["units_sold"]
    for field in weighted_fields:
        if field not in sales:
            continue
        values = pd.to_numeric(sales[field], errors="coerce")
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError(f"{field} must contain finite nonnegative numbers")
        weighted = (values * weights).groupby([sales[k] for k in keys], sort=False, dropna=False).sum()
        totals = daily["units_sold"]
        last = values.groupby([sales[k] for k in keys], sort=False, dropna=False).last()
        daily[field] = (weighted / totals.where(totals > 0)).fillna(last)
    daily = daily.reset_index()
    return daily, {"raw_rows": raw_rows, "daily_rows": len(daily),
                   "duplicate_rows_collapsed": raw_rows - len(daily)}


def fill_daily_gaps(sales, *, enabled=True):
    """Complete each store/product series over the shared date range."""
    keys = ["store_id", "product_id", "date"]
    pairs = sales[["store_id", "product_id"]].drop_duplicates()
    calendar = pd.DataFrame({"date": pd.date_range(sales["date"].min(), sales["date"].max(), freq="D")})
    grid = pairs.merge(calendar, how="cross").set_index(keys).index
    original = sales.set_index(keys)
    added = len(grid) - len(original)
    if not added:
        return sales, 0
    if not enabled:
        raise ValueError("Each store/product must cover every date; enable fill_missing_days to pad gaps")
    padded = original.reindex(grid)
    missing = ~grid.isin(original.index)
    zero_fields = {"units_sold", "units_ordered", "discount", "promotion", "epidemic"}
    for field in padded.columns:
        if field in zero_fields:
            padded.loc[missing, field] = 0
        else:
            grouped = padded[field].groupby(level=["store_id", "product_id"], sort=False)
            filled = grouped.ffill()
            if field == "inventory_level":
                filled = filled.fillna(0)
            else:
                filled = filled.groupby(level=["store_id", "product_id"], sort=False).bfill()
            padded.loc[missing, field] = filled.loc[missing]
    return padded.reset_index(), int(added)


def prepare_sales(frame, mapping, defaults=None, warmup_days=28, *, fill_missing_days=True,
                  return_aggregation=False):
    """Validate a mapped daily sales table and derive the pipeline's catalog tables."""
    mapping = _clean_mapping(mapping)
    defaults = _clean_defaults(defaults)
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Each source column may be mapped only once")
    missing_sources = set(mapping.values()) - set(frame.columns)
    if missing_sources:
        raise ValueError(f"Mapped columns not found: {sorted(missing_sources)}")
    # Only explicitly mapped columns participate in processing. An unmapped
    # CSV column can otherwise accidentally satisfy a canonical field or
    # collide with the column the user selected.
    sales = frame.loc[:, list(mapping.values())].copy()
    sales.columns = list(mapping.keys())

    # Allow single-store CSVs to supply store_id via defaults when unmapped.
    if "store_id" not in sales.columns and "store_id" in defaults:
        sales["store_id"] = str(defaults["store_id"])

    required = set(REQUIRED_FIELDS)
    missing = required - set(sales.columns)
    if missing:
        raise ValueError(f"Map required fields: {sorted(missing)}")

    null_required = sorted(field for field in required if sales[field].isna().any())
    if null_required:
        raise ValueError(f"Required fields contain missing values: {null_required}")

    dates = pd.to_datetime(sales["date"], errors="coerce", format="mixed")
    if dates.isna().any():
        raise ValueError("Some dates could not be parsed")
    # Preserve within-day timestamps for end-of-day inventory. Equal timestamps
    # retain their original CSV order.
    sales["_event_time"] = dates
    sales = sales.sort_values("_event_time", kind="stable")
    sales["date"] = sales["_event_time"].dt.normalize()
    sales = sales.drop(columns="_event_time")

    for name in ("units_sold", "price", "inventory_level"):
        values = pd.to_numeric(sales[name], errors="coerce")
        if not np.isfinite(values).all() or (values < 0).any() or (name == "price" and (values == 0).any()):
            qualifier = "positive" if name == "price" else "nonnegative"
            raise ValueError(f"{name} must contain finite {qualifier} numbers")
        sales[name] = values

    estimated = []
    for field, fallback in (("unit_cost", None), ("lead_time_days", 7)):
        if field not in sales:
            estimated.append(field)
            value = defaults.get(field, fallback)
            sales[field] = sales["price"] * 0.7 if value is None else value
        values = pd.to_numeric(sales[field], errors="coerce")
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError(f"{field} must contain finite nonnegative numbers")
        sales[field] = values

    if "seasonality" not in sales:
        sales["seasonality"] = sales["date"].dt.month.map(
            lambda month: ("Winter", "Spring", "Summer", "Autumn")[(month % 12) // 3])

    for field, fallback in (("category", "Uncategorized"), ("region", "Unknown"),
                            ("weather_condition", "Unknown"), ("seasonality", "Winter"),
                            ("promotion", 0), ("discount", 0), ("epidemic", 0),
                            ("units_ordered", 0)):
        if field not in sales:
            sales[field] = defaults.get(field, fallback)

    if "competitor_pricing" not in sales:
        if "competitor_pricing" in defaults:
            sales["competitor_pricing"] = _coerce_numeric_scalar(
                "competitor_pricing", defaults["competitor_pricing"], positive=True
            )
        else:
            estimated.append("competitor_pricing")
            sales["competitor_pricing"] = sales["price"]
    else:
        comp_values = pd.to_numeric(sales["competitor_pricing"], errors="coerce")
        if not np.isfinite(comp_values).all() or (comp_values <= 0).any():
            raise ValueError("competitor_pricing must contain finite positive numbers")
        sales["competitor_pricing"] = comp_values

    for field in ("promotion", "discount", "epidemic", "units_ordered"):
        values = pd.to_numeric(sales[field], errors="coerce")
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError(f"{field} must contain finite nonnegative numbers")
        sales[field] = values
    sales, aggregation = aggregate_daily_sales(sales)
    days = (sales["date"].max() - sales["date"].min()).days + 1
    minimum = max(28, warmup_days) + 3
    if days < minimum:
        raise ValueError(f"Each store/product needs at least {minimum} daily observations")
    sales, added = fill_daily_gaps(sales, enabled=fill_missing_days)
    aggregation.update(padded_rows=added, final_daily_rows=len(sales))

    ordering_cost = (
        _coerce_numeric_scalar("ordering_cost", defaults["ordering_cost"])
        if "ordering_cost" in defaults
        else 25.0
    )
    holding_cost_rate = (
        _coerce_numeric_scalar("holding_cost_rate", defaults["holding_cost_rate"])
        if "holding_cost_rate" in defaults
        else 0.2
    )

    products = sales.groupby("product_id", as_index=False).agg(
        base_price=("price", "median"), unit_cost=("unit_cost", "median"),
        default_lead_time_days=("lead_time_days", "median"))
    products["product_name"] = products["product_id"].astype(str)
    for field, fallback in (("ordering_cost", ordering_cost), ("holding_cost_rate", holding_cost_rate)):
        if field in sales:
            products[field] = products["product_id"].map(sales.groupby("product_id")[field].median())
        else:
            products[field] = fallback
    stores = sales[["store_id"]].drop_duplicates().copy()
    stores["store_name"] = stores["store_id"].astype(str)
    stores["demand_multiplier"] = 1.0
    result = (sales, products, stores, estimated)
    return (*result, aggregation) if return_aggregation else result
