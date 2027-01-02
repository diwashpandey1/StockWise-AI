"""Parameters and results for reproducible synthetic sales data."""

from datetime import date
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, model_validator


class SyntheticStore(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    region: str = Field(min_length=1)


class SyntheticCategory(BaseModel):
    name: str = Field(min_length=1)
    min_price: float = Field(default=10, gt=0, allow_inf_nan=False)
    max_price: float = Field(default=100, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_range(self):
        if self.max_price < self.min_price:
            raise ValueError("max_price must be at least min_price")
        return self


class SyntheticProducts(BaseModel):
    count: int = Field(default=3, ge=1, le=250000)
    categories: list[SyntheticCategory] = Field(default_factory=lambda: [
        SyntheticCategory(name="General")
    ], min_length=1)


class SyntheticDatasetRequest(BaseModel):
    start_date: date = date(2025, 1, 1)
    days: int = Field(default=120, ge=1, le=730, validation_alias=AliasChoices("days", "num_days"))
    stores: int | list[SyntheticStore] = Field(default=2, validation_alias=AliasChoices("stores", "num_stores"))
    products: int | SyntheticProducts = Field(default=3, validation_alias=AliasChoices("products", "num_products"))
    demand_profile: Literal["steady", "seasonal", "trend_up", "promo_spikes", "epidemic_shocks"] = "steady"
    duplicate_rate: float = Field(default=0, ge=0, le=1, allow_inf_nan=False)
    missing_day_rate: float = Field(default=0, ge=0, le=1, allow_inf_nan=False)
    seed: int | None = Field(default=None, ge=0, le=4294967295)
    output_mode: Literal["dataset", "csv"] = "dataset"

    @model_validator(mode="after")
    def check_size(self):
        stores = self.stores if isinstance(self.stores, int) else len(self.stores)
        products = self.products if isinstance(self.products, int) else self.products.count
        if stores < 1 or products < 1 or stores * products * self.days > 250000:
            raise ValueError("The daily grid must contain between 1 and 250,000 rows")
        if isinstance(self.stores, list) and len({s.id for s in self.stores}) != stores:
            raise ValueError("Store IDs must be unique")
        return self


class SyntheticMetadata(BaseModel):
    seed: int
    row_count: int
    daily_grid_rows: int
    demand_profile: str
    output_mode: str
