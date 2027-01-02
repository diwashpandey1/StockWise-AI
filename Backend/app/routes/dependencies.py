"""Shared dependencies for public demo and authenticated tenant dataset routes."""

from fastapi import Depends, Header, HTTPException

from ..core.auth import get_current_user
from ..repositories.data_store import DatasetSnapshot, store, validate_identifier


def get_dataset_id(x_dataset_id: str = Header(default="demo", alias="X-Dataset-Id")) -> str:
    """Extract and validate the active dataset identifier from X-Dataset-Id."""
    dataset_id = (x_dataset_id or "demo").strip() or "demo"
    if dataset_id == "demo":
        return "demo"
    try:
        return validate_identifier(dataset_id, "dataset_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def require_data(
    authorization: str | None = Header(default=None),
    dataset_id: str = Depends(get_dataset_id),
) -> DatasetSnapshot:
    """Allow guest read-only access to 'demo'; require verified auth for tenant datasets."""
    if dataset_id == "demo":
        snapshot = store.get_snapshot("demo", "demo")
    else:
        user = get_current_user(authorization)
        try:
            dataset_dir = store.resolve_dataset_dir(user.uid, dataset_id)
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
    return snapshot
