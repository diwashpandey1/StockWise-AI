from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import ALLOWED_ORIGINS
from .repositories.data_store import store
from .routes.analytics import router as analytics_router
from .routes.auth import router as auth_router
from .routes.datasets import router as datasets_router
from .routes.health import router as health_router
from .routes.inventory import router as inventory_router
from .routes.products import router as products_router

logger = logging.getLogger(__name__)


def cors_allow_credentials(origins: list[str]) -> bool:
    """Allow credentials only when explicit non-wildcard origins are configured."""
    return bool(origins) and all(origin and "*" not in origin for origin in origins)


def configure_cors(target_app: FastAPI, origins: list[str] | None = None) -> None:
    """Attach CORSMiddleware once using explicit allowed origins."""
    resolved = ALLOWED_ORIGINS if origins is None else origins
    if any(m.cls is CORSMiddleware for m in target_app.user_middleware):
        return
    target_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved,
        allow_credentials=cors_allow_credentials(resolved),
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "X-Dataset-Id"],
        expose_headers=["Retry-After"],
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        store.load()
    except Exception:
        logger.exception("Failed to load default demo snapshot during startup")
    yield


app = FastAPI(title="StockWise-AI API", lifespan=lifespan)
configure_cors(app, ALLOWED_ORIGINS)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {"service": "StockWise-AI API", "status": "ok", "health": "/api/health"}


app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(datasets_router, prefix="/api")
app.include_router(analytics_router, prefix="/api")
app.include_router(products_router, prefix="/api")
app.include_router(inventory_router, prefix="/api")
