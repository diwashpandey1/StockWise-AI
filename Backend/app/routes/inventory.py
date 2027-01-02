"""Scenario simulation and purchase-order export routes."""

import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from ..repositories.data_store import DatasetSnapshot
from ..schemas.inventory import ScenarioRequest, ScenarioResponse
from ..services.inventory_service import purchase_order_csv, simulate_scenario
from .dependencies import require_data

router = APIRouter()


@router.post("/forecast/scenario", response_model=ScenarioResponse)
def run_scenario(request: ScenarioRequest, snapshot: DatasetSnapshot = Depends(require_data)):
    try:
        return simulate_scenario(request, snapshot=snapshot)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No SKUs match the scenario filters") from exc


@router.get("/inventory/export-po")
def export_po(
    include_low_stock: bool = True,
    store_id: str | None = None,
    snapshot: DatasetSnapshot = Depends(require_data),
):
    content = purchase_order_csv(include_low_stock, store_id, snapshot=snapshot)
    return StreamingResponse(io.StringIO(content), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="stockwise_purchase_order.csv"'})
