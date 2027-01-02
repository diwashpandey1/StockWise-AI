"""Product listing and forecast routes."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from ..repositories.data_store import DatasetSnapshot
from ..schemas.inventory import ProductForecastResponse, ProductsListResponse
from ..services import analytics_service
from .dependencies import require_data

router = APIRouter(prefix="/products")


@router.get("", response_model=ProductsListResponse)
def list_products(search: str | None = None, category: str | None = None, store_id: str | None = None,
                  abc_class: str | None = None, health_status: str | None = None,
                  sort_by: str = "sku_key", sort_order: Literal["asc", "desc"] = "asc",
                  limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0),
                  snapshot: DatasetSnapshot = Depends(require_data)):
    try:
        return analytics_service.products(search, category, store_id, abc_class, health_status,
                                          sort_by, sort_order, limit, offset, snapshot=snapshot)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{sku_key}/forecast", response_model=ProductForecastResponse)
def get_product_forecast(
    sku_key: str,
    history_days: int = Query(90, ge=14, le=730),
    snapshot: DatasetSnapshot = Depends(require_data),
):
    try:
        return analytics_service.product_forecast(sku_key, history_days, snapshot=snapshot)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown SKU: {sku_key}") from exc
