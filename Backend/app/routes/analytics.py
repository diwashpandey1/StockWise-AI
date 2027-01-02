"""Dashboard, insights, and inventory analytics routes."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from ..repositories.data_store import DatasetSnapshot
from ..schemas.inventory import AbcAnalysisResponse, DashboardResponse, StockoutRiskResponse
from ..services import analytics_service
from ..services.insights_service import build_insights
from .dependencies import require_data

router = APIRouter(prefix="/analytics")


@router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard(snapshot: DatasetSnapshot = Depends(require_data)):
    return analytics_service.dashboard(snapshot=snapshot)


@router.get("/abc-analysis", response_model=AbcAnalysisResponse)
def get_abc_analysis(snapshot: DatasetSnapshot = Depends(require_data)):
    return analytics_service.abc_analysis(snapshot=snapshot)


@router.get("/stockout-risk", response_model=StockoutRiskResponse)
def get_stockout_risk(snapshot: DatasetSnapshot = Depends(require_data)):
    return analytics_service.stockout_risk(snapshot=snapshot)


@router.get("/insights")
def get_insights(
    days: int = Query(90, ge=14, le=730),
    store_id: str | None = None,
    category: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    snapshot: DatasetSnapshot = Depends(require_data),
):
    try:
        return build_insights(snapshot.frames, days=days, store_id=store_id, category=category,
                              start_date=start_date, end_date=end_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
