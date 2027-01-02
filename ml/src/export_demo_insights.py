"""Export compact demo-only daily aggregates for the local Insights view."""

import json
from pathlib import Path

import pandas as pd

from Backend.app.services.insights_service import daily_groups

ROOT = Path(__file__).resolve().parents[2]

if __name__ == "__main__":
    history = pd.read_csv(ROOT / "Data/processed/featured_sales.csv",
                          usecols=["date", "store_id", "category", "units_sold", "price", "discount"])
    destination = ROOT / "frontend/public/demo-demand-insights.json"
    destination.write_text(json.dumps(daily_groups(history), separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print(f"Exported {destination.name}")
