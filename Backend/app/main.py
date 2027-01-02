"""ASGI entry point for deployment."""

from fastapi.middleware.cors import CORSMiddleware

from .app import app, cors_allow_credentials
from .core.config import ALLOWED_ORIGINS

if not any(m.cls is CORSMiddleware for m in app.user_middleware):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=cors_allow_credentials(ALLOWED_ORIGINS),
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "X-Dataset-Id"],
        expose_headers=["Retry-After"],
    )

__all__ = ["app"]
