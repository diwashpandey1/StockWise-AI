"""Firebase ID token verification and authenticated user dependency."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

from fastapi import Header, HTTPException, status

from . import config

try:
    import firebase_admin
    from firebase_admin import auth as firebase_auth
    from firebase_admin import credentials
    from firebase_admin import exceptions as firebase_exceptions
except ImportError:  # pragma: no cover - optional dependency in minimal test envs
    firebase_admin = None
    firebase_auth = None
    credentials = None
    firebase_exceptions = None

try:
    from google.auth.exceptions import DefaultCredentialsError
except ImportError:  # pragma: no cover - optional dependency in minimal test envs
    DefaultCredentialsError = None


@dataclass(frozen=True)
class AuthUser:
    uid: str
    email: str | None = None
    email_verified: bool = False


def _service_unavailable(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=detail,
    )


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _is_config_error(exc: Exception) -> bool:
    if DefaultCredentialsError is not None and isinstance(exc, DefaultCredentialsError):
        return True
    if firebase_exceptions is not None and isinstance(exc, firebase_exceptions.UnavailableError):
        return True
    message = str(exc).lower()
    return any(
        marker in message
        for marker in (
            "default credentials",
            "service account",
            "project id is required",
            "default firebase app does not exist",
            "could not automatically determine credentials",
        )
    )


def _parse_service_account_json(raw_json: str) -> dict[str, Any]:
    """Parse FIREBASE_SERVICE_ACCOUNT_JSON into a dict without logging or exposing secrets."""
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise _service_unavailable(
            "Backend authentication is not configured: FIREBASE_SERVICE_ACCOUNT_JSON is not valid JSON."
        ) from exc
    if not isinstance(parsed, dict):
        raise _service_unavailable(
            "Backend authentication is not configured: FIREBASE_SERVICE_ACCOUNT_JSON must be a JSON object."
        )
    return parsed


def _ensure_firebase_app() -> None:
    if firebase_admin is None or firebase_auth is None:
        raise _service_unavailable(
            "Backend authentication is not configured: firebase-admin SDK is not installed. "
            "Install firebase-admin and set FIREBASE_SERVICE_ACCOUNT_JSON or FIREBASE_SERVICE_ACCOUNT_PATH."
        )
    if not firebase_admin._apps:
        sa_json = getattr(config, "FIREBASE_SERVICE_ACCOUNT_JSON", None)
        sa_path = config.resolve_service_account_path(
            getattr(config, "FIREBASE_SERVICE_ACCOUNT_PATH", None)
        )

        if sa_json:
            cert_dict = _parse_service_account_json(sa_json)
            try:
                cred = credentials.Certificate(cert_dict)
                firebase_admin.initialize_app(cred)
            except Exception as exc:
                raise _service_unavailable(
                    "Backend authentication is not configured: failed to initialize Firebase Admin SDK "
                    "from FIREBASE_SERVICE_ACCOUNT_JSON."
                ) from exc
            return

        if sa_path is not None and not sa_path.exists():
            raise _service_unavailable(
                "Backend authentication is not configured: FIREBASE_SERVICE_ACCOUNT_PATH "
                f"does not exist ({sa_path})."
            )
        try:
            if sa_path is not None:
                cred = credentials.Certificate(str(sa_path))
                firebase_admin.initialize_app(cred)
            else:
                firebase_admin.initialize_app()
        except Exception as exc:
            raise _service_unavailable(
                "Backend authentication is not configured: failed to initialize Firebase Admin SDK. "
                "Set FIREBASE_SERVICE_ACCOUNT_JSON or a valid FIREBASE_SERVICE_ACCOUNT_PATH."
            ) from exc


def verify_firebase_token(token: str) -> dict[str, Any]:
    """Verify a Firebase ID token and return its decoded claims."""
    _ensure_firebase_app()
    try:
        return firebase_auth.verify_id_token(token)
    except HTTPException:
        raise
    except Exception as exc:
        if _is_config_error(exc):
            raise _service_unavailable(
                "Backend authentication is not configured: Firebase Admin credentials or project ID are missing. "
                "Set FIREBASE_SERVICE_ACCOUNT_JSON or FIREBASE_SERVICE_ACCOUNT_PATH."
            ) from exc
        raise _unauthorized("Invalid or expired authentication token") from exc


def get_current_user(authorization: str | None = Header(default=None)) -> AuthUser:
    """Extract and verify a Firebase Bearer token and require a verified email."""
    if not authorization:
        raise _unauthorized("Missing Authorization header")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized("Invalid Authorization header format")
    claims = verify_firebase_token(token.strip())
    uid = claims.get("uid") or claims.get("sub")
    if not uid:
        raise _unauthorized("Token missing user identifier")
    email = claims.get("email")
    email_verified = bool(claims.get("email_verified", False))
    if not email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification is required",
        )
    return AuthUser(uid=str(uid), email=email, email_verified=True)


def get_optional_verified_user(authorization: str | None = Header(default=None)) -> AuthUser | None:
    """Return a verified AuthUser when a valid Bearer token is provided, otherwise None."""
    if not authorization:
        return None
    try:
        return get_current_user(authorization)
    except HTTPException:
        return None
