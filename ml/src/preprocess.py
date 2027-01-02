"""Prepare chronological retail features and current SKU metadata."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "Data" / "raw"
OUT_DIR = ROOT / "Data" / "processed"
LAGS = (1, 7, 14, 21, 28)
WINDOWS = (7, 14, 28)
LEAKAGE = ("demand", "units_ordered", "inventory_level", "abc_target_tier")
REQUIRED = {
    "date", "store_id", "product_id", "category", "region", "inventory_level",
    "units_sold", "units_ordered", "price", "discount", "weather_condition",
    "promotion", "competitor_pricing", "seasonality", "epidemic",
}


def normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize headers and reject ambiguous names."""
    frame = frame.rename(columns=lambda name: re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_"))
    if frame.columns.duplicated().any():
        raise ValueError("Column normalization produced duplicate names")
    return frame


def require_columns(frame: pd.DataFrame, columns: set[str], name: str) -> None:
    """Fail with the names of missing required fields."""
    missing = columns - set(frame.columns)
    if missing:
        raise ValueError(f"{name} is missing columns: {sorted(missing)}")


def check_finite(frame: pd.DataFrame, name: str) -> None:
    """Reject missing values and nonfinite numeric values."""
    if frame.isna().any().any() or not np.isfinite(frame.select_dtypes(include="number").to_numpy()).all():
        raise ValueError(f"{name} contains missing or nonfinite values")


def load_data(raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Read catalogs and sales, validate daily coverage, and record quality metrics."""
    sales, products, stores = [
        normalize_columns(pd.read_csv(raw_dir / filename))
        for filename in ("sales_data.csv", "product_catalog.csv", "store_catalog.csv")
    ]
    require_columns(sales, REQUIRED, "sales_data")
    require_columns(products, {"product_id", "product_name", "base_price", "unit_cost",
                               "default_lead_time_days", "ordering_cost", "holding_cost_rate"}, "product_catalog")
    require_columns(stores, {"store_id", "store_name", "demand_multiplier"}, "store_catalog")
    quality = {"raw_rows": len(sales), "missing_values_before_handling":
               {str(k): int(v) for k, v in sales.isna().sum().items() if v}}
    print("Missing sales values:", quality["missing_values_before_handling"])
    core = ["date", "store_id", "product_id", "units_sold", "price"]
    if sales[core].isna().any().any():
        raise ValueError("Core sales columns contain missing values")
    check_finite(sales, "sales_data")
    check_finite(products, "product_catalog")
    check_finite(stores, "store_catalog")
    if sales.empty:
        raise ValueError("sales_data is empty")
    sales["date"] = pd.to_datetime(sales["date"], format="%Y-%m-%d", errors="raise")
    keys = ["date", "store_id", "product_id"]
    duplicates = int(sales.duplicated(keys).sum())
    if duplicates:
        conflicts = sales[sales.duplicated(keys, keep=False)].drop_duplicates()
        if conflicts.duplicated(keys).any():
            raise ValueError("Conflicting duplicate sales records")
        sales = sales.drop_duplicates(keys)
    quality["duplicate_rows_dropped"] = duplicates
    sales["sku_key"] = sales["store_id"].astype(str) + "_" + sales["product_id"].astype(str)
    sales = sales.sort_values(["sku_key", "date"]).reset_index(drop=True)
    days = (sales["date"].max() - sales["date"].min()).days + 1
    if not sales.groupby("sku_key")["date"].size().eq(days).all():
        raise ValueError("Each SKU must cover every date in the dataset")
    if (sales[["units_sold", "inventory_level"]] < 0).any().any():
        raise ValueError("Negative sales or inventory")
    if (sales[["price", "competitor_pricing"]] <= 0).any().any():
        raise ValueError("Nonpositive price")
    quality["censored_day_pct_pre_final_30d"] = None
    if "demand" in sales:
        if (sales["units_sold"] > sales["demand"]).any():
            raise ValueError("Units sold exceed demand")
        historical = sales[sales["date"] <= sales["date"].max() - pd.Timedelta(days=30)]
        if not historical.empty:
            quality["censored_day_pct_pre_final_30d"] = round(float(
                (historical["units_sold"] < historical["demand"]).mean() * 100), 4)
    return sales, products, stores, quality


def make_features(sales: pd.DataFrame, warmup_days: int) -> tuple[pd.DataFrame, int]:
    """Create calendar, price, and strictly past-only sales features."""
    if warmup_days < 0:
        raise ValueError("warmup-days must be nonnegative")
    # An allowlist prevents unexpected raw columns from entering training.
    columns = ["date", "sku_key", "store_id", "product_id", "category", "region",
               "weather_condition", "seasonality", "promotion", "epidemic", "price",
               "discount", "competitor_pricing", "units_sold"]
    f = sales[columns].copy()
    date = f["date"].dt
    f["day_of_week"] = date.day_of_week
    f["is_weekend"] = (date.day_of_week >= 5).astype(int)
    f["day_of_month"] = date.day
    f["month"] = date.month
    f["quarter"] = date.quarter
    f["week_of_year"] = date.isocalendar().week.astype(int)
    f["is_holiday_season"] = date.month.isin([11, 12]).astype(int)
    for name, phase in [("dow", date.day_of_week / 7), ("month", (date.month - 1) / 12),
                        ("doy", date.day_of_year / 365.25)]:
        f[f"{name}_sin"] = np.sin(2 * np.pi * phase)
        f[f"{name}_cos"] = np.cos(2 * np.pi * phase)
    f["price_gap"] = f["price"] - f["competitor_pricing"]
    f["price_ratio"] = f["price"] / f["competitor_pricing"].replace(0, np.nan)
    f["effective_price"] = f["price"] * (1 - f["discount"] / 100)
    grouped = f.groupby("sku_key", sort=False)["units_sold"]
    for lag in LAGS:
        f[f"lag_{lag}"] = grouped.shift(lag)
    for window in WINDOWS:
        for statistic in ("mean", "std"):
            f[f"rolling_{statistic}_{window}"] = grouped.transform(
                lambda values, w=window, stat=statistic: getattr(
                    values.shift(1).rolling(w, min_periods=w), stat)())
    denominator = f["rolling_mean_28"]
    f["rolling_7_to_28_ratio"] = np.divide(
        f["rolling_mean_7"], denominator, out=np.zeros(len(f)), where=denominator > 0)
    keep = (f.groupby("sku_key", sort=False).cumcount() >= max(28, warmup_days))
    keep &= f[["lag_28", "rolling_std_28"]].notna().all(axis=1)
    dropped = int((~keep).sum())
    f = f.loc[keep].reset_index(drop=True)
    if f.empty:
        raise ValueError("No featured rows remain after warmup")
    check_finite(f, "featured_sales")
    assert not set(LEAKAGE).intersection(f.columns)
    return f, dropped


def make_metadata(sales: pd.DataFrame, products: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    """Build current inventory metadata using actual catalog values and observed sales."""
    latest = sales.groupby("sku_key", sort=False).tail(1)[
        ["sku_key", "store_id", "product_id", "category", "region", "inventory_level", "date"]
    ].rename(columns={"inventory_level": "current_stock", "date": "last_date"})
    stats = sales.assign(revenue=sales["units_sold"] * sales["price"]).groupby("sku_key").agg(
        avg_price=("price", "mean"), avg_daily_sales=("units_sold", "mean"),
        std_daily_sales=("units_sold", "std"), total_units_sold=("units_sold", "sum"),
        total_revenue=("revenue", "sum"), active_days=("units_sold", lambda x: int((x > 0).sum())),
        zero_sales_days=("units_sold", lambda x: int((x == 0).sum())))
    stats["std_daily_sales"] = stats["std_daily_sales"].fillna(0)
    end = sales["date"].max()
    for window in (30, 60, 90):
        recent = sales[sales["date"] > end - pd.Timedelta(days=window)].groupby("sku_key")["units_sold"]
        stats[f"recent_{window}d_units_sold"] = recent.sum()
        if window != 60:
            stats[f"recent_{window}d_avg_sales"] = recent.mean()
            stats[f"recent_{window}d_std_sales"] = recent.std().fillna(0)
    product_cols = ["product_id", "product_name", "base_price", "unit_cost", "default_lead_time_days",
                    "ordering_cost", "holding_cost_rate"]
    store_cols = ["store_id", "store_name", "demand_multiplier"]
    meta = latest.merge(stats, on="sku_key", validate="one_to_one")
    meta = meta.merge(products[product_cols].rename(columns={"default_lead_time_days": "lead_time_days"}),
                      on="product_id", how="left", validate="many_to_one")
    meta = meta.merge(stores[store_cols], on="store_id", how="left", validate="many_to_one")
    # Assign tiers from cumulative observed revenue, with stable tie breaking.
    ranked = meta.sort_values(["total_revenue", "sku_key"], ascending=[False, True])
    total = ranked["total_revenue"].sum()
    prior = (ranked["total_revenue"].cumsum() - ranked["total_revenue"]) / total if total > 0 else 0
    ranked["abc_class"] = np.where(prior < .80, "A", np.where(prior < .95, "B", "C"))
    meta = ranked.sort_values("sku_key").reset_index(drop=True)
    meta["annual_holding_cost"] = (meta["unit_cost"] * meta["holding_cost_rate"]).round(2)
    meta["pending_units"] = 0
    meta["inventory_value"] = (meta["current_stock"] * meta["unit_cost"]).round(2)
    assert len(meta) == sales["sku_key"].nunique()
    check_finite(meta, "sku_metadata")
    return meta


def run_pipeline(raw_dir: Path = RAW_DIR, out_dir: Path = OUT_DIR, warmup_days: int = 28,
                 mode: str = "standard") -> dict:
    """Validate inputs, write outputs, and return the quality report."""
    if mode not in ("fast", "standard", "full"):
        raise ValueError("Invalid compute mode")
    sales, products, stores, quality = load_data(raw_dir)
    featured, dropped = make_features(sales, warmup_days)
    metadata = make_metadata(sales, products, stores)
    categorical = ["store_id", "product_id", "category", "region", "weather_condition", "seasonality"]
    excluded = {"date", "sku_key", "units_sold", *categorical}
    numeric = [column for column in featured.columns if column not in excluded]
    report = {
        **quality, "featured_rows": len(featured), "dropped_warmup_rows": dropped,
        "unique_skus": int(sales["sku_key"].nunique()),
        "date_min": sales["date"].min().strftime("%Y-%m-%d"),
        "date_max": sales["date"].max().strftime("%Y-%m-%d"),
        "target_col": "units_sold", "categorical_features": categorical, "numeric_features": numeric,
        "excluded_leakage_cols": list(LEAKAGE),
        "pending_units_note": "Set to 0 because the raw files contain no open in-transit purchase orders.",
        "sku_sanity_counts": {
            "dead_stock": int(((metadata["recent_60d_units_sold"] == 0) & (metadata["current_stock"] > 0)).sum()),
            "stockout_risk": int(((metadata["recent_30d_avg_sales"] > 0) &
                                 (metadata["current_stock"] <= 3 * metadata["recent_30d_avg_sales"])).sum()),
        },
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / name for name in ("featured_sales.csv", "sku_metadata.csv", "preprocess_report.json")]
    featured.to_csv(paths[0], index=False, date_format="%Y-%m-%d")
    metadata.to_csv(paths[1], index=False, date_format="%Y-%m-%d")
    paths[2].write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for path, frame in zip(paths, (featured, metadata)):
        print(f"{path} | {path.stat().st_size:,} bytes | {frame.shape}")
    print(f"{paths[2]} | {paths[2].stat().st_size:,} bytes | {len(report)} top-level fields")
    print(json.dumps(report, indent=2))
    print("Featured data: zero NaNs/infs; no excluded leakage columns.")
    print("Featured sample:")
    print(featured[["date", "sku_key", "units_sold", "lag_1", "lag_28", "rolling_mean_28"]].head(2).to_string(index=False))
    print("Metadata sample:")
    print(metadata.head(2).to_string(index=False))
    return report


def main() -> None:
    """Run the preprocessing command line interface."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--out-dir", "--processed-dir", dest="out_dir", type=Path, default=OUT_DIR)
    parser.add_argument("--mode", choices=("fast", "standard", "full"), default="standard")
    parser.add_argument("--warmup-days", type=int, default=28,
                        help="Minimum rows per SKU to trim; at least 28 are required by the lags.")
    args = parser.parse_args()
    run_pipeline(args.raw_dir.resolve(), args.out_dir.resolve(), args.warmup_days, args.mode)


if __name__ == "__main__":
    main()
