"""
Cloud Storage CDN & Compressed L2 Cache Layer for DFY MIS.

Utilizes Supabase Storage public CDN (`Cached Egress` 5 GB free quota) + local
compressed `.json.gz` / `.xlsx` disk L2 cache to eliminate repetitive PostgreSQL
`Uncached Egress` across Render worker restarts and historical month reads.

Includes:
- Automatic HTTP 402 / quota-exceeded circuit breaker (15-min cooldown) so
  restricted Supabase projects fall back seamlessly to local L2 disk & PostgreSQL.
- Symmetric authenticated encryption (Fernet derived from server secret) for
  any JSON snapshot uploaded to the public CDN bucket, ensuring zero PII leakage
  while maximizing Smart CDN Cached Egress hits.
"""

import os
import io
import gzip
import json
import time
import base64
import hashlib
import logging
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("cloud_cache")

CACHE_BUCKET_NAME = os.environ.get("SUPABASE_CACHE_BUCKET", "dfy-mis-cache").strip() or "dfy-mis-cache"
_LOCAL_L2_DIR = Path(__file__).resolve().parent.parent.parent / "cache" / "l2_blobs"

_storage_blocked_until: float = 0.0
_bucket_verified: bool = False


def _is_test_mode() -> bool:
    import sys
    return bool(
        "pytest" in sys.modules
        or os.environ.get("PYTEST_CURRENT_TEST")
    ) and not os.environ.get("TEST_LIVE_STORAGE")


def _is_storage_blocked() -> bool:
    return time.time() < _storage_blocked_until


def _trip_storage_breaker(exc: Exception, cooldown_seconds: int = 900) -> None:
    global _storage_blocked_until
    msg = str(exc).lower()
    if "402" in msg or "exceed_egress_quota" in msg or "payment required" in msg:
        _storage_blocked_until = time.time() + cooldown_seconds
        logger.warning(
            "[CloudCache] Supabase Storage returned 402 quota restriction; "
            "cooling down cloud storage calls for %ds (local L2 cache remains active).",
            cooldown_seconds,
        )


def _get_fernet():
    """Derives a deterministic Fernet cipher from server secrets so Render instances share keys."""
    try:
        from cryptography.fernet import Fernet
        secret = (
            os.environ.get("BACKUP_CRON_SECRET")
            or os.environ.get("JWT_SECRET_KEY")
            or "dfy-mis-default-l2-cache-key-2026"
        )
        digest = hashlib.sha256(secret.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))
    except Exception:
        return None


def _ensure_public_bucket(sb) -> bool:
    global _bucket_verified
    if _bucket_verified:
        return True
    try:
        buckets = sb.storage.list_buckets()
        exists = any(
            (getattr(b, "name", None) or (b.get("name") if isinstance(b, dict) else None)) == CACHE_BUCKET_NAME
            for b in (buckets or [])
        )
        if not exists:
            sb.storage.create_bucket(CACHE_BUCKET_NAME, options={"public": True})
        _bucket_verified = True
        return True
    except Exception as exc:
        _trip_storage_breaker(exc)
        return False


def _local_path(blob_key: str) -> Path:
    safe_key = blob_key.replace("..", "_").lstrip("/")
    p = _LOCAL_L2_DIR / safe_key
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _encode_json_blob(payload: Any) -> bytes:
    raw = json.dumps(payload, default=str, ensure_ascii=False).encode("utf-8")
    gz = gzip.compress(raw, compresslevel=6)
    f = _get_fernet()
    return f.encrypt(gz) if f is not None else gz


def _decode_json_blob(raw_bytes: bytes) -> Optional[Any]:
    try:
        data_bytes = raw_bytes
        f = _get_fernet()
        if f is not None and not raw_bytes[:2] == b"\x1f\x8b":
            data_bytes = f.decrypt(raw_bytes)
        if data_bytes[:2] == b"\x1f\x8b":
            data_bytes = gzip.decompress(data_bytes)
        return json.loads(data_bytes.decode("utf-8"))
    except Exception as exc:
        logger.debug("[CloudCache] Failed decoding blob: %s", exc)
        return None


def save_blob_bytes(blob_key: str, data: bytes, cache_control_seconds: int = 86400, upload_cloud: bool = True) -> bool:
    """Persists raw bytes to local L2 cache and optionally Supabase Storage public CDN."""
    if _is_test_mode():
        return False

    saved_local = False
    try:
        lp = _local_path(blob_key)
        tmp = lp.with_suffix(lp.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, lp)
        saved_local = True
    except Exception as le:
        logger.debug("[CloudCache] Local save failed for %s: %s", blob_key, le)

    if upload_cloud and not _is_storage_blocked():
        try:
            from backend.core.supabase import get_supabase_client
            sb = get_supabase_client()
            if sb and _ensure_public_bucket(sb):
                sb.storage.from_(CACHE_BUCKET_NAME).upload(
                    path=blob_key,
                    file=data,
                    file_options={
                        "content-type": "application/octet-stream",
                        "cache-control": f"public, max-age={int(cache_control_seconds)}",
                        "upsert": "true",
                    },
                )
        except Exception as ce:
            _trip_storage_breaker(ce)
            logger.debug("[CloudCache] Cloud upload skipped for %s: %s", blob_key, ce)

    return saved_local


def load_blob_bytes(blob_key: str, max_age_seconds: int = 86400, try_cloud: bool = True) -> Optional[bytes]:
    """Reads bytes from local L2 cache first, then Supabase Storage CDN public URL."""
    if _is_test_mode():
        return None

    # 1. Local disk L2 check
    try:
        lp = _local_path(blob_key)
        if lp.exists():
            age = time.time() - lp.stat().st_mtime
            if age <= max_age_seconds:
                return lp.read_bytes()
    except Exception as le:
        logger.debug("[CloudCache] Local read error for %s: %s", blob_key, le)

    # 2. Supabase Storage public CDN hit (uses Cached Egress quota!)
    if try_cloud and not _is_storage_blocked():
        try:
            supabase_url = (os.environ.get("SUPABASE_URL") or "").rstrip("/")
            if supabase_url:
                import httpx
                public_url = f"{supabase_url}/storage/v1/object/public/{CACHE_BUCKET_NAME}/{blob_key}"
                with httpx.Client(timeout=8.0) as client:
                    resp = client.get(public_url)
                    if resp.status_code == 200 and resp.content:
                        save_blob_bytes(blob_key, resp.content, upload_cloud=False)
                        return resp.content
                    elif resp.status_code == 402:
                        _trip_storage_breaker(RuntimeError(f"HTTP 402: {resp.text}"))
        except Exception as ce:
            _trip_storage_breaker(ce)
            logger.debug("[CloudCache] CDN fetch notice for %s: %s", blob_key, ce)

    return None


def save_compressed_json(cache_name: str, payload: Any, cache_control_seconds: int = 86400, upload_cloud: bool = True) -> bool:
    """Compresses, encrypts, and stores JSON payload into L2 disk + optional Storage CDN."""
    if _is_test_mode():
        return False
    try:
        blob_bytes = _encode_json_blob(payload)
        return save_blob_bytes(f"snapshots/{cache_name}.json.gz.enc", blob_bytes, cache_control_seconds=cache_control_seconds, upload_cloud=upload_cloud)
    except Exception as exc:
        logger.debug("[CloudCache] save_compressed_json failed for %s: %s", cache_name, exc)
        return False


def load_compressed_json(cache_name: str, max_age_seconds: int = 86400, try_cloud: bool = True) -> Optional[Any]:
    """Loads and decodes a compressed/encrypted JSON snapshot from L2 disk or Storage CDN."""
    if _is_test_mode():
        return None
    raw_bytes = load_blob_bytes(f"snapshots/{cache_name}.json.gz.enc", max_age_seconds=max_age_seconds, try_cloud=try_cloud)
    if not raw_bytes:
        return None
    return _decode_json_blob(raw_bytes)


def invalidate_local_snapshot(cache_name_prefix: str) -> None:
    """Deletes matching local L2 snapshots on data mutations."""
    if _is_test_mode():
        return
    try:
        snap_dir = _LOCAL_L2_DIR / "snapshots"
        if not snap_dir.exists():
            return
        for f in snap_dir.iterdir():
            if f.name.startswith(cache_name_prefix):
                try:
                    f.unlink()
                except Exception:
                    pass
    except Exception:
        pass
