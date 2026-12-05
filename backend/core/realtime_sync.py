"""
Lightweight Sync Revision Tracker & Optional Supabase Realtime Cache Invalidator.

- Tracks in-process revision counters (`rev`, per-month, per-district) for ~80-byte
  `/api/sync-version` delta-check responses (avoids full dashboard fetches when idle).
- Optionally connects to Supabase Realtime (`realtime.AsyncRealtimeClient`) at FastAPI
  startup to receive external DB change events and keep Render caches synchronized
  with near-zero polling overhead. Degrades silently on HTTP 402 / quota / test runs.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from backend.core.cache import cache

_IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _norm_dist(district: Optional[str]) -> str:
    if not district or str(district).strip().lower() == "all":
        return ""
    try:
        from backend.core.helpers import canonicalize_district
        return canonicalize_district(district)
    except Exception:
        return str(district).strip()


def _ist_now() -> datetime:
    return datetime.now(_IST_TZ)

logger = logging.getLogger(__name__)

_state_lock = threading.Lock()
_sync_state: Dict[str, Any] = {
    "rev": 1,
    "last_mutation_ts": _ist_now().replace(microsecond=0).isoformat(),
    "months": {},
    "districts": {},
    "realtime_active": False,
}

# Deduplicate echoes when this Render worker itself just mutated Postgres
_LOCAL_DOC_MUTATIONS: Dict[str, float] = {}
_LOCAL_ECHO_WINDOW_SEC = 5.0

_realtime_task: Optional[asyncio.Task] = None
_realtime_stop_event: Optional[asyncio.Event] = None
_realtime_blocked_until: float = 0.0


def _is_test_runtime() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("PYTEST_VERSION"))


def bump_sync_version(
    district: Optional[str] = None,
    month_prefix: Optional[str] = None,
    doc_id: Optional[str] = None,
    record_local_echo: bool = True,
) -> int:
    """Atomically increment global + scoped sync revisions."""
    now_iso = _ist_now().replace(microsecond=0).isoformat()
    now_mono = time.monotonic()
    c_dist = _norm_dist(district)
    m_key = str(month_prefix or "").strip()[:7]

    with _state_lock:
        _sync_state["rev"] += 1
        new_rev = _sync_state["rev"]
        _sync_state["last_mutation_ts"] = now_iso
        if m_key:
            _sync_state["months"][m_key] = _sync_state["months"].get(m_key, 0) + 1
        if c_dist:
            _sync_state["districts"][c_dist] = _sync_state["districts"].get(c_dist, 0) + 1
        if record_local_echo and doc_id:
            _LOCAL_DOC_MUTATIONS[str(doc_id).strip()] = now_mono
            if len(_LOCAL_DOC_MUTATIONS) > 500:
                cutoff = now_mono - 30.0
                stale_keys = [k for k, ts in _LOCAL_DOC_MUTATIONS.items() if ts < cutoff]
                for k in stale_keys[:250]:
                    _LOCAL_DOC_MUTATIONS.pop(k, None)
    return new_rev


def get_sync_version(
    month: Optional[str] = None,
    district: Optional[str] = None,
) -> Dict[str, Any]:
    """Return a tiny ~80-byte revision snapshot for fast client polling checks."""
    c_dist = _norm_dist(district)
    m_key = str(month or "").strip()[:7]

    with _state_lock:
        payload: Dict[str, Any] = {
            "rev": _sync_state["rev"],
            "last_mutation_ts": _sync_state["last_mutation_ts"],
            "realtime_active": bool(_sync_state["realtime_active"]),
        }
        if m_key:
            payload["month_rev"] = _sync_state["months"].get(m_key, 0)
        if c_dist:
            payload["district_rev"] = _sync_state["districts"].get(c_dist, 0)
        return payload


def _recently_mutated_locally(doc_id: Optional[str]) -> bool:
    if not doc_id:
        return False
    key = str(doc_id).strip()
    now_mono = time.monotonic()
    with _state_lock:
        ts = _LOCAL_DOC_MUTATIONS.get(key)
        return bool(ts and (now_mono - ts) < _LOCAL_ECHO_WINDOW_SEC)


def _handle_realtime_change(payload: Any) -> None:
    """Process an incoming Realtime postgres_changes payload safely."""
    try:
        data = getattr(payload, "data", None)
        if data is None and isinstance(payload, dict):
            data = payload.get("data") or payload
        if not isinstance(data, dict):
            table = str(getattr(data, "table", "") or "").lower()
            rec = getattr(data, "record", None) or getattr(data, "old_record", None) or {}
        else:
            table = str(data.get("table") or "").lower()
            rec = data.get("record") or data.get("old_record") or {}

        if not isinstance(rec, dict):
            rec = {}

        if table == "daily_field_reports":
            doc_id = str(rec.get("id") or rec.get("doc_id") or "").strip()
            if _recently_mutated_locally(doc_id):
                return
            dist = _norm_dist(rec.get("working_place") or rec.get("district") or "")
            date_str = str(rec.get("date_of_reporting") or "")[:10]
            month_prefix = date_str[:7] if len(date_str) >= 7 else ""
            if month_prefix:
                cache.delete(f"shared_raw_month_{month_prefix}")
                cache.delete_prefix(f"shared_raw_month_{month_prefix}_")
                cache.delete_prefix(f"kpi_agg_{month_prefix}")
            if dist:
                slug = dist.lower().replace(" ", "_")
                cache.delete_prefix(f"cascade_alerts_{slug}_")
            cache.delete_prefix("cascade_alerts_all_")
            cache.delete_prefix("today_attendance_radar_")
            bump_sync_version(district=dist, month_prefix=month_prefix, doc_id=doc_id, record_local_echo=False)
        elif table == "attendance_leaves":
            cache.delete_prefix("today_attendance_radar_")
            cache.delete_prefix("attendance_roster_")
            bump_sync_version(record_local_echo=False)
        elif table == "staff_directory":
            cache.delete_prefix("shared_staff_directory_raw")
            cache.delete_prefix("attendance_roster_")
            cache.delete_prefix("today_attendance_radar_")
            bump_sync_version(record_local_echo=False)
    except Exception as exc:
        logger.debug(f"[realtime-sync] Change handler notice: {exc}")


def _get_supabase_key() -> str:
    return (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        or os.environ.get("SUPABASE_SERVICE_KEY")
        or os.environ.get("SUPABASE_KEY")
        or ""
    ).strip()


async def _realtime_worker_loop() -> None:
    """Maintain optional WebSocket subscription to Supabase Realtime postgres_changes."""
    global _realtime_blocked_until
    backoff_sec = 5.0

    while _realtime_stop_event and not _realtime_stop_event.is_set():
        if time.monotonic() < _realtime_blocked_until:
            await asyncio.sleep(30.0)
            continue

        sb_url = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
        sb_key = _get_supabase_key()
        if not sb_url or not sb_key:
            return

        ws_base = sb_url.replace("https://", "wss://").replace("http://", "ws://")
        ws_url = f"{ws_base}/realtime/v1"

        client = None
        connected_at = time.monotonic()
        try:
            from realtime import AsyncRealtimeClient, RealtimePostgresChangesListenEvent

            client = AsyncRealtimeClient(
                ws_url,
                token=sb_key,
                auto_reconnect=False,
                params={"apikey": sb_key},
                hb_interval=25,
                max_retries=1,
            )
            await client.connect()
            channel = client.channel("dfy-mis-db-sync")
            tables = ["daily_field_reports", "attendance_leaves"]
            if (os.environ.get("REALTIME_INCLUDE_STAFF", "false") or "").strip().lower() in ("1", "true", "yes"):
                tables.append("staff_directory")
            for tbl in tables:
                channel.on_postgres_changes(
                    RealtimePostgresChangesListenEvent.All,
                    _handle_realtime_change,
                    table=tbl,
                    schema="public",
                )
            await channel.subscribe()

            with _state_lock:
                _sync_state["realtime_active"] = True
            logger.info("[realtime-sync] Connected to Supabase Realtime postgres_changes")

            # Hold connection open cleanly without calling deprecated no-op client.listen()
            while _realtime_stop_event and not _realtime_stop_event.is_set():
                if not getattr(client, "is_connected", False):
                    break
                try:
                    await asyncio.wait_for(_realtime_stop_event.wait(), timeout=15.0)
                    break
                except asyncio.TimeoutError:
                    continue
        except asyncio.CancelledError:
            break
        except Exception as exc:
            err_str = str(exc).lower()
            if "402" in err_str or "quota" in err_str or "payment" in err_str:
                _realtime_blocked_until = time.monotonic() + 900.0
                logger.info("[realtime-sync] Supabase 402/quota cooldown (900s); using in-process sync revisions.")
            else:
                logger.debug(f"[realtime-sync] Connection notice: {exc}")
        finally:
            with _state_lock:
                _sync_state["realtime_active"] = False
            if client is not None:
                child_tasks = [
                    t for t in (
                        getattr(client, "_listen_task", None),
                        getattr(client, "_heartbeat_task", None),
                    )
                    if t is not None
                ]
                try:
                    await client.close()
                except BaseException:
                    pass
                if child_tasks:
                    try:
                        await asyncio.gather(*child_tasks, return_exceptions=True)
                    except BaseException:
                        pass

        # Only reset backoff if the connection stayed healthy for > 60s
        if (time.monotonic() - connected_at) > 60.0:
            backoff_sec = 5.0
        if _realtime_stop_event and not _realtime_stop_event.is_set():
            await asyncio.sleep(backoff_sec)
            backoff_sec = min(backoff_sec * 2.0, 300.0)


async def start_realtime_invalidator() -> None:
    """Start background Supabase Realtime listener if explicitly enabled and not in test mode."""
    global _realtime_task, _realtime_stop_event
    if _is_test_runtime():
        return
    enabled = (os.environ.get("ENABLE_SUPABASE_REALTIME", "false") or "").strip().lower()
    if enabled not in ("1", "true", "yes", "on"):
        return
    sb_url = (os.environ.get("SUPABASE_URL") or "").strip()
    sb_key = _get_supabase_key()
    if not sb_url or not sb_key:
        return
    if _realtime_task and not _realtime_task.done():
        return
    _realtime_stop_event = asyncio.Event()
    _realtime_task = asyncio.create_task(_realtime_worker_loop())


async def stop_realtime_invalidator() -> None:
    """Cleanly stop the background Realtime listener on FastAPI shutdown."""
    global _realtime_task, _realtime_stop_event
    if _realtime_stop_event:
        _realtime_stop_event.set()
    if _realtime_task and not _realtime_task.done():
        _realtime_task.cancel()
        try:
            await _realtime_task
        except BaseException:
            pass
    _realtime_task = None
    _realtime_stop_event = None
    with _state_lock:
        _sync_state["realtime_active"] = False
