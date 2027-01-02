# StockWise-AI

## 1. Project overview

### 1.1. Purpose

StockWise-AI is a retail inventory planning application that connects historical sales, demand forecasting, inventory policy calculations, and interactive analytics. It helps operations teams investigate stock exposure and review replenishment recommendations.

The application supports a bundled synthetic demonstration dataset and uploaded datasets. Recommendations are decision support outputs for human review.

### 1.2. Deployments

| Component | Address |
| --- | --- |
| Firebase Hosting frontend | [StockWise-AI](https://ai-stockwise.web.app/) |
| Render backend | [StockWise API](https://stockwise-ai-g5gv.onrender.com/) |
| Backend health | [GET /api/health](https://stockwise-ai-g5gv.onrender.com/api/health) |

These are the project deployment addresses. Current availability and deployed revision are not established by repository inspection.

### 1.3. Workflows

| Group | Screens | Purpose |
| --- | --- | --- |
| Operations | Overview, Inventory, Datasets | Review KPIs, filter stock records, and prepare datasets |
| Planning | Forecasts, ABC Pareto, Risk & Excess, What-If | Examine demand, revenue concentration, and replenishment scenarios |
| Intelligence & System | Insights, Settings | Explore trends and configure workspace preferences |

### 1.4. Interface

The desktop sidebar is persistent and collapsible. Below the medium breakpoint, navigation opens in a left drawer over a backdrop. The drawer closes on navigation, outside interaction, or Escape.

Shared components provide a dataset dropdown, confirmation dialogs, typed toasts, and outside-click dismissal. Item and store labels are resolved from available metadata, with identifiers shown as secondary text. Tables scroll horizontally on narrow screens and KPI strips adapt to available width.

## 2. Repository structure

### 2.1. Root

```text
StockWise-AI/
├── README.md
├── .gitignore
├── .dockerignore
├── Dockerfile
├── render.yaml
├── start-project.bat
├── frontend/
├── Backend/
├── ml/
└── Data/
```

The root Dockerfile packages the API and bundled processed data. The Render Blueprint describes the web service. The Windows launcher starts local development servers.

### 2.2. Frontend

```text
frontend/
├── README.md
├── .gitignore
├── Dockerfile
├── firebase.json
├── index.html
├── package.json
├── package-lock.json
├── vite.config.js
├── eslint.config.js
├── public/
│   ├── demo-demand-insights.json
│   ├── stockwise-template.csv
│   ├── favicon.svg
│   └── icons.svg
├── src/
│   ├── main.jsx
│   ├── App.jsx
│   ├── index.css
│   ├── assets/
│   │   ├── hero.png
│   │   ├── react.svg
│   │   └── vite.svg
│   ├── components/
│   │   ├── Layout.jsx
│   │   ├── Dropdown.jsx
│   │   ├── ConfirmDialog.jsx
│   │   ├── CustomizeDrawer.jsx
│   │   ├── SyntheticCsvDialog.jsx
│   │   ├── CustomInsightsPanel.jsx
│   │   ├── Ledger.jsx
│   │   ├── MetricStrip.jsx
│   │   ├── CoverageBar.jsx
│   │   ├── PanelControls.jsx
│   │   ├── StateFeedback.jsx
│   │   └── StatusDot.jsx
│   ├── context/
│   │   ├── AuthContext.jsx
│   │   ├── EntityNamesContext.jsx
│   │   └── ToastContext.jsx
│   ├── hooks/
│   │   ├── useEntityNames.js
│   │   └── useOutsideClick.js
│   ├── pages/
│   │   ├── OverviewPage.jsx
│   │   ├── InventoryPage.jsx
│   │   ├── DatasetsPage.jsx
│   │   ├── ForecastPage.jsx
│   │   ├── AbcAnalysisPage.jsx
│   │   ├── RiskCenterPage.jsx
│   │   ├── ScenarioPage.jsx
│   │   ├── InsightsPage.jsx
│   │   ├── SettingsPage.jsx
│   │   └── AuthPages.jsx
│   ├── services/
│   │   ├── api.js
│   │   ├── useApi.js
│   │   ├── localCache.js
│   │   ├── firebase.js
│   │   ├── firestoreService.js
│   │   ├── csvInspect.js
│   │   ├── syntheticCsv.js
│   │   ├── insightSeries.js
│   │   └── workspaceSettings.js
│   └── utils/
│       ├── entityNames.js
│       ├── formatters.js
│       └── status.js
└── tests/
    ├── api.test.js
    ├── csvInspect.test.js
    ├── entityNames.test.js
    ├── insightSeries.test.js
    ├── localCache.test.js
    └── workspaceSettings.test.js
```

The application entry point mounts React. Routes live in `App.jsx`, reusable UI lives in `components/`, and data loading and persistence helpers live in `services/`. Hosting rewrites are defined in `frontend/firebase.json`. The Dockerfile under `frontend/` contains backend-oriented instructions and expects a root build context.

### 2.3. Backend

```text
Backend/
├── requirements.txt
├── app/
│   ├── __init__.py
│   ├── app.py
│   ├── main.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── auth.py
│   │   ├── config.py
│   │   └── rate_limit.py
│   ├── repositories/
│   │   ├── __init__.py
│   │   └── data_store.py
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── analytics.py
│   │   ├── auth.py
│   │   ├── datasets.py
│   │   ├── dependencies.py
│   │   ├── health.py
│   │   ├── inventory.py
│   │   └── products.py
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── inventory.py
│   │   └── synthetic.py
│   └── services/
│       ├── __init__.py
│       ├── analytics_service.py
│       ├── custom_metrics.py
│       ├── dataset_service.py
│       ├── formula_ast.py
│       ├── insights_service.py
│       ├── inventory_service.py
│       └── synthetic_service.py
└── tests/
    ├── test_api_phase1.py
    ├── test_custom_metrics.py
    ├── test_daily_aggregation.py
    ├── test_deployment_smoke.py
    ├── test_formula_ast.py
    ├── test_hardening.py
    ├── test_hosting_and_synthetic.py
    ├── test_insights_service.py
    ├── test_process_payload.py
    ├── test_rate_limit_and_errors.py
    └── test_synthetic_service.py
```

`app.py` registers the FastAPI routers. `main.py` exposes the application for container startup. The repository layer loads dataset snapshots. Services implement analytics, dataset preparation, inventory calculations, and synthetic generation.

### 2.4. Machine learning and data

```text
ml/
├── src/
│   ├── __init__.py
│   ├── generate_data.py
│   ├── preprocess.py
│   ├── train.py
│   ├── forecast.py
│   ├── inventory.py
│   └── export_demo_insights.py
└── models/
    ├── demand_model.joblib
    ├── demand_model_eval.joblib
    ├── model_manifest.json
    └── partial_training/
        ├── demand_model.joblib
        ├── demand_model_eval.joblib
        └── model_manifest.json

Data/
├── Stockwise.db
├── raw/
│   ├── sales_data.csv
│   ├── product_catalog.csv
│   └── store_catalog.csv
├── processed/
│   ├── featured_sales.csv
│   ├── sku_metadata.csv
│   ├── preprocess_report.json
│   ├── test_predictions.csv
│   ├── sku_metrics.csv
│   ├── feature_importance.csv
│   ├── model_metrics.json
│   ├── demand_forecasts.csv
│   ├── forecast_summary.json
│   ├── inventory_recommendations.csv
│   ├── inventory_summary.json
│   └── partial_training/
│       ├── test_predictions.csv
│       ├── sku_metrics.csv
│       ├── feature_importance.csv
│       └── model_metrics.json
└── tenants/
    └── <workspace>/datasets/<dataset>/
        ├── metadata.json
        ├── job_status.json
        ├── raw/
        ├── processed/
        └── models/
```

Tenant directories represent generated working data. Their identifiers and uploaded contents are omitted. Serialized models and processed outputs reflect the local snapshot. The role of `Stockwise.db` in the deployed service is not established by the file's presence.

## 3. Technology stack

### 3.1. Frontend

| Technology | Declared version range | Role |
| --- | --- | --- |
| React and React DOM | ^19.3.1 | UI and rendering |
| React Router DOM | ^7.18.8 | Client-side routes |
| Vite | ^8.4.5 | Development and build |
| Tailwind CSS | ^4.3.5 | Responsive styling |
| Recharts | ^3.11.3 | Charts |
| Lucide React | ^1.98.0 | Icons |
| Firebase | ^13.5.1 | Firebase integration |
| IndexedDB | Browser API | Local response cache |

Version ranges come from `frontend/package.json`. The lockfile records the resolved frontend dependency tree.

### 3.2. Backend and ML

| Technology | Role |
| --- | --- |
| FastAPI, Uvicorn | HTTP application and ASGI serving |
| Pydantic | Request and response models |
| pandas, NumPy | Tabular processing and numerical operations |
| scikit-learn | Pipelines, preprocessing, regression, and evaluation |
| XGBoost | Additional regression candidate |
| Joblib | Model serialization |
| Firebase Admin | Backend Firebase integration dependency |
| python-dotenv | Environment-file support |

Backend dependencies are listed without exact version pins in `Backend/requirements.txt`. The root container uses Python 3.11.

### 3.3. Deployment and verification

Firebase Hosting serves the static frontend. Render hosts the Docker web service. ESLint, Node's test runner, fake-indexeddb, Vite builds, and backend test modules support verification.

The repository defines an HTTP health endpoint and a Blueprint health-check path. External alerting and monitoring integrations are not documented in the inspected files.

## 4. Architecture and pipelines

### 4.1. Application flow

```text
Browser → React routes → API client → FastAPI routes
                                      ├── Analytics services
                                      ├── Dataset processing
                                      └── Inventory simulation
                                                ↓
                                    Dataset snapshots and ML artifacts
```

The frontend uses Firebase integration and an API client. FastAPI routes delegate calculations to services and load processed dataset snapshots through the repository layer.

### 4.2. CSV ingestion

1. Select a CSV or generate synthetic data in Datasets.
2. Inspect headers, sample rows, missing values, and suggested mappings.
3. Map source columns to canonical fields and supply supported defaults.
4. Choose a compute mode and start processing.
5. Poll the job status until the dataset is ready or processing fails.
6. Select the resulting dataset to view its analytics.

The frontend checks the CSV extension and applies a 25 MiB file-size limit. The backend also checks configured byte and row limits. The effective deployed limits depend on runtime configuration.

Processing supports `auto`, `fast`, `standard`, and `full` modes. The request schema defaults to a 60-day forecast and permits horizons from 7 to 180 days.

### 4.3. Data preparation

The offline pipeline reads sales, product, and store catalogs. It validates required columns, finite values, dates, and daily store-product coverage. Identical duplicate observations can be removed; conflicting duplicates are rejected.

Uploaded data preparation includes column mapping, daily aggregation, and gap filling. The resulting artifacts support training, forecasting, and inventory calculations.

### 4.4. Feature engineering

Features include calendar indicators, cyclical date encodings, price differences and ratios, effective price, sales lags of 1, 7, 14, 21, and 28 days, and rolling statistics over 7, 14, and 28 days.

Lagged rolling statistics use prior observations. Warm-up rows are removed before model training.

### 4.5. Training and evaluation

| Mode | Candidates |
| --- | --- |
| `fast` | Ridge |
| `standard` | Ridge and histogram gradient boosting |
| `full` | Ridge, histogram gradient boosting, and XGBoost when available |

Training uses a chronological holdout. The pipeline compares model candidates with a 28-day moving average and a seven-day lag. Candidate selection uses holdout RMSE, followed by a refit on the available data.

The evaluation model and refitted model are stored separately. A full comparison can produce partial-training artifacts if XGBoost is unavailable.

### 4.6. Forecasting

The forecasting pipeline recursively predicts daily demand, feeding predictions into subsequent lag and rolling features. Predictions are constrained to nonnegative values.

Future price inputs use trailing averages. Weather is based on historical seasonal modes. Promotion, discount, and epidemic inputs are set to zero in the forecast implementation.

Prediction bands use holdout residual variability and a horizon adjustment. Their empirical coverage has not been independently established here.

### 4.7. Inventory policy

The inventory calculation uses forecast demand, lead time, service level, stock, costs, and historical sales variability.

It derives safety stock, reorder points, economic order quantities, days to stockout, stock value, idle capital, and suggested order quantities.

Health classifications include Healthy, Low Stock, Stockout Risk, Overstock, and Dead Stock. Revenue-ranked ABC classes use cumulative revenue thresholds around 80% and 95%. Boundary handling differs between preprocessing and inventory calculation.

### 4.8. Scenarios and exports

What-If simulations recalculate inventory metrics with adjustable service levels, lead times, demand multipliers, and holding-cost rates. Results include baseline and simulated KPIs, differences, and impacted SKUs.

The purchase-order export produces a CSV from inventory recommendations. The interface supports store filtering and optional inclusion of low-stock items.

### 4.9. Frontend state

The API client normalizes base addresses and API paths. React data hooks manage loading and error states. IndexedDB caches responses using dataset and version context.

Workspace preferences and custom insight templates use browser storage. Entity lookup maps hydrate from available product metadata and dataset labels.

## 5. Model evaluation

### 5.1. Holdout results

The following results come from the supplied evaluation report. The MAE, RMSE, MAPE, and R² values closely match the repository's saved model metrics. The report supplies sMAPE and the recomputation provenance.

| Model | MAE | RMSE | MAPE % | sMAPE % | R² |
| --- | ---: | ---: | ---: | ---: | ---: |
| MA28 | 5.120 | 8.027 | 26.662 | 34.545 | 0.8429 |
| Lag7 | 6.311 | 9.836 | 33.671 | 27.871 | 0.7641 |
| Ridge | 4.874 | 6.454 | 24.109 | 49.316 | 0.8985 |
| **Hist GBM** | **3.908** | **5.199** | **21.642** | **48.079** | **0.9341** |
| XGBoost | 11.048 | 21.722 | 21.678 | 47.988 | -0.1504 |

Hist GBM has the lowest reported RMSE and improves on MA28 by approximately 35.23%. The improvement is calculated as the difference in RMSE divided by MA28 RMSE.

The saved metrics file rounds Ridge MAPE to 24.110%; the table retains the supplied recomputation's 24.109%.

### 5.2. Evaluation scope

| Parameter | Result |
| --- | --- |
| Training window | 2025-01-29 to 2026-11-01 |
| Test window | 2026-11-02 to 2026-12-31 |
| Training rows | 64,200 |
| Test rows | 6,000 |
| Store-product SKUs | 100 |
| Positive-target test rows | 5,040 |
| Best model by RMSE | Hist GBM |
| Simulated metrics | None in the supplied evaluation |

The dataset is synthetic. Evaluation uses rolling one-day predictions with observed historical lags. These results do not measure recursive multi-day forecast accuracy or performance on real retail data.

### 5.3. Provenance and interpretation

The supplied evaluation report states that Hist GBM predictions were recomputed from the saved evaluation model. Baselines were calculated from historical lag and rolling features. Ridge and XGBoost metrics were recomputed from saved two-decimal holdout predictions.

MAPE excludes zero actuals. sMAPE includes all rows and assigns zero to zero-actual, zero-prediction pairs. The models rank differently under sMAPE and RMSE, so the RMSE winner is not the best model under every metric.

The evaluation report noted a scikit-learn version warning when reloading the model. Exact dependency compatibility should be established in a reproducible environment before relying on serialized models.

The holdout also participates in model selection. An independent final evaluation would provide a stronger estimate of generalization.

### 5.4. Supporting artifacts

`Data/processed/model_metrics.json` contains saved comparison metrics and split details. `Data/processed/test_predictions.csv` contains holdout predictions. `ml/models/model_manifest.json` identifies the selected model and features. `ml/models/demand_model_eval.joblib` contains the evaluation estimator.

## 6. Routes and API

### 6.1. Frontend routes

| Route | Screen |
| --- | --- |
| `/` | Overview |
| `/inventory` | Inventory ledger |
| `/datasets` | Dataset management |
| `/forecast` and `/forecast/:skuKey` | Demand forecasts |
| `/abc` | ABC Pareto |
| `/risk` | Risk & Excess |
| `/scenario` | What-If |
| `/insights` | Insights |
| `/settings` | Workspace settings |

### 6.2. Backend endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Application health |
| GET | `/api/analytics/dashboard` | Dashboard KPIs |
| GET | `/api/analytics/abc-analysis` | ABC tiers and Pareto data |
| GET | `/api/analytics/stockout-risk` | Reorder and excess lists |
| GET | `/api/analytics/insights` | Filtered insight aggregates |
| GET | `/api/products` | Filtered, paginated inventory |
| GET | `/api/products/{sku_key}/forecast` | Product history and forecast |
| POST | `/api/forecast/scenario` | Scenario recalculation |
| GET | `/api/inventory/export-po` | Purchase-order CSV |
| GET | `/api/datasets` | List datasets |
| POST | `/api/datasets/inspect-csv` | Inspect CSV |
| POST | `/api/datasets/generate-synthetic` | Generate synthetic dataset |
| POST | `/api/datasets/{dataset_id}/process` | Start processing |
| GET | `/api/datasets/{dataset_id}/status` | Processing status |
| POST | `/api/datasets/{dataset_id}/insights/evaluate` | Evaluate insight metrics |
| DELETE | `/api/datasets/{dataset_id}` | Delete dataset |

### 6.3. Response contracts

Product lists return `items`, `total`, and `filters`. Product forecasts include `product`, `history`, `forecast`, `test_comparison`, `model_info`, `sku_metrics`, and `is_dormant_warning`.

Scenario responses include `baseline_kpis`, `simulated_kpis`, `deltas`, `health_count_comparison`, and `impacted_skus`.

Processing requests return HTTP 202 when accepted. Other responses can include 400 for unsupported operations, 404 for missing resources, 413 for upload limits, 422 for invalid input, 429 for limits, and 503 for unavailable data.

## 7. Local development

### 7.1. Prerequisites

Use Python 3.11 to match the container, Node.js and npm compatible with the installed Vite release, and Docker for container builds. The Firebase CLI is needed to publish Hosting output.

### 7.2. Backend

From the repository root on Windows

```powershell
Set-Location Backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.app:app --reload --port 8000
```

The local health endpoint is `http://localhost:8000/api/health`. Startup depends on the available runtime configuration and data artifacts.

### 7.3. Frontend

From the repository root in a separate terminal

```powershell
Set-Location frontend
npm ci
npm run dev -- --port 5173
```

The local frontend is available at `http://localhost:5173`. The development API default is `http://localhost:8000`.

```powershell
npm run lint
npm test
npm run build
npm run preview
```

The production build is written to `frontend/dist/`.

### 7.4. Windows launcher

`start-project.bat` starts the backend and frontend in separate command windows. It expects the backend virtual environment, npm, and installed frontend dependencies.

### 7.5. Offline ML pipeline

From the repository root, with backend dependencies installed

```powershell
python ml/src/preprocess.py
python ml/src/train.py --mode standard
python ml/src/forecast.py --horizon 60
python ml/src/inventory.py
```

These commands write generated artifacts. Preserve existing outputs or specify separate output directories where supported before running them.

The synthetic generator accepts a seed, date range, and output directory.

```powershell
python ml/src/generate_data.py --help
```

### 7.6. Operational configuration

| Variable | Role |
| --- | --- |
| `VITE_API_BASE_URL` | Frontend API base address |
| `VITE_API_URL` | Alternative API base variable |
| `PORT` | Container listening port |
| `PYTHONPATH` | Python module search path |
| `PYTHONUNBUFFERED` | Container output buffering |

The frontend defaults to the Render address in production and localhost in development. No credential values are included in this document.

### 7.7. Container

Build from the repository root

```powershell
docker build -t stockwise-backend .
docker run --rm -p 8000:8000 stockwise-backend
```

The root image installs Python dependencies and libgomp1, copies the application, ML modules, and processed artifacts, and starts Uvicorn. It binds to all interfaces using `PORT` with an 8000 fallback.

## 8. Deployment and operations

### 8.1. Firebase Hosting

The Hosting configuration under `frontend/firebase.json` serves `dist` and rewrites application routes to `index.html`.

From `frontend/`, after selecting the intended Firebase project

```powershell
npm ci
npm run build
firebase deploy --only hosting
```

Build with the intended production API address. The root Firebase configuration is absent from the current working tree, so the frontend configuration is the documented entry point.

### 8.2. Render

`render.yaml` declares a Docker web service using the root Dockerfile and repository build context. The Blueprint specifies `/api/health` as its health-check path.

The Blueprint service name is `stockwise-backend`. The public address in Section 1 identifies the existing StockWise-AI deployment. Dashboard settings can differ from the Blueprint until synchronized.

### 8.3. Monitoring

Monitor the Render build and startup logs, deployment state, and `/api/health` response. Check a representative analytics response separately because a running process does not establish that every dataset is available.

The health endpoint is suitable for an external availability check. No external monitoring schedule or alert destination is established in the inspected repository.

### 8.4. Persistence and boundaries

The container includes bundled processed data. Uploaded datasets use filesystem artifacts. Durable storage across instance replacement or redeployment requires a deployment-level persistence arrangement.

The application generates recommendations and CSV exports. The repository does not establish automatic supplier ordering, live ERP synchronization, or real-time inventory reconciliation.

## 9. Troubleshooting and limitations

### 9.1. Build and startup

For frontend build failures, review dependency installation and Vite output. A large-chunk warning can occur even when a build succeeds.

For container failures, inspect the first failed build stage, the availability of referenced processed files, and the application startup output. Confirm that the process listens on the assigned port.

### 9.2. Data availability

An HTTP 503 can indicate unavailable dataset artifacts. Review the dataset status and application logs for the affected dataset. CSV processing can fail on missing columns, invalid dates, inconsistent values, or insufficient usable history.

### 9.3. Forecast limitations

The published evaluation uses synthetic data and rolling one-day predictions. Recursive forecasts can accumulate error. Future promotions and prices are not known automatically, and prediction intervals need independent calibration.

### 9.4. Inventory limitations

The preprocessing pipeline initializes pending units to zero because the raw inputs do not include open inbound orders. Recommendations can therefore differ from decisions based on actual in-transit stock.

Name resolution depends on available product metadata. The shared resolver requests up to 1,000 products, so larger catalogs may need additional lookup coverage.

### 9.5. Suggested roadmap

The following are proposed enhancements inferred from the implementation.

1. Pin backend dependencies and record the model-training environment.
2. Evaluate recursive forecasts on independent time periods and measure interval coverage.
3. Add durable storage for uploaded datasets and processing artifacts.
4. Extend product and branch lookup coverage for large catalogs.
5. Incorporate inbound orders and additional replenishment constraints.
6. Add repeatable browser checks for mobile navigation and keyboard interactions.
7. Track production health and reduce large frontend bundles.

## 10. Verification

### 10.1. Repository checks

From `frontend/`

```powershell
npm run lint
npm test
npm run build
```

Backend test modules are in `Backend/tests/`. Test results depend on the installed environment and available artifacts.

### 10.2. Publication checklist

- Review the root, frontend, backend, ML, and data paths in Section 2.
- Confirm the intended Hosting and Render deployments and health response.
- Confirm model compatibility with the installed scikit-learn version.
- Confirm persistence for uploaded datasets and review publication of generated data.
- Retain the synthetic-data and rolling-one-day evaluation limitations alongside the results.
