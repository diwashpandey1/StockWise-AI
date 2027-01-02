"""Dataset inspection, background processing, status, and lifecycle routes."""

from __future__ import annotations

from datetime import date, datetime, timezone
import io
import json
from pathlib import Path
import shutil
import sys
from typing import Any, Literal
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
import pandas as pd
from pydantic import AliasChoices, BaseModel, Field, field_validator

from ..core.auth import AuthUser, get_current_user, get_optional_verified_user
from ..core.config import MAX_UPLOAD_BYTES, MAX_UPLOAD_ROWS, ROOT_DIR, TENANTS_DIR
from ..core.rate_limit import check_and_record_compute
from ..repositories.data_store import store, validate_identifier
from ..schemas.synthetic import SyntheticDatasetRequest
from ..services.dataset_service import inspect_frame, prepare_sales
from ..services.formula_ast import PRESET_FORMULAS, evaluate_formula, evaluate_presets
from ..services.synthetic_service import generate_synthetic

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

router = APIRouter(prefix="/datasets")


class ProcessDatasetRequest(BaseModel):
    mapping: dict[str, str] = Field(validation_alias=AliasChoices("mapping", "column_mapping"))
    defaults: dict[str, Any] = Field(default_factory=dict)
    mode: Literal["auto", "fast", "standard", "full"] = Field(
        "standard", validation_alias=AliasChoices("mode", "compute_mode")
    )
    warmup_days: int = Field(28, ge=7, le=90)
    fill_missing_days: bool = True
    horizon: int = Field(60, ge=7, le=180, validation_alias=AliasChoices("horizon", "forecast_horizon_days"))
    service_level: float = Field(0.95, ge=0.50, le=0.999)

    @field_validator("mapping", mode="before")
    @classmethod
    def _coerce_mapping(cls, value: Any) -> dict[str, str]:
        if value is None or (isinstance(value, str) and not value.strip()):
            return {}
        if not isinstance(value, dict):
            return value
        cleaned: dict[str, str] = {}
        for key, raw in value.items():
            if raw is None:
                continue
            text = str(raw)
            if not text.strip():
                continue
            cleaned[str(key).strip()] = text
        return cleaned

    @field_validator("defaults", mode="before")
    @classmethod
    def _coerce_defaults(cls, value: Any) -> dict[str, Any]:
        if value is None or (isinstance(value, str) and not value.strip()):
            return {}
        if not isinstance(value, dict):
            return value
        cleaned: dict[str, Any] = {}
        for key, raw in value.items():
            if raw is None:
                continue
            if isinstance(raw, str):
                text = raw.strip()
                if not text:
                    continue
                cleaned[str(key).strip()] = text
            else:
                cleaned[str(key).strip()] = raw
        return cleaned

    @field_validator("mode", mode="before")
    @classmethod
    def _coerce_mode(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "standard"
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("warmup_days", mode="before")
    @classmethod
    def _coerce_warmup_days(cls, value: Any) -> Any:
        return 28 if value is None or (isinstance(value, str) and not value.strip()) else value

    @field_validator("fill_missing_days", mode="before")
    @classmethod
    def _coerce_fill_missing_days(cls, value: Any) -> Any:
        return True if value is None or (isinstance(value, str) and not value.strip()) else value

    @field_validator("horizon", mode="before")
    @classmethod
    def _coerce_horizon(cls, value: Any) -> Any:
        return 60 if value is None or (isinstance(value, str) and not value.strip()) else value

    @field_validator("service_level", mode="before")
    @classmethod
    def _coerce_service_level(cls, value: Any) -> Any:
        return 0.95 if value is None or (isinstance(value, str) and not value.strip()) else value


class InsightEvaluateRequest(BaseModel):
    formula: str | None = None
    preset: str | None = None
    include_presets: bool = False
    mapping: dict[str, str] = Field(default_factory=dict)
    store_id: str | None = None
    category: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    days: int | None = Field(default=None, ge=14, le=730)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dataset_dir(uid: str, dataset_id: str) -> Path:
    return store.resolve_dataset_dir(uid, dataset_id)


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def list_user_datasets(uid: str) -> list[dict]:
    """Return available datasets for a user, starting with the shared demo dataset."""
    datasets = [
        {
            "dataset_id": "demo",
            "name": "Demo Dataset",
            "is_demo": True,
            "status": "ready" if store.loaded else "degraded",
        }
    ]
    safe_uid = validate_identifier(uid, "uid")
    base = TENANTS_DIR / safe_uid / "datasets"
    if not base.exists():
        return datasets
    for entry in sorted(base.iterdir()):
        if not entry.is_dir():
            continue
        status_doc = _read_json(entry / "job_status.json") or {}
        meta_doc = _read_json(entry / "metadata.json") or {}
        datasets.append(
            {
                "dataset_id": entry.name,
                "name": meta_doc.get("filename") or entry.name,
                "is_demo": False,
                "status": status_doc.get("status", "unknown"),
                "stage": status_doc.get("stage"),
                "row_count": meta_doc.get("row_count"),
                "updated_at": status_doc.get("updated_at") or meta_doc.get("created_at"),
            }
        )
    return datasets


def _update_job_status(dataset_dir: Path, dataset_id: str, status_value: str, stage: str, error: str | None = None) -> dict:
    payload = {
        "dataset_id": dataset_id,
        "status": status_value,
        "stage": stage,
        "error": error,
        "updated_at": _now_iso(),
    }
    _write_json(dataset_dir / "job_status.json", payload)
    return payload


def _run_dataset_pipeline(
    uid: str,
    dataset_id: str,
    mode: str,
    warmup_days: int,
    horizon: int,
    service_level: float,
) -> None:
    dataset_dir = _dataset_dir(uid, dataset_id)
    raw_dir = dataset_dir / "raw"
    processed_dir = dataset_dir / "processed"
    models_dir = dataset_dir / "models"
    try:
        # Lazy-import heavy ML modules so Uvicorn starts and binds $PORT quickly.
        from ml.src import forecast as ml_forecast
        from ml.src import inventory as ml_inventory
        from ml.src import preprocess as ml_preprocess
        from ml.src import train as ml_train

        _update_job_status(dataset_dir, dataset_id, "processing", "preprocessing")
        ml_preprocess.run_pipeline(raw_dir=raw_dir, out_dir=processed_dir, warmup_days=warmup_days, mode=mode)

        _update_job_status(dataset_dir, dataset_id, "processing", "training")
        sales = pd.read_csv(raw_dir / "sales_data.csv")
        unique_days = int(pd.to_datetime(sales["date"]).nunique())
        test_days = max(3, min(30, unique_days // 5))
        ml_train.run(
            test_days=test_days,
            seed=42,
            allow_missing=True,
            processed_dir=processed_dir,
            model_root=models_dir,
            mode=mode,
        )

        _update_job_status(dataset_dir, dataset_id, "processing", "forecasting")
        ml_forecast.run(
            processed_dir=processed_dir,
            model_root=models_dir,
            horizon=horizon,
            allow_partial=False,
        )

        _update_job_status(dataset_dir, dataset_id, "processing", "inventory")
        ml_inventory.run(
            processed_dir=processed_dir,
            service_level=service_level,
            allow_partial=False,
        )

        store.invalidate(uid, dataset_id)
        _update_job_status(dataset_dir, dataset_id, "ready", "completed")
    except Exception as exc:
        _update_job_status(dataset_dir, dataset_id, "failed", "failed", error=str(exc))


@router.get("")
def list_datasets(authorization: str | None = Header(default=None)) -> dict:
    user = get_optional_verified_user(authorization)
    if user is None:
        return {
            "datasets": [
                {
                    "dataset_id": "demo",
                    "name": "Demo Dataset",
                    "is_demo": True,
                    "status": "ready" if store.loaded else "degraded",
                }
            ]
        }
    return {"datasets": list_user_datasets(user.uid)}


@router.post("/inspect-csv")
async def inspect_csv(
    file: UploadFile = File(...),
    user: AuthUser = Depends(get_current_user),
) -> dict:
    raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded file exceeds maximum size of {MAX_UPLOAD_BYTES} bytes",
        )
    if not raw_bytes:
        raise HTTPException(status_code=422, detail="Uploaded CSV file is empty")
    try:
        frame = pd.read_csv(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid CSV file: {exc}") from exc

    if len(frame) > MAX_UPLOAD_ROWS:
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded CSV exceeds maximum of {MAX_UPLOAD_ROWS} rows",
        )
    if frame.empty:
        raise HTTPException(status_code=422, detail="Uploaded CSV contains no data rows")

    inspection = inspect_frame(frame)
    dataset_id = f"ds-{uuid.uuid4().hex[:12]}"
    dataset_dir = _dataset_dir(user.uid, dataset_id)
    (dataset_dir / "raw").mkdir(parents=True, exist_ok=True)
    (dataset_dir / "raw" / "uploaded.csv").write_bytes(raw_bytes)
    _write_json(
        dataset_dir / "metadata.json",
        {
            "dataset_id": dataset_id,
            "filename": file.filename or "uploaded.csv",
            "row_count": int(len(frame)),
            "headers": inspection["headers"],
            "created_at": _now_iso(),
        },
    )
    _update_job_status(dataset_dir, dataset_id, "uploaded", "awaiting_mapping")
    return {"dataset_id": dataset_id, **inspection}


@router.post("/generate-synthetic", response_model=None)
def generate_synthetic_dataset(
    request: SyntheticDatasetRequest,
    user: AuthUser = Depends(get_current_user),
) -> Response | dict:
    try:
        csv_text, metadata = generate_synthetic(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if request.output_mode == "csv":
        filename = f"synthetic-seed-{metadata.seed}.csv"
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Synthetic-Seed": str(metadata.seed),
                "X-Synthetic-Rows": str(metadata.row_count),
            },
        )

    dataset_id = f"ds-{uuid.uuid4().hex[:12]}"
    try:
        dataset_dir = _dataset_dir(user.uid, dataset_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    raw_dir = dataset_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_bytes = csv_text.encode("utf-8")
    (raw_dir / "uploaded.csv").write_bytes(raw_bytes)
    frame = pd.read_csv(io.StringIO(csv_text))
    inspection = inspect_frame(frame)
    filename = f"synthetic-seed-{metadata.seed}.csv"
    _write_json(
        dataset_dir / "metadata.json",
        {
            "dataset_id": dataset_id,
            "filename": filename,
            "row_count": int(len(frame)),
            "headers": inspection["headers"],
            "created_at": _now_iso(),
            "synthetic": metadata.model_dump(),
        },
    )
    _update_job_status(dataset_dir, dataset_id, "uploaded", "awaiting_mapping")
    return {"dataset_id": dataset_id, "synthetic": metadata.model_dump(), **inspection}


@router.post("/{dataset_id}/insights/evaluate")
def evaluate_dataset_insight(
    dataset_id: str,
    request: InsightEvaluateRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    if dataset_id == "demo":
        snapshot = store.get_snapshot("demo", "demo")
    else:
        user = get_current_user(authorization)
        try:
            dataset_dir = _dataset_dir(user.uid, dataset_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not dataset_dir.exists() or not dataset_dir.is_dir():
            raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")
        snapshot = store.get_snapshot(user.uid, dataset_id)

    if not snapshot.loaded:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Processed data is unavailable",
                "missing_files": snapshot.missing,
                "errors": snapshot.errors,
            },
        )

    history = snapshot.frames["featured_sales"].copy()
    inventory = snapshot.frames["inventory_recommendations"].copy()
    if not history.empty and "date" in history.columns:
        history["_date"] = pd.to_datetime(history["date"], errors="coerce")
        if request.start_date and request.end_date:
            start_ts = pd.Timestamp(request.start_date)
            end_ts = pd.Timestamp(request.end_date)
            if start_ts > end_ts:
                raise HTTPException(status_code=422, detail="start_date must be on or before end_date")
        if request.start_date or request.end_date:
            if request.start_date:
                history = history[history["_date"] >= pd.Timestamp(request.start_date)]
            if request.end_date:
                history = history[history["_date"] < pd.Timestamp(request.end_date) + pd.Timedelta(days=1)]
        elif request.days is not None:
            latest = history["_date"].max()
            if pd.notna(latest):
                history = history[history["_date"] >= latest - pd.Timedelta(days=request.days - 1)]
        history = history.drop(columns=["_date"])

    for col, value in (("store_id", request.store_id), ("category", request.category)):
        if value:
            if col in history.columns:
                history = history[history[col] == value]
            if col in inventory.columns:
                inventory = inventory[inventory[col] == value]

    mapping = request.mapping or None
    expression: str | None = None
    if request.preset:
        if request.preset not in PRESET_FORMULAS:
            raise HTTPException(status_code=422, detail=f"Unknown preset formula: '{request.preset}'")
        expression = PRESET_FORMULAS[request.preset]
    elif request.formula is not None:
        expression = request.formula

    if expression is None and not request.include_presets:
        raise HTTPException(status_code=422, detail="Provide 'formula', 'preset', or 'include_presets=true'")

    response: dict[str, Any] = {"dataset_id": dataset_id}
    if expression is not None:
        try:
            value = evaluate_formula(expression, history, inventory, mapping=mapping)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response["formula"] = expression
        if request.preset:
            response["preset"] = request.preset
        response["value"] = value

    if request.include_presets:
        response["presets"] = evaluate_presets(history, inventory, mapping=mapping)

    return response


@router.post("/{dataset_id}/process", status_code=202)
def process_dataset(
    dataset_id: str,
    request: ProcessDatasetRequest,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    if dataset_id == "demo":
        raise HTTPException(status_code=400, detail="Cannot reprocess the shared demo dataset")
    try:
        dataset_dir = _dataset_dir(user.uid, dataset_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    uploaded_csv = dataset_dir / "raw" / "uploaded.csv"
    if not uploaded_csv.exists():
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")

    try:
        frame = pd.read_csv(uploaded_csv)
        resolved_mode = inspect_frame(frame)["recommended_mode"] if request.mode == "auto" else request.mode
        sales, products, stores, estimated, aggregation = prepare_sales(
            frame,
            request.mapping,
            defaults=request.defaults,
            warmup_days=request.warmup_days,
            fill_missing_days=request.fill_missing_days,
            return_aggregation=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    retry_after = check_and_record_compute(user.uid)
    if retry_after is not None:
        return JSONResponse(
            status_code=429,
            content={
                "detail": f"Compute rate limit exceeded. Try again in {retry_after} seconds.",
                "retry_after_seconds": retry_after,
            },
            headers={"Retry-After": str(retry_after)},
        )

    raw_dir = dataset_dir / "raw"
    sales.to_csv(raw_dir / "sales_data.csv", index=False, date_format="%Y-%m-%d")
    products.to_csv(raw_dir / "product_catalog.csv", index=False)
    stores.to_csv(raw_dir / "store_catalog.csv", index=False)

    metadata_path = dataset_dir / "metadata.json"
    metadata = _read_json(metadata_path) or {}
    _write_json(metadata_path, {**metadata, "aggregation_summary": aggregation})
    status_payload = _update_job_status(dataset_dir, dataset_id, "queued", "queued")
    background_tasks.add_task(
        _run_dataset_pipeline,
        user.uid,
        dataset_id,
        resolved_mode,
        request.warmup_days,
        request.horizon,
        request.service_level,
    )
    return {**status_payload, "estimated_fields": estimated, "aggregation_summary": aggregation}


@router.get("/{dataset_id}/status")
def get_dataset_status(dataset_id: str, authorization: str | None = Header(default=None)) -> dict:
    if dataset_id == "demo":
        return {"dataset_id": "demo", "status": "ready" if store.loaded else "degraded", "stage": "completed"}
    user = get_current_user(authorization)
    try:
        dataset_dir = _dataset_dir(user.uid, dataset_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    status_doc = _read_json(dataset_dir / "job_status.json")
    if status_doc is None:
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")
    return status_doc


@router.delete("/{dataset_id}")
def delete_dataset(dataset_id: str, user: AuthUser = Depends(get_current_user)) -> dict:
    if dataset_id == "demo":
        raise HTTPException(status_code=400, detail="Cannot delete the shared demo dataset")
    try:
        dataset_dir = _dataset_dir(user.uid, dataset_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not dataset_dir.exists() or not dataset_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")
    raw_path = TENANTS_DIR / validate_identifier(user.uid, "uid") / "datasets" / validate_identifier(dataset_id, "dataset_id")
    if raw_path.is_symlink():
        raise HTTPException(status_code=400, detail="Refusing to delete symlinked dataset path")

    store.invalidate(user.uid, dataset_id)
    shutil.rmtree(dataset_dir)
    return {"deleted": True, "dataset_id": dataset_id}
