"""Load processed analytics snapshots with bounded tenant-aware caching."""

from __future__ import annotations

from collections import OrderedDict
from datetime import date, datetime
import json
import math
from pathlib import Path
import re
import threading

import numpy as np
import pandas as pd

from ..core.config import DEMO_PROCESSED_DIR, TENANTS_DIR

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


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


def validate_identifier(value: str, label: str = "identifier") -> str:
    """Ensure uid or dataset_id is a safe single path segment."""
    if not value or not _SAFE_ID_RE.match(value) or ".." in value:
        raise ValueError(f"Invalid {label}")
    return value


class DatasetSnapshot:
    """In-memory snapshot of processed CSV and JSON artifacts for one dataset."""

    required_csv = ("inventory_recommendations", "demand_forecasts", "featured_sales", "sku_metadata")
    required_json = ("forecast_summary", "inventory_summary")
    evaluation_csv = ("test_predictions", "sku_metrics", "feature_importance")

    def __init__(self, root: Path):
        self.root = root
        self.frames: dict[str, pd.DataFrame] = {}
        self.reports: dict[str, dict] = {}
        self.missing: list[str] = []
        self.errors: list[str] = []
        self.is_partial_benchmark = False
        self.loaded = False

    def load(self) -> None:
        """Load a fresh snapshot from disk, retaining diagnostics for missing files."""
        self.frames, self.reports, self.missing, self.errors = {}, {}, [], []
        self.loaded = False
        self.is_partial_benchmark = False
        for name in (*self.required_csv, *self.required_json, *self.evaluation_csv, "model_metrics"):
            suffix = ".json" if name in (*self.required_json, "model_metrics") else ".csv"
            path = self.root / (name + suffix)
            if not path.exists() and name in (*self.evaluation_csv, "model_metrics"):
                path = self.root / "partial_training" / (name + suffix)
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
            name in self.reports for name in self.required_json
        )

    @property
    def sku_count(self) -> int:
        return len(self.frames.get("inventory_recommendations", ()))


class DataStore:
    """Bounded LRU cache of tenant/dataset snapshots keyed by (uid, dataset_id, dataset_version)."""

    def __init__(self, max_entries: int = 16):
        self.max_entries = max(1, max_entries)
        self._cache: OrderedDict[tuple[str, str, str], DatasetSnapshot] = OrderedDict()
        self._lock = threading.Lock()
        self._demo = DatasetSnapshot(DEMO_PROCESSED_DIR)

    def resolve_dataset_dir(self, uid: str, dataset_id: str) -> Path:
        """Resolve a tenant dataset directory with strict path-containment checks."""
        safe_uid = validate_identifier(uid, "uid")
        safe_dataset_id = validate_identifier(dataset_id, "dataset_id")
        tenants_root = TENANTS_DIR.resolve()
        tenant_datasets_dir = (tenants_root / safe_uid / "datasets").resolve()
        if not tenant_datasets_dir.is_relative_to(tenants_root):
            raise ValueError("Invalid tenant path")
        dataset_dir = (tenant_datasets_dir / safe_dataset_id).resolve()
        if not dataset_dir.is_relative_to(tenant_datasets_dir) or dataset_dir == tenant_datasets_dir:
            raise ValueError("Invalid dataset path")
        return dataset_dir

    def resolve_processed_dir(self, uid: str, dataset_id: str) -> Path:
        if dataset_id == "demo":
            return DEMO_PROCESSED_DIR
        return self.resolve_dataset_dir(uid, dataset_id) / "processed"

    def resolve_version(self, uid: str, dataset_id: str, processed_dir: Path) -> str:
        if dataset_id == "demo":
            marker = processed_dir / "inventory_summary.json"
            return str(marker.stat().st_mtime_ns) if marker.exists() else "demo"
        dataset_root = processed_dir.parent
        for candidate in (
            dataset_root / "job_status.json",
            dataset_root / "metadata.json",
            processed_dir / "inventory_summary.json",
        ):
            if candidate.exists():
                return str(candidate.stat().st_mtime_ns)
        return str(processed_dir.stat().st_mtime_ns) if processed_dir.exists() else "missing"

    def get_snapshot(self, uid: str = "demo", dataset_id: str = "demo") -> DatasetSnapshot:
        """Return a cached or freshly loaded snapshot for (uid, dataset_id, dataset_version)."""
        effective_uid = "demo" if dataset_id == "demo" else validate_identifier(uid, "uid")
        processed_dir = self.resolve_processed_dir(effective_uid, dataset_id)
        version = self.resolve_version(effective_uid, dataset_id, processed_dir)
        key = (effective_uid, dataset_id, version)

        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached

        if dataset_id != "demo" and not processed_dir.parent.exists():
            return DatasetSnapshot(processed_dir)

        snapshot = DatasetSnapshot(processed_dir)
        snapshot.load()

        with self._lock:
            # Evict stale versions for the same (uid, dataset_id)
            stale_keys = [k for k in self._cache if k[0] == effective_uid and k[1] == dataset_id and k != key]
            for stale_key in stale_keys:
                del self._cache[stale_key]
            self._cache[key] = snapshot
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
            if dataset_id == "demo":
                self._demo = snapshot
        return snapshot

    def invalidate(self, uid: str, dataset_id: str) -> None:
        """Remove all cached versions for a given (uid, dataset_id)."""
        effective_uid = "demo" if dataset_id == "demo" else uid
        with self._lock:
            keys = [k for k in self._cache if k[0] == effective_uid and k[1] == dataset_id]
            for key in keys:
                del self._cache[key]

    def load(self) -> None:
        """Load the default demo snapshot on startup."""
        self._demo = self.get_snapshot("demo", "demo")

    @property
    def frames(self) -> dict[str, pd.DataFrame]:
        return self._demo.frames

    @property
    def reports(self) -> dict[str, dict]:
        return self._demo.reports

    @property
    def missing(self) -> list[str]:
        return self._demo.missing

    @property
    def errors(self) -> list[str]:
        return self._demo.errors

    @property
    def is_partial_benchmark(self) -> bool:
        return self._demo.is_partial_benchmark

    @property
    def loaded(self) -> bool:
        return self._demo.loaded

    @property
    def sku_count(self) -> int:
        return self._demo.sku_count


store = DataStore()
