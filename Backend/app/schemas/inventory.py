"""Response and request schemas for inventory analytics."""

from pydantic import BaseModel, Field


class ProductSummary(BaseModel):
    sku_key: str
    store_id: str
    store_name: str
    product_id: str
    product_name: str
    category: str
    region: str
    abc_class: str
    health_status: str
    current_stock: int
    last_date: str
    avg_price: float
    avg_daily_sales: float
    std_daily_sales: float
    total_units_sold: int
    total_revenue: float
    active_days: int
    zero_sales_days: int
    recent_30d_units_sold: int
    recent_30d_avg_sales: float
    recent_30d_std_sales: float
    recent_60d_units_sold: int
    recent_90d_units_sold: int
    recent_90d_avg_sales: float
    recent_90d_std_sales: float
    base_price: float
    unit_cost: float
    lead_time_days: int
    ordering_cost: float
    holding_cost_rate: float
    demand_multiplier: float
    annual_holding_cost: float
    pending_units: int
    inventory_value: float
    effective_lead_time_days: int
    avg_forecast_daily_30d: float
    forecast_total_30d: float
    forecast_total_60d: float
    lead_time_demand: float
    daily_demand_std: float
    safety_stock: float
    rop: float
    inventory_position: float
    annual_demand: float
    effective_holding_cost: float
    eoq: float
    days_to_stockout: float | None = None
    projected_stockout_date: str | None = None
    inventory_turnover: float
    stock_value: float
    excess_units: int
    idle_capital: float
    suggested_order_qty: int
    recommended_action: str
    revenue_share_pct: float
    cumulative_revenue_pct: float


class ProductsListResponse(BaseModel):
    items: list[ProductSummary]
    total: int
    filters: dict[str, list[str]]


class ForecastPoint(BaseModel):
    date: str
    horizon_day: int
    predicted_demand: float
    lower_bound: float
    upper_bound: float


class HistoryPoint(BaseModel):
    date: str
    units_sold: int
    promotion: int
    price: float


class ComparisonPoint(BaseModel):
    date: str
    actual: float
    predicted: float
    baseline_ma28: float


class ProductForecastResponse(BaseModel):
    product: ProductSummary
    history: list[HistoryPoint]
    forecast: list[ForecastPoint]
    test_comparison: list[ComparisonPoint]
    model_info: dict
    sku_metrics: dict | None = None
    is_dormant_warning: bool


class DashboardResponse(BaseModel):
    kpis: dict
    health_breakdown: dict
    abc_summary: list[dict]
    model_summary: dict
    forecast_summary: dict
    top_features: list[dict]


class AbcAnalysisResponse(BaseModel):
    tiers: list[dict]
    pareto: list[dict]


class StockoutRiskResponse(BaseModel):
    urgent_reorders: list[ProductSummary]
    excess_inventory: list[ProductSummary]
    summary: dict


class ScenarioRequest(BaseModel):
    service_level: float = Field(.95, ge=.50, le=.999)
    lead_time_shift: int = Field(0, ge=-10, le=30)
    demand_multiplier: float = Field(1., ge=.5, le=3.)
    holding_cost_rate: float | None = Field(None, ge=.05, le=.60)
    sku_key: str | None = None
    store_id: str | None = None
    category: str | None = None


class ScenarioResponse(BaseModel):
    baseline_kpis: dict
    simulated_kpis: dict
    deltas: dict
    health_count_comparison: dict
    impacted_skus: list[dict]
