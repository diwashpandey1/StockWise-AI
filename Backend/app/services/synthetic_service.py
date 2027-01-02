"""Generate reproducible daily sales CSVs in memory."""

import csv
import io
import math
import random
from datetime import timedelta

from ..schemas.synthetic import SyntheticCategory, SyntheticDatasetRequest, SyntheticMetadata, SyntheticStore

HEADERS = ("Date", "Branch", "Branch_Name", "Region", "Item", "Item_Name",
           "Category", "Qty", "Unit_Price", "Unit_Cost", "Competitor_Price",
           "Discount", "Promotion", "Stock", "Lead_Time_Days", "Weather", "Epidemic")
MAX_ROWS = 250_000


class SeededRandom:
    """Small deterministic generator shared with the local CSV preview."""

    def __init__(self, seed):
        self.state = seed

    def random(self):
        self.state = (1664525 * self.state + 1013904223) & 0xffffffff
        return self.state / 4294967296

    def uniform(self, low, high):
        return low + self.random() * (high - low)


def rounded(value, digits=0):
    scale = 10 ** digits
    return math.floor(value * scale + .5) / scale


def generate_synthetic(request: SyntheticDatasetRequest) -> tuple[str, SyntheticMetadata]:
    """Return CSV text and the resolved seed used to generate it."""
    seed = request.seed if request.seed is not None else random.SystemRandom().getrandbits(32)
    rng = SeededRandom(seed)
    stores = request.stores if isinstance(request.stores, list) else [
        SyntheticStore(id=f"STORE_{i + 1}", name=f"Store {i + 1}", region="Default")
        for i in range(request.stores)
    ]
    if isinstance(request.products, int):
        count, categories = request.products, [SyntheticCategory(name="General")]
    else:
        count, categories = request.products.count, request.products.categories
    products = []
    for i in range(count):
        category = categories[i % len(categories)]
        price = rounded(rng.uniform(category.min_price, category.max_price), 2)
        products.append((f"SKU_{i + 1:04}", category.name, max(price, .01), rng.uniform(8, 30)))

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(HEADERS)
    rows = 0
    for day in range(request.days):
        try:
            date = request.start_date + timedelta(days=day)
        except OverflowError as exc:
            raise ValueError("Date range exceeds the supported calendar") from exc
        for store in stores:
            for sku, category, base_price, base_demand in products:
                if rng.random() < request.missing_day_rate:
                    continue
                profile = request.demand_profile
                promo = int(profile == "promo_spikes" and day % 14 in (0, 1))
                shock = int(profile == "epidemic_shocks" and 30 <= day % 90 < 44)
                factor = 1.
                if profile == "seasonal":
                    factor += .3 * math.sin(2 * math.pi * day / 30)
                elif profile == "trend_up":
                    factor += day / max(request.days, 1)
                factor *= 2.5 if promo else 1.
                factor *= .45 if shock else 1.
                qty = max(0, int(rounded(base_demand * factor + (rng.random() - .5) * 6)))
                price = rounded(base_price * (.85 if promo else 1), 2)
                competitor = rounded(price * (.95 + rng.random() * .1), 2)
                stock = max(0, int(rounded(120 - (day % 14) * qty * .5 + rng.random() * 16 - 8)))
                weather = ("Clear", "Rain", "Cloudy")[int(rng.random() * 3)]
                record = [date.isoformat(), store.id, store.name, store.region, sku,
                          f"Item {sku}", category, qty, f"{price:.2f}", f"{rounded(price * .65, 2):.2f}",
                          f"{competitor:.2f}", 15 if promo else 0, promo, stock, 7, weather, shock]
                repeats = 2 if rng.random() < request.duplicate_rate else 1
                if rows + repeats > MAX_ROWS:
                    raise ValueError("Generated CSV exceeds 250,000 rows; reduce the grid or duplicate rate")
                for _ in range(repeats):
                    writer.writerow(record)
                    rows += 1
    if not rows:
        raise ValueError("No rows generated; reduce missing_day_rate")
    return output.getvalue(), SyntheticMetadata(seed=seed, row_count=rows,
        daily_grid_rows=len(stores) * count * request.days,
        demand_profile=request.demand_profile, output_mode=request.output_mode)
