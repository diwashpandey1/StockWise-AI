"""Generate recursive daily forecasts using a saved demand pipeline."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "4")

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = ROOT / "Data" / "processed"
MODEL_DIR = ROOT / "ml" / "models"


def season_for(month: int) -> str:
    """Match the season convention used by preprocessing."""
    return ("Winter", "Spring", "Summer", "Autumn")[(month % 12) // 3]


def load_inputs(allow_partial: bool, processed_dir: Path = PROCESSED_DIR,
                model_root: Path = MODEL_DIR) -> tuple:
    """Load the selected model and its matching historical evaluation artifacts."""
    model_dir = model_root / "partial_training" if allow_partial else model_root
    eval_dir = processed_dir / "partial_training" if allow_partial else processed_dir
    model_path = model_dir / "demand_model.joblib"
    manifest_path = model_dir / "model_manifest.json"
    if not model_path.exists() or not manifest_path.exists():
        raise FileNotFoundError(f"Missing model or manifest in {model_dir}. "
                                "Use --allow-partial only to select partial_training.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    metrics = json.loads((eval_dir / "model_metrics.json").read_text(encoding="utf-8"))
    if manifest["model_name"] != metrics["best_model"]:
        raise ValueError("Model manifest and evaluation metrics disagree")
    model = joblib.load(model_path)
    history = pd.read_csv(processed_dir / "featured_sales.csv", parse_dates=["date"])
    residuals = pd.read_csv(eval_dir / "test_predictions.csv")
    return model, manifest, metrics, history, residuals, eval_dir


def calendar_features(date: pd.Timestamp) -> dict:
    """Compute known calendar inputs using the training conventions."""
    dow, month, doy = date.day_of_week, date.month, date.day_of_year
    values = {"day_of_week": dow, "is_weekend": int(dow >= 5), "day_of_month": date.day,
              "month": month, "quarter": date.quarter, "week_of_year": int(date.isocalendar().week),
              "is_holiday_season": int(month in (11, 12)), "seasonality": season_for(month)}
    for name, phase in (("dow", dow / 7), ("month", (month - 1) / 12), ("doy", doy / 365.25)):
        values[f"{name}_sin"] = np.sin(2 * np.pi * phase)
        values[f"{name}_cos"] = np.cos(2 * np.pi * phase)
    return values


def forecast(model, manifest: dict, metrics: dict, history: pd.DataFrame,
             residuals: pd.DataFrame, horizon: int, confidence_z: float) -> tuple[pd.DataFrame, dict]:
    """Forecast all SKUs together, feeding predictions back into their own histories."""
    if horizon < 1 or not np.isfinite(confidence_z) or confidence_z < 0:
        raise ValueError("horizon must be positive and confidence-z finite and nonnegative")
    target = manifest["target_col"]
    features = manifest["feature_cols"]
    history = history.sort_values(["sku_key", "date"])
    last_date = history["date"].max()
    if str(last_date.date()) != manifest["trained_max_date"]:
        raise ValueError("History end date does not match the model manifest")
    grouped = history.groupby("sku_key", sort=True)
    latest = grouped.tail(1).set_index("sku_key").sort_index()
    if not latest["date"].eq(last_date).all():
        raise ValueError("All SKUs must share the same last date")
    recent = grouped.tail(28).pivot(index="sku_key", columns="date", values=target).reindex(latest.index)
    if recent.shape[1] != 28 or recent.isna().any().any():
        raise ValueError("Each SKU needs 28 aligned daily observations")
    buffer = recent.to_numpy(dtype=float)
    trailing = grouped.tail(30).groupby("sku_key")[["price", "competitor_pricing"]].mean().reindex(latest.index)
    weather = history.groupby("seasonality")["weather_condition"].agg(lambda x: x.mode().iloc[0]).to_dict()
    dead = grouped.tail(60).groupby("sku_key")[target].sum().reindex(latest.index).eq(0).to_numpy()
    residuals = residuals.assign(error=residuals["units_sold"] - residuals["best_model_pred"])
    global_rmse = metrics["metrics"][manifest["model_name"]]["rmse"]
    std = residuals.groupby("sku_key")["error"].std().reindex(latest.index).fillna(global_rmse).to_numpy()
    base = latest[["store_id", "product_id", "category", "region"]].copy()
    base["price"], base["competitor_pricing"] = trailing["price"], trailing["competitor_pricing"]
    if (base["competitor_pricing"] <= 0).any():
        raise ValueError("Competitor prices must be positive")
    base["promotion"], base["discount"], base["epidemic"] = 0, 0, 0
    base["price_gap"] = base["price"] - base["competitor_pricing"]
    base["price_ratio"] = base["price"] / base["competitor_pricing"]
    base["effective_price"] = base["price"]
    results = []
    for h in range(1, horizon + 1):
        date = last_date + pd.Timedelta(days=h)
        step = base.copy()
        for name, value in calendar_features(date).items():
            step[name] = value
        step["weather_condition"] = step["seasonality"].map(weather).fillna(
            history["weather_condition"].mode().iloc[0])
        for lag in (1, 7, 14, 21, 28):
            step[f"lag_{lag}"] = buffer[:, -lag]
        for window in (7, 14, 28):
            step[f"rolling_mean_{window}"] = buffer[:, -window:].mean(axis=1)
            step[f"rolling_std_{window}"] = buffer[:, -window:].std(axis=1, ddof=1)
        mean28 = step["rolling_mean_28"].to_numpy()
        step["rolling_7_to_28_ratio"] = np.divide(step["rolling_mean_7"], mean28,
                                                   out=np.zeros(len(step)), where=mean28 > 0)
        if step[features].isna().any().any():
            raise ValueError("Forecast features contain missing values")
        pred = np.maximum(0, model.predict(step[features]))
        if not np.isfinite(pred).all():
            raise ValueError("Model produced nonfinite forecasts")
        band = confidence_z * std * np.where(dead, 1., 1 + .01 * (h - 1))
        frame = latest[["store_id", "product_id", "category", "region"]].reset_index()
        frame.insert(0, "horizon_day", h)
        frame.insert(0, "date", date)
        frame["predicted_demand"] = pred
        frame["lower_bound"] = np.maximum(0, pred - band)
        frame["upper_bound"] = pred + band
        results.append(frame)
        buffer = np.column_stack((buffer[:, 1:], pred))
    out = pd.concat(results, ignore_index=True)
    cols = ["predicted_demand", "lower_bound", "upper_bound"]
    out[cols] = out[cols].round(2)
    means = out.groupby("sku_key")["predicted_demand"].mean().reindex(latest.index).to_numpy()
    summary = {"model_name": manifest["model_name"], "comparison_complete": manifest.get("comparison_complete"),
               "forecast_start": str(out["date"].min().date()), "forecast_end": str(out["date"].max().date()),
               "horizon_days": horizon, "total_skus": len(latest),
               "total_predicted_units": round(float(out["predicted_demand"].sum()), 2),
               "dead_stock_check": {"zero_recent_sales_skus": int(dead.sum()),
                                    "mean_forecast_below_1": int((dead & (means < 1)).sum())},
               "assumptions": {"price": "Trailing 30-day SKU averages for price and competitor pricing",
                               "weather": "Historical mode by season",
                               "promotion_discount_epidemic": "All zero",
                               "interval": "z * holdout residual std * (1 + 0.01 * (h - 1)); "
                                           "no horizon growth for zero-recent-sales SKUs",
                               "confidence_z": confidence_z,
                               "fallback": "Global holdout RMSE when SKU residual std is unavailable"}}
    assert len(out) == len(latest) * horizon
    assert np.isfinite(out[cols].to_numpy()).all() and (out[cols] >= 0).all().all()
    assert (out["lower_bound"] <= out["predicted_demand"]).all()
    assert (out["predicted_demand"] <= out["upper_bound"]).all()
    return out, summary


def run(processed_dir: Path = PROCESSED_DIR, model_root: Path = MODEL_DIR,
        horizon: int = 60, confidence_z: float = 1.645, allow_partial: bool = False) -> dict:
    """Generate artifacts in the selected processed directory."""
    model, manifest, metrics, history, residuals, output = load_inputs(
        allow_partial, processed_dir, model_root)
    result, summary = forecast(model, manifest, metrics, history, residuals, horizon, confidence_z)
    output.mkdir(parents=True, exist_ok=True)
    result.to_csv(output / "demand_forecasts.csv", index=False, date_format="%Y-%m-%d", float_format="%.2f")
    (output / "forecast_summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    """Write forecast artifacts to the matching processed directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    parser.add_argument("--horizon", type=int, default=60)
    parser.add_argument("--confidence-z", type=float, default=1.645)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.processed_dir, args.model_dir, args.horizon,
                         args.confidence_z, args.allow_partial), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
