"""Generate reproducible daily retail sales and companion catalogs."""

from __future__ import annotations

import argparse
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "Data" / "raw"
SALES_COLUMNS = [
    "Date", "Store ID", "Product ID", "Category", "Region", "Inventory Level",
    "Units Sold", "Units Ordered", "Price", "Discount", "Weather Condition",
    "Promotion", "Competitor Pricing", "Seasonality", "Epidemic", "Demand",
]
PRODUCT_COLUMNS = [
    "Product ID", "Product Name", "Category", "ABC Target Tier", "Base Price",
    "Unit Cost", "Default Lead Time Days", "Ordering Cost", "Holding Cost Rate",
]
STORE_COLUMNS = ["Store ID", "Store Name", "Region", "Demand Multiplier"]


def make_catalogs(rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build stable product and store metadata."""
    names = [
        "Wireless Noise-Canceling Headphones", "Portable Bluetooth Speaker",
        "Smart Fitness Watch", "USB-C Docking Station", "Everyday Cotton Tee",
        "Classic Denim Jeans", "Organic Rolled Oats", "Extra Virgin Olive Oil",
        "Ceramic Dinner Set", "LED Desk Lamp", "Magnetic Building Blocks",
        "Wooden Puzzle Set", "Braided Charging Cable", "Screen Cleaning Kit",
        "Knitted Beanie", "Herbal Tea Sampler", "Cotton Dish Towels",
        "Stackable Storage Basket", "Mini Dinosaur Figures", "Sticker Activity Book",
    ]
    categories = ["Electronics"] * 4 + ["Clothing", "Clothing", "Groceries", "Groceries",
        "Home", "Home", "Toys", "Toys", "Electronics", "Electronics", "Clothing",
        "Groceries", "Home", "Home", "Toys", "Toys"]
    prices = np.array([129, 99, 119, 89, 28, 49, 12, 24, 55, 39, 32, 22,
                       12, 9, 16, 7, 13, 15, 11, 6], dtype=float)
    products = pd.DataFrame({
        "Product ID": [f"P{i:04d}" for i in range(1, 21)], "Product Name": names,
        "Category": categories, "ABC Target Tier": ["A"] * 4 + ["B"] * 8 + ["C"] * 8,
        "Base Price": prices, "Unit Cost": np.round(prices * rng.uniform(.55, .75, 20), 2),
        "Default Lead Time Days": rng.integers(3, 15, 20),
        "Ordering Cost": rng.choice([50., 75., 100., 150.], 20),
        "Holding Cost Rate": np.full(20, .22),
    })
    stores = pd.DataFrame({"Store ID": [f"S{i:03d}" for i in range(1, 6)],
        "Store Name": ["North Market", "South Market", "East Market", "West Market", "Central Market"],
        "Region": ["North", "South", "East", "West", "Central"],
        "Demand Multiplier": [.80, 1.10, .95, 1.30, 1.00]})
    return products, stores


def season_for(month: int) -> str:
    """Return the northern-hemisphere season for a month."""
    return ("Winter", "Spring", "Summer", "Autumn")[(month % 12) // 3]


def assign_profiles(rng: np.random.Generator) -> np.ndarray:
    """Assign private ending profiles, favoring slow movers for dead stock."""
    pairs = np.arange(100)
    preferred = pairs[(pairs % 20 >= 12) | np.isin(pairs % 20, [6, 10])]
    dead = rng.choice(preferred, 16, replace=False)
    remaining = np.setdiff1d(pairs, dead)
    # Include high-value items among the urgent alerts.
    high = rng.choice(remaining[remaining % 20 < 12], 12, replace=False)
    risk = np.concatenate([high, rng.choice(np.setdiff1d(remaining, high), 6, replace=False)])
    remaining = np.setdiff1d(remaining, risk)
    over = rng.choice(remaining, 16, replace=False)
    profiles = np.full(100, "Healthy", dtype=object)
    profiles[dead], profiles[risk], profiles[over] = "Dead Stock", "Stockout Risk", "Overstock"
    return profiles


def generate(start: pd.Timestamp, end: pd.Timestamp, seed: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, np.ndarray]:
    """Generate demand and simulate stock chronologically for each store and SKU."""
    rng = np.random.default_rng(seed)
    products, stores = make_catalogs(rng)
    dates = pd.date_range(start, end, freq="D")
    n = len(dates)
    if n == 0:
        raise ValueError("end-date must be on or after start-date")
    p = np.tile(np.arange(20), 5)
    s = np.repeat(np.arange(5), 20)
    profiles = assign_profiles(rng)
    months = dates.month.to_numpy()
    seasons = np.array([season_for(int(m)) for m in months])
    # Weather is shared by all products in a store on a given day.
    weather_by_store = np.empty((n, 5), dtype=object)
    probabilities = {"Winter": [.24, .36, .23, .17], "Spring": [.43, .34, .23, 0],
                     "Summer": [.70, .21, .09, 0], "Autumn": [.36, .36, .25, .03]}
    for season, probs in probabilities.items():
        mask = seasons == season
        if season == "Autumn":
            mask = np.isin(months, [9, 10])
        weather_by_store[mask] = rng.choice(["Sunny", "Cloudy", "Rainy", "Snowy"],
                                             size=(int(mask.sum()), 5), p=probs)
    november = months == 11
    weather_by_store[november] = rng.choice(["Sunny", "Cloudy", "Rainy", "Snowy"],
        size=(int(november.sum()), 5), p=[.34, .36, .25, .05])
    weather = weather_by_store[:, s]
    base_price = products["Base Price"].to_numpy()[p]
    price = np.round(base_price * rng.uniform(.97, 1.03, (n, 100)), 2)
    competitor = np.round(price * rng.uniform(.92, 1.08, (n, 100)), 2)
    promo = rng.random((n, 100)) < np.where(np.isin(months, [11, 12]), .14, .095)[:, None]
    discount = np.where(promo, rng.choice([10, 15, 20, 25], (n, 100), p=[.4, .3, .2, .1]),
                        np.where(rng.random((n, 100)) < .06, 5, 0))
    epidemic = np.asarray((dates >= "2025-10-06") & (dates <= "2025-10-26"))
    # Tier volumes and prices jointly produce a concentrated revenue distribution.
    base_units = np.array([36, 32, 29, 27, 15, 13, 20, 12, 9, 10, 10, 8, 12, 11, 12, 10, 11, 10, 11, 12])[p]
    amplitudes = rng.uniform(.15, .45, 20)[p]
    peak_months = np.array([12, 11, 12, 9, 5, 9, 1, 7, 11, 10, 12, 12, 8, 9, 12, 1, 4, 6, 11, 12])[p]
    annual = 1 + amplitudes * np.cos(2 * np.pi * (dates.day_of_year.to_numpy()[:, None] / 365.25 - (peak_months - .5) / 12))
    drift = rng.uniform(-.12, .18, 20)[p]
    trend = np.clip(1 + np.linspace(0, 1, n)[:, None] * drift, .85, 1.20)
    grocery = products["Category"].to_numpy()[p] == "Groceries"
    home = products["Category"].to_numpy()[p] == "Home"
    weather_effect = np.select([weather == "Sunny", weather == "Rainy", weather == "Snowy"], [1.05, .93, .88], default=1.)
    weather_effect[:, grocery | home] = 1 + (weather_effect[:, grocery | home] - 1) * .45
    rate = (base_units * stores["Demand Multiplier"].to_numpy()[s] * annual * trend
            * np.where(dates.day_of_week.to_numpy()[:, None] >= 5, 1.23, 1.)
            * np.where(np.isin(months, [11, 12])[:, None], 1.25, 1.)
            * np.where(promo, 1.35, 1.) * (1 + discount * .006)
            * np.clip((competitor / price) ** .8 * (base_price / price) ** .5, .75, 1.25)
            * weather_effect * np.where(epidemic[:, None], np.where(grocery, .88, .72), 1.))
    # Scale the phase lengths for short custom date ranges.
    scale = min(1., n / 180)
    dead_start, dead_zero = max(1, round(120 * scale)), max(1, round(60 * scale))
    remaining = np.arange(n - 1, -1, -1)
    taper = np.clip((remaining - dead_zero) / max(1, dead_start - dead_zero), 0, 1)
    rate[:, profiles == "Dead Stock"] *= taper[:, None]
    demand = rng.poisson(np.clip(rate, 0, 250)).astype(np.int64)
    stock = np.maximum(1, np.rint(base_units * 15)).astype(np.int64)
    inventory = np.zeros_like(demand)
    sold = np.zeros_like(demand)
    ordered = np.zeros_like(demand)
    lead = products["Default Lead Time Days"].to_numpy()[p]
    target = np.maximum(1, np.rint(base_units * rng.uniform(13, 17, 100))).astype(np.int64)
    threshold = np.maximum(1, np.rint(base_units * (lead + 2))).astype(np.int64)
    target = np.maximum(target, threshold + base_units * 3)
    risk = profiles == "Stockout Risk"
    over = profiles == "Overstock"
    dead = profiles == "Dead Stock"
    risk_days = np.maximum(1, np.rint(rng.integers(14, 22, 100) * scale)).astype(int)
    risk_buffer = np.where(rng.random(100) < .55, 0, np.maximum(1, np.rint(base_units * 1.3))).astype(int)
    future = np.cumsum(demand[::-1], axis=0)[::-1]
    ending_rate = demand[-min(30, n):].mean(axis=0)
    healthy = profiles == "Healthy"
    healthy_buffer = np.maximum(1, np.rint(ending_rate * rng.uniform(11, 17, 100))).astype(int)
    over_buffer = np.maximum(1, np.rint(ending_rate * rng.uniform(50, 80, 100))).astype(int)
    for day in range(n):
        left = n - 1 - day
        replenish = np.where(stock <= threshold, np.maximum(0, target - stock), 0)
        # Freeze risk replenishment after a final planned receipt.
        replenish[risk & (left < risk_days)] = 0
        final_risk = risk & (left == risk_days)
        replenish[final_risk] = np.maximum(0, future[day, final_risk] + risk_buffer[final_risk] - stock[final_risk])
        # Cap earlier risk receipts to prevent surplus at the final receipt.
        early_risk = risk & (left > risk_days) & (left <= max(1, round(45 * scale)))
        replenish[early_risk] = np.minimum(replenish[early_risk], np.maximum(0, future[day, early_risk] + risk_buffer[early_risk] - stock[early_risk]))
        if left == max(0, round(30 * scale)):
            replenish[healthy] = np.maximum(0, future[day, healthy] + healthy_buffer[healthy] - stock[healthy])
        elif left < max(0, round(30 * scale)):
            replenish[healthy] = 0
        if left == max(0, round(25 * scale)):
            replenish[over] = np.maximum(0, future[day, over] + over_buffer[over] - stock[over])
        elif left < max(0, round(25 * scale)):
            replenish[over] = 0
        if left == max(0, round(130 * scale)):
            replenish[dead] = np.maximum(0, np.rint(base_units[dead] * 115).astype(int) - stock[dead])
        elif left < max(0, round(130 * scale)):
            replenish[dead] = 0
        available = stock + replenish
        sold[day] = np.minimum(available, demand[day])
        stock = available - sold[day]
        inventory[day], ordered[day] = stock, replenish
    repeat = lambda values: np.tile(values, n)
    sales = pd.DataFrame({"Date": np.repeat(dates.strftime("%Y-%m-%d"), 100),
        "Store ID": repeat(stores["Store ID"].to_numpy()[s]), "Product ID": repeat(products["Product ID"].to_numpy()[p]),
        "Category": repeat(products["Category"].to_numpy()[p]), "Region": repeat(stores["Region"].to_numpy()[s]),
        "Inventory Level": inventory.ravel(), "Units Sold": sold.ravel(), "Units Ordered": ordered.ravel(),
        "Price": price.ravel(), "Discount": discount.ravel(), "Weather Condition": weather.ravel(),
        "Promotion": promo.astype(int).ravel(), "Competitor Pricing": competitor.ravel(),
        "Seasonality": np.repeat(seasons, 100), "Epidemic": np.repeat(epidemic.astype(int), 100), "Demand": demand.ravel()})
    return sales, products, stores, profiles


def ending_states(sales: pd.DataFrame) -> pd.DataFrame:
    """Classify ending stock using observed 30-day demand and recent sales."""
    days = sales["Date"].drop_duplicates().tolist()
    keys = ["Store ID", "Product ID"]
    recent = sales[sales["Date"].isin(days[-30:])].groupby(keys)["Demand"].mean()
    last = sales[sales["Date"] == days[-1]].set_index(keys)["Inventory Level"]
    quiet = sales[sales["Date"].isin(days[-60:])].groupby(keys)["Units Sold"].sum()
    result = pd.DataFrame({"stock": last, "daily_demand": recent, "recent_sales": quiet})
    result["coverage"] = result["stock"] / result["daily_demand"].replace(0, np.nan)
    result["state"] = np.select(
        [(result["recent_sales"] == 0) & (result["stock"] > 0), result["coverage"] <= 3,
         result["coverage"] >= 45], ["Dead Stock", "Stockout Risk", "Overstock"], default="Healthy")
    return result


def validate_dataset(sales: pd.DataFrame, products: pd.DataFrame, stores: pd.DataFrame,
                     start: pd.Timestamp, end: pd.Timestamp) -> None:
    """Assert schema, daily coverage, valid values, and ending health for full horizons."""
    for frame, columns in [(sales, SALES_COLUMNS), (products, PRODUCT_COLUMNS), (stores, STORE_COLUMNS)]:
        assert list(frame.columns) == columns, "Unexpected column order"
        assert not frame.isna().any().any(), "Null values found"
        assert np.isfinite(frame.select_dtypes(include="number").to_numpy()).all(), "Nonfinite values found"
    keys = ["Date", "Store ID", "Product ID"]
    assert not sales.duplicated(keys).any(), "Duplicate daily records"
    dates = pd.date_range(start, end).strftime("%Y-%m-%d").tolist()
    assert len(sales) == len(dates) * 100
    for _, group in sales.groupby(keys[1:]):
        assert sorted(group["Date"].tolist()) == dates, "Missing daily records"
    assert (sales[["Inventory Level", "Units Sold", "Units Ordered", "Demand"]] >= 0).all().all()
    assert (sales["Units Sold"] <= sales["Demand"]).all()
    assert (sales[["Price", "Competitor Pricing"]] > 0).all().all()
    assert not ((sales["Weather Condition"] == "Snowy") & (sales["Seasonality"] == "Summer")).any()
    if len(dates) >= 180:
        states = ending_states(sales)
        assert (states["state"] == "Dead Stock").sum() >= 12, "Too few dead-stock pairs"
        assert (states["state"] == "Stockout Risk").sum() >= 12, "Too few risk pairs"


def report(sales: pd.DataFrame, products: pd.DataFrame, stores: pd.DataFrame, paths: list[Path]) -> None:
    """Print output sizes, realized revenue shares, and inventory diagnostics."""
    for frame, path in zip([sales, products, stores], paths):
        print(f"{path} | {path.stat().st_size:,} bytes | {len(frame):,} rows")
        print(frame.head(3).to_string(index=False))
    print(f"Date range: {sales['Date'].min()} to {sales['Date'].max()}")
    revenue = sales["Units Sold"] * sales["Price"] * (1 - sales["Discount"] / 100)
    by_product = sales.assign(revenue=revenue).groupby("Product ID")["revenue"].sum()
    by_tier = by_product.groupby(products.set_index("Product ID")["ABC Target Tier"]).sum()
    print("Revenue share by target tier:", (100 * by_tier / by_tier.sum()).round(2).to_dict())
    print("Cumulative product revenue share (%):", (100 * by_product.cumsum() / by_product.sum()).round(2).to_dict())
    print("Ending states (store-product pairs):", ending_states(sales)["state"].value_counts().to_dict())
    days = sales["Date"].drop_duplicates().tolist()
    historical = sales[~sales["Date"].isin(days[-30:])]
    censored = 100 * (historical["Units Sold"] < historical["Demand"]).mean()
    print(f"Historical censored days: {censored:.2f}%" if len(historical) else "Historical censored days: n/a")


def main() -> None:
    """Parse options, generate and validate the three CSV files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--start-date", default="2025-01-01")
    parser.add_argument("--end-date", default="2026-12-31")
    parser.add_argument("--output-dir", type=Path, default=RAW)
    args = parser.parse_args()
    start, end = pd.Timestamp(args.start_date), pd.Timestamp(args.end_date)
    sales, products, stores, _ = generate(start, end, args.seed)
    validate_dataset(sales, products, stores, start, end)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    paths = [output / name for name in ["sales_data.csv", "product_catalog.csv", "store_catalog.csv"]]
    for frame, path in zip([sales, products, stores], paths):
        frame.to_csv(path, index=False, float_format="%.2f")
    report(sales, products, stores, paths)


if __name__ == "__main__":
    main()
