"""Train and compare demand models on a chronological, one-step holdout."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

# Avoid excessive OpenMP threads for histogram boosting on large machines.
os.environ.setdefault("OMP_NUM_THREADS", "4")

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = ROOT / "Data" / "processed"
MODEL_DIR = ROOT / "ml" / "models"
LEAKAGE = {"demand", "units_ordered", "inventory_level", "abc_target_tier"}


def evaluate(y_true, y_pred) -> dict:
    """Score nonnegative forecasts, guarding percentage metrics for zero totals."""
    y = np.asarray(y_true, dtype=float)
    pred = np.maximum(0, np.asarray(y_pred, dtype=float))
    if not len(y):
        raise ValueError("Cannot evaluate an empty slice")
    positive = y > 0
    total = float(y.sum())
    wape = float(np.abs(y - pred).sum() / total * 100) if total else None
    return {
        "mae": round(float(mean_absolute_error(y, pred)), 3),
        "rmse": round(float(root_mean_squared_error(y, pred)), 3),
        "r2": round(float(r2_score(y, pred)), 4) if len(y) > 1 else None,
        "mape_pct": round(float(np.mean(np.abs((y[positive] - pred[positive]) / y[positive])) * 100), 3)
        if positive.any() else None,
        "wape_pct": round(wape, 3) if wape is not None else None,
        "forecast_accuracy_pct": round(max(0., 100 - wape), 3) if wape is not None else None,
        "bias_pct": round(float((pred.sum() - total) / total * 100), 3) if total else None,
    }


def load_split(test_days: int, processed_dir: Path = PROCESSED_DIR) -> tuple:
    """Load feature definitions and split strictly by date."""
    if test_days < 1:
        raise ValueError("test-days must be positive")
    report = json.loads((processed_dir / "preprocess_report.json").read_text(encoding="utf-8"))
    target = report["target_col"]
    cat, num = report["categorical_features"], report["numeric_features"]
    features = cat + num
    assert not LEAKAGE.intersection(features), "Leakage columns in feature list"
    assert target not in features and len(set(features)) == len(features), "Invalid feature list"
    df = pd.read_csv(processed_dir / "featured_sales.csv")
    required = set(features + [target, "date", "sku_key", "store_id", "product_id", "category",
                               "rolling_mean_28", "lag_7"])
    if not required.issubset(df.columns):
        raise ValueError(f"Missing columns: {sorted(required - set(df.columns))}")
    assert not df[features + [target]].isna().any().any(), "Missing feature or target values"
    assert np.isfinite(df[num + [target]].to_numpy(dtype=float)).all(), "Nonfinite numeric values"
    if (df[target] < 0).any():
        raise ValueError("Target must be nonnegative")
    df["date"] = pd.to_datetime(df["date"], errors="raise")
    df = df.sort_values(["date", "sku_key"]).reset_index(drop=True)
    assert not df.duplicated(["date", "sku_key"]).any(), "Duplicate SKU dates"
    cutoff = df["date"].max() - pd.Timedelta(days=test_days)
    train, test = df[df["date"] <= cutoff].copy(), df[df["date"] > cutoff].copy()
    if train.empty or test.empty:
        raise ValueError("Holdout leaves an empty split")
    assert train["date"].max() < test["date"].min()
    assert set(train["sku_key"]) == set(test["sku_key"]) == set(df["sku_key"]), "Incomplete SKU split"
    return train, test, cutoff, target, cat, num


def make_pipeline(estimator, cat: list[str], num: list[str], scale: bool = False,
                  dense: bool = False) -> Pipeline:
    """Fit encoding and scaling on training rows only."""
    prep = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=not dense), cat),
        ("num", StandardScaler() if scale else "passthrough", num),
    ], sparse_threshold=0 if dense else 1.0)
    return Pipeline([("prep", prep), ("model", estimator)])


def make_models(cat: list[str], num: list[str], seed: int, allow_missing: bool, mode: str = "full") -> dict:
    """Construct the requested estimators, optionally omitting unavailable XGBoost."""
    models = {
        "ridge": make_pipeline(Ridge(alpha=1.0), cat, num, scale=True),
        "hist_gbm": make_pipeline(HistGradientBoostingRegressor(
            max_iter=300, learning_rate=.05, max_depth=8, random_state=seed,
            early_stopping=False), cat, num, dense=True),
    }
    if mode not in ("fast", "standard", "full"):
        raise ValueError("Invalid compute mode")
    if mode == "fast":
        return {"ridge": models["ridge"]}
    if mode == "standard":
        return models
    try:
        from xgboost import XGBRegressor
    except ImportError:
        print("XGBoost unavailable. Running a separate, incomplete comparison.", flush=True)
        return models
    models["xgboost"] = make_pipeline(XGBRegressor(
        n_estimators=450, learning_rate=.05, max_depth=6, subsample=.8,
        colsample_bytree=.8, min_child_weight=3, reg_alpha=.1, reg_lambda=1.,
        tree_method="hist", random_state=seed, n_jobs=-1), cat, num)
    return models


def feature_importance(model: Pipeline, name: str, x: pd.DataFrame,
                       y: pd.Series, seed: int) -> pd.DataFrame:
    """Extract model importance, using sampled permutation importance for histogram boosting."""
    if name == "hist_gbm":
        sample = x.sample(n=min(1000, len(x)), random_state=seed)
        scores = permutation_importance(model, sample, y.loc[sample.index],
                                        scoring="neg_root_mean_squared_error",
                                        n_repeats=1, random_state=seed, n_jobs=1)
        names, values = list(x.columns), scores.importances_mean
    else:
        names = model.named_steps["prep"].get_feature_names_out()
        names = [str(n).removeprefix("cat__").removeprefix("num__") for n in names]
        estimator = model.named_steps["model"]
        values = np.abs(estimator.coef_) if name == "ridge" else estimator.feature_importances_
    result = pd.DataFrame({"feature": names, "importance": values}).sort_values(
        ["importance", "feature"], ascending=[False, True]).head(20).reset_index(drop=True)
    result["rank"] = np.arange(1, len(result) + 1)
    return result[["feature", "importance", "rank"]]


def sku_breakdown(test: pd.DataFrame, best: np.ndarray) -> pd.DataFrame:
    """Compare the winning model with the 28-day baseline per store-product pair."""
    rows = []
    data = test.assign(best_pred=best)
    for key, group in data.groupby("sku_key", sort=True):
        actual = group["units_sold"].to_numpy()
        baseline = evaluate(actual, group["rolling_mean_28"])
        model = evaluate(actual, group["best_pred"])
        first = group.iloc[0]
        rows.append({"sku_key": key, "store_id": first.store_id, "product_id": first.product_id,
                     "category": first.category, "actual_total": int(actual.sum()),
                     "pred_total": round(float(group["best_pred"].sum()), 2),
                     "baseline_mae": baseline["mae"], "model_mae": model["mae"],
                     "baseline_rmse": baseline["rmse"], "model_rmse": model["rmse"],
                     "model_wape_pct": model["wape_pct"],
                     "model_accuracy_pct": model["forecast_accuracy_pct"]})
    return pd.DataFrame(rows)


def improvement(baseline: float, model: float) -> float | None:
    """Return relative RMSE improvement when the baseline is nonzero."""
    return round(100 * (baseline - model) / baseline, 3) if baseline else None


def run(test_days: int, seed: int, allow_missing: bool, processed_dir: Path = PROCESSED_DIR,
        model_root: Path = MODEL_DIR, mode: str = "full") -> None:
    """Evaluate on the holdout, then refit the winner on all available rows."""
    train, test, cutoff, target, cat, num = load_split(test_days, processed_dir)
    features = cat + num
    models = make_models(cat, num, seed, allow_missing, mode)
    complete = mode != "full" or "xgboost" in models
    output = processed_dir if complete else processed_dir / "partial_training"
    model_dir = model_root if complete else model_root / "partial_training"
    output.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    x_train, y_train = train[features], train[target]
    x_test, y_test = test[features], test[target]
    print(f"Split cutoff: {cutoff.date()} | train {len(train):,} "
          f"({train.date.min().date()} to {train.date.max().date()}) | test {len(test):,} "
          f"({test.date.min().date()} to {test.date.max().date()})", flush=True)
    predictions = {"baseline_ma28": np.maximum(0, test["rolling_mean_28"].to_numpy()),
                   "baseline_lag7": np.maximum(0, test["lag_7"].to_numpy())}
    for name, model in models.items():
        print(f"Fitting {name}...", flush=True)
        model.fit(x_train, y_train)
        predictions[name] = np.maximum(0, model.predict(x_test))
    metrics = {name: evaluate(y_test, pred) for name, pred in predictions.items()}
    best_name = min(models, key=lambda name: root_mean_squared_error(y_test, predictions[name]))
    best = predictions[best_name]
    gains = {name: improvement(metrics[name]["rmse"], metrics[best_name]["rmse"])
             for name in ("baseline_ma28", "baseline_lag7")}
    active = y_test.to_numpy() > 0
    active_metrics = {
        name: evaluate(y_test.to_numpy()[active], predictions[name][active]) if active.any() else None
        for name in (best_name, "baseline_ma28")
    }
    importance = feature_importance(models[best_name], best_name, x_test, y_test, seed)
    sku = sku_breakdown(test, best)
    pred_frame = test[["date", "sku_key", "store_id", "product_id", "category", target]].copy()
    for name in ("baseline_ma28", "baseline_lag7", "ridge", "hist_gbm", "xgboost"):
        pred_frame[f"{name}_pred"] = np.round(predictions[name], 2) if name in predictions else np.nan
    pred_frame["best_model_pred"] = np.round(best, 2)
    pred_frame = pred_frame[[ "date", "sku_key", "store_id", "product_id", "category", target,
        "baseline_ma28_pred", "baseline_lag7_pred", "best_model_pred", "ridge_pred",
        "hist_gbm_pred", "xgboost_pred"]]
    summary = {
        "comparison_complete": complete, "compute_mode": mode, "missing_models": [] if complete else ["xgboost"],
        "split_date": str(cutoff.date()), "test_days": test_days, "seed": seed,
        "train_rows": len(train), "test_rows": len(test),
        "train_date_min": str(train.date.min().date()), "train_date_max": str(train.date.max().date()),
        "test_date_min": str(test.date.min().date()), "test_date_max": str(test.date.max().date()),
        "metrics": metrics, "best_model": best_name, "rmse_improvement_pct": gains,
        "active_rows_comparison": active_metrics, "top_features": importance.head(10).to_dict("records"),
        "evaluation_note": "Rolling one-day forecasts use observed prior sales, including prior holdout days. "
                           "Model selection uses this holdout, so its score is not an independent final estimate.",
    }
    manifest = {"model_name": best_name, "feature_cols": features, "categorical_features": cat,
                "numeric_features": num, "target_col": target,
                "trained_max_date": str(test.date.max().date()), "split_date": str(cutoff.date()),
                "comparison_complete": complete, "compute_mode": mode, "missing_models": summary["missing_models"]}
    eval_path = model_dir / "demand_model_eval.joblib"
    final_path = model_dir / "demand_model.joblib"
    joblib.dump(models[best_name], eval_path, compress=3)
    final_model = clone(models[best_name])
    print(f"Refitting {best_name} on all rows...", flush=True)
    final_model.fit(pd.concat([x_train, x_test]), pd.concat([y_train, y_test]))
    joblib.dump(final_model, final_path, compress=3)
    paths = [output / "test_predictions.csv", output / "sku_metrics.csv",
             output / "feature_importance.csv", output / "model_metrics.json",
             eval_path, final_path, model_dir / "model_manifest.json"]
    pred_frame.to_csv(paths[0], index=False, date_format="%Y-%m-%d", float_format="%.2f")
    sku.to_csv(paths[1], index=False)
    importance.to_csv(paths[2], index=False)
    paths[3].write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    paths[6].write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("\nHoldout comparison")
    print(pd.DataFrame(metrics).T.to_string())
    print(f"Best {'available ' if not complete else ''}model: {best_name} | RMSE improvements: {gains}")
    print("\nTop 10 features")
    print(importance.head(10).to_string(index=False))
    print("\nWorst 5 SKUs by model RMSE")
    print(sku.nlargest(5, "model_rmse").to_string(index=False))
    for path in paths:
        print(f"{path} | {path.stat().st_size:,} bytes")


def main() -> None:
    """Run chronological model training from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-days", type=int, default=60)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    parser.add_argument("--mode", choices=("fast", "standard", "full"), default="full")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--allow-missing-xgboost", action="store_true",
                        help="Write an explicitly incomplete comparison to partial_training folders if XGBoost is absent.")
    args = parser.parse_args()
    run(args.test_days, args.seed, args.allow_missing_xgboost, args.processed_dir, args.model_dir, args.mode)


if __name__ == "__main__":
    main()
