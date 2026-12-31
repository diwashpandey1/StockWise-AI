"""Load processed analytics once and expose JSON-safe values."""

from __future__ import annotations

import json
import math
from datetime import date, datetime

import numpy as np
import pandas as pd

from ..core.config import PROCESSED_DATA_DIR


def json_safe(value):
    """Convert pandas and NumPy values to standard JSON values."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, np.generic):
        return json_safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def records(frame: pd.DataFrame) -> list[dict]:
    """Convert a DataFrame to JSON-compatible records."""
    return json_safe(frame.to_dict(orient="records"))


class DataStore:
    """Process-local snapshot of processed CSV and JSON artifacts."""

    required_csv = ("inventory_recommendations", "demand_forecasts", "featured_sales", "sku_metadata")
    required_json = ("forecast_summary", "inventory_summary")
    evaluation_csv = ("test_predictions", "sku_metrics", "feature_importance")

    def __init__(self):
        self.frames: dict[str, pd.DataFrame] = {}
        self.reports: dict[str, dict] = {}
        self.missing: list[str] = []
        self.errors: list[str] = []
        self.is_partial_benchmark = False
        self.loaded = False

    def load(self) -> None:
        """Load a fresh snapshot, retaining readable diagnostics for missing files."""
        self.frames, self.reports, self.missing, self.errors = {}, {}, [], []
        self.loaded = False
        self.is_partial_benchmark = False
        root = PROCESSED_DATA_DIR
        for name in (*self.required_csv, *self.required_json, *self.evaluation_csv, "model_metrics"):
            suffix = ".json" if name in (*self.required_json, "model_metrics") else ".csv"
            path = root / (name + suffix)
            if not path.exists() and name in (*self.evaluation_csv, "model_metrics"):
                path = root / "partial_training" / (name + suffix)
                if path.exists():
                    self.is_partial_benchmark = True
            if not path.exists():
                self.missing.append(name + suffix)
                continue
            try:
                if suffix == ".json":
                    self.reports[name] = json.loads(path.read_text(encoding="utf-8"))
                else:
                    self.frames[name] = pd.read_csv(path)
            except (ValueError, OSError) as exc:
                self.errors.append(f"{name}: {exc}")
        self.is_partial_benchmark |= not self.reports.get("model_metrics", {}).get("comparison_complete", True)
        self.loaded = all(name in self.frames for name in self.required_csv) and all(
            name in self.reports for name in self.required_json)

    @property
    def sku_count(self) -> int:
        return len(self.frames.get("inventory_recommendations", ()))


store = DataStore()
