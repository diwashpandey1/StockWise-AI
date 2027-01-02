"""Per-user compute rate limiting with disk persistence and admin UID bypass."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import threading
import time

from ..repositories.data_store import validate_identifier
from . import config

_lock = threading.Lock()


def is_admin_uid(uid: str) -> bool:
    """Return True when uid is exempt from compute cooldown via ADMIN_UIDS."""
    return uid in config.ADMIN_UIDS


def _rate_limit_path(uid: str) -> Path:
    safe_uid = validate_identifier(uid, "uid")
    tenants_root = config.TENANTS_DIR.resolve()
    tenant_dir = (tenants_root / safe_uid).resolve()
    if not tenant_dir.is_relative_to(tenants_root) or tenant_dir == tenants_root:
        raise ValueError("Invalid tenant path")
    return tenant_dir / "rate_limit.json"


def _read_last_compute_epoch(path: Path) -> float | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    raw_epoch = payload.get("last_compute_epoch")
    if isinstance(raw_epoch, (int, float)) and math.isfinite(raw_epoch):
        return float(raw_epoch)
    raw_iso = payload.get("last_compute_at")
    if isinstance(raw_iso, str) and raw_iso:
        try:
            dt = datetime.fromisoformat(raw_iso.replace("Z", "+00:00"))
            return dt.timestamp()
        except ValueError:
            return None
    return None


def _write_rate_limit(path: Path, uid: str, epoch: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "uid": uid,
        "last_compute_epoch": epoch,
        "last_compute_at": datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(),
    }
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def check_and_record_compute(uid: str, now_epoch: float | None = None) -> int | None:
    """Enforce per-user compute cooldown.

    Returns None if the compute request is allowed (and records the new timestamp
    for non-admin users), or returns remaining retry_after_seconds (> 0) if blocked.
    """
    if is_admin_uid(uid):
        return None

    cooldown = max(0, int(config.COMPUTE_COOLDOWN_SECONDS))
    path = _rate_limit_path(uid)
    now = time.time() if now_epoch is None else float(now_epoch)

    with _lock:
        if cooldown > 0:
            last_epoch = _read_last_compute_epoch(path)
            if last_epoch is not None:
                elapsed = now - last_epoch
                if elapsed < cooldown:
                    return max(1, math.ceil(cooldown - elapsed))
        _write_rate_limit(path, uid, now)
        return None
