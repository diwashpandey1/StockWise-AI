# StockWise-AI

StockWise-AI prepares retail sales and inventory data for demand forecasting and inventory analysis.

## Firebase and Firestore

The frontend includes the Firebase web SDK and a Firestore initializer. The existing `stockwise-ai` web app in `ai-stockwise` is used for the local configuration in `frontend/.env.local`. For another environment, copy `frontend/.env.example` and supply the web app's public configuration values.

Forecasts, historical sales and recommendations remain served by FastAPI. The frontend does not store these arrays in Firestore.

The IndexedDB cache stores successful GET results when `api()` receives a `cacheContext` containing `uid`, `datasetId`, and `datasetVersion`. Pass `forceRefresh: true` to bypass a cached result. Cache helpers support dataset invalidation, user cache clearing and storage statistics. Without a cache context, requests continue directly to FastAPI.

The Firestore API and database must be provisioned before database operations can be used. The local configuration does not establish a working database connection on its own.

## Insights and workspace controls

Open Insights for demand and revenue trends, stockout timing, turnover, store risk and discount analysis. The trend and discount charts use the included demo aggregate snapshot. Regenerate it after changing the demo data with `python -m ml.src.export_demo_insights` from the repository root using the backend Python environment.

Settings, panel ordering and inventory filter presets currently persist in browser storage. The currency selector changes display units without converting amounts. The workspace settings are not synced to Firestore. The backend chart calculations are available in `Backend/app/services/insights_service.py`; a user-scoped HTTP endpoint is not connected.

## Start the application on Windows

Run `start-project.bat` from the repository root. It opens separate terminal windows for the FastAPI backend at http://localhost:8000 and the Vite frontend at http://localhost:5173. Close both windows to stop the servers.

The launcher expects `Backend/.venv` and the frontend dependencies to be present. It reports missing prerequisites without installing anything.

## Data workflow

The synthetic dataset generator writes three files to `Data/raw/` by default. The preprocessing pipeline reads those files and writes its results to `Data/processed/`.

Run from the repository root with Python, NumPy, and pandas available.

```powershell
python ml/src/generate_data.py
python ml/src/preprocess.py
```

The backend virtual environment may not contain the data science dependencies. Use an interpreter that already has NumPy and pandas installed. The scripts do not install packages.

The generator accepts `--seed`, `--start-date`, `--end-date`, and `--output-dir`. Its defaults generate daily records for five stores and twenty products from January 2025 through December 2026 using seed 42.

The preprocessing command accepts `--raw-dir`, `--out-dir`, and `--warmup-days`. The default warmup is 28 days per store-product pair. At least 28 rows are trimmed because the features include a 28-day lag.

## Files

| File | Purpose |
| --- | --- |
| `Data/raw/sales_data.csv` | Daily sales, stock, demand, prices, and retail conditions |
| `Data/raw/product_catalog.csv` | Product names, prices, costs, and lead times |
| `Data/raw/store_catalog.csv` | Store names, regions, and demand multipliers |
| `Data/processed/featured_sales.csv` | Calendar, pricing, and historical sales features with `units_sold` as the target |
| `Data/processed/sku_metadata.csv` | Current stock, recent sales, catalog costs, and revenue-based ABC classes per store-product pair |
| `Data/processed/preprocess_report.json` | Quality checks, feature lists, row counts, and inventory sanity counts |

## Preprocessing details

Sales are sorted by store-product key and date. The pipeline checks daily coverage, missing values, duplicate records, and numeric constraints. Identical duplicates are dropped and counted. Conflicting duplicates raise an error.

Lags and rolling statistics use only earlier sales within the same store-product pair. Rolling statistics shift sales by one day before calculating the window. The featured table excludes raw demand, inventory level, units ordered, and the generator's target ABC tier. The report lists the training feature columns separately from the target and identifiers.

For forecasting, split data chronologically. Use the metadata as a current inventory snapshot; its full-history statistics and ABC classes would reveal future information if joined to earlier training rows. Pricing, promotion, weather, and epidemic inputs must be available at the forecast origin for the intended forecast horizon. Multi-day forecasts also need a strategy for updating sales lags without future actuals.

Metadata revenue uses units sold multiplied by raw price. ABC classes are assigned from cumulative observed revenue across store-product pairs. Pending units are set to zero because the inputs contain no open purchase-order table. Recent windows are measured in calendar days ending on the last input date.

## Work log

### 2026-12-31 — Project launcher

- Added `start-project.bat` to launch the backend and frontend in separate Windows terminal windows.
- The launcher checks for backend Python, npm, and Vite before starting the servers.

### 2026-12-31 — Synthetic data

- Added the deterministic retail generator and generated 73,000 daily rows, 20 products, and 5 stores.
- Verified the default run, repeatability, schema, and ending inventory mix. Revenue shares were 77.47% A, 17.18% B, and 5.35% C.
- The backend environment lacked NumPy, so the run used system Python. Forecast model performance has not been evaluated.

### 2026-12-31 — Preprocessing

- Replaced the preprocessing stub with validation, past-only features, and catalog-backed SKU metadata.
- Generated 70,200 featured rows and 100 metadata rows. The default run dropped 2,800 warmup rows and found no duplicates or missing sales values.
- The inventory checks found 16 dead-stock pairs and 18 stockout-risk pairs. The report records zero historical censored days before the final 30 days.
- The backend environment still lacked NumPy. The pipeline ran with system Python without installing packages.

### 2026-12-31 — Version control

- Prepared the preprocessing code, processed outputs, and README for version control. Raw CSVs remain excluded by the repository's existing ignore rules.
