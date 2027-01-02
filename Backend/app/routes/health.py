from fastapi import APIRouter

from ..repositories.data_store import store

router = APIRouter()


@router.get("/health")
def health_check() -> dict:
    return {"status": "ok" if store.loaded else "degraded", "data_loaded": store.loaded,
            "sku_count": store.sku_count, "missing_files": store.missing, "errors": store.errors}
