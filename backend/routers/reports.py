import os
import io
import re
import gc
import json
import json as _json
import math
import time
import asyncio
import calendar
import logging
from datetime import datetime, timedelta, date as dt_date, timezone
from typing import Optional, List, Dict, Any, Tuple, Set
from collections import defaultdict
from fastapi import APIRouter, HTTPException, Depends, Query, BackgroundTasks, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)

from backend.core.database import db, project_id, ENABLE_IN_MEMORY_DERIVATION
from backend.core.cache import cache, release_process_memory
from backend.core.realtime_sync import get_sync_version
from backend.core.security import get_current_admin, verify_password, get_optional_admin
from backend.core.helpers import (
    get_ist_now,
    format_to_ist_time,
    parse_to_ist_datetime,
    normalize_timestamp_str,
    canonicalize_district,
    normalize_staff_key,
    is_officer_name_match,
    get_previous_month,
    canonicalize_fo_name,
    get_profile_cache_key,
    evict_officer_profile_cache,
    get_reporting_cutoff_hour,
    get_active_operational_month,
    DEFAULT_BIHAR_DISTRICTS,
    log_admin_activity,
    get_month_date_range,
    resolve_staff_and_district_ids,
    check_patient_id_90day_notification_duplicate,
    check_patient_ids_90day_notification_duplicates_batch
)
from backend.core.master_ledger import (
    get_raw_monthly_reports,
    get_cached_staff_directory_raw,
    get_cached_staff_targets_for_month,
    format_dashboard_record,
    get_last_mutation_str,
    get_delta_monthly_reports,
    get_deleted_report_ids_since,
    _is_mock_db_env,
    _build_hydrated_reports_sql,
    _hydrate_pg_report_rows,
    DELETED_REPORTS_TOMBSTONES,
    record_report_mutation,
    upsert_in_memory_report,
    is_exempt_day,
    calculate_reporting_streak,
    compute_profile_response,
    get_directory,
    invalidate_staff_directory_cache
)
from backend.core.styles import (
    safe_filename,
    ExcelStreamingResponse,
    style_excel_worksheet,
    rows_to_styled_excel_bytes,
    EXCEL_HEADER_BORDER,
    EXCEL_THIN_BORDER,
    EXCEL_TOTAL_ROW_BORDER
)
from backend.routers.targets import get_targets
from backend.core.supabase import (
    get_postgres_connection,
    get_db_connection,
    pg_query_table,
    pg_fetch_one,
    pg_upsert_row,
    pg_update_row,
    pg_delete_rows,
    pg_execute_raw,
    get_active_db,
)

router = APIRouter(tags=["reports"])


class DailyActivityReport(BaseModel):
    date_of_reporting: Optional[str] = None
    working_place: str
    fo_name: str
    pin: str
    
    notification_ids: List[str] = []
    hiv_dm_ids: List[str] = []
    dbt_ids: List[str] = []
    sample_collection_ids: List[str] = []
    sample_tested_ids: List[str] = []
    outcome_assigned_ids: List[str] = []
    home_visit_ids: List[str] = []
    contact_tracing_ids: List[str] = []
    follow_up_ids: List[str] = []
    face_to_face_ids: List[str] = []
    presumptive_ids: List[str] = []
    documents_ids: List[str] = []
    fdc_provided_ids: List[str] = []
    fdc_details: Optional[List[Dict[str, Any]]] = []
    kit_consumption_ids: List[str] = []
    differentiated_tb_ids: List[str] = []
    tpt_treatment_start_ids: List[str] = []
    tpt_presumptive_ids: List[str] = []
    adhar_face_authentication_ids: List[str] = []
    consent_with_id_ids: List[str] = []
    culture_dst_ids: List[str] = []
    
    remark: Optional[str] = ""
    
    doctor_store_visits_count: Optional[int] = 0
    visited_names: List[str] = []
    morning_km: Optional[int] = 0
    evening_km: Optional[int] = 0
    morning_km_photo_url: Optional[str] = ""
    evening_km_photo_url: Optional[str] = ""
    is_override_used: Optional[bool] = False

class DashboardRequest(BaseModel):
    month_prefix: str
    districts: Optional[str] = None
    force_refresh: Optional[bool] = False
    since: Optional[str] = None
    cached_count: Optional[int] = None




@router.get("/get-directory")
async def get_directory_endpoint():
    return await get_directory()


DASHBOARD_DATA_SEMAPHORE = asyncio.Semaphore(1)

@router.post("/admin/dashboard-data")
async def get_dashboard_data(req: DashboardRequest, admin: dict = Depends(get_current_admin)):
    async with DASHBOARD_DATA_SEMAPHORE:
        try:
            user_tag = admin.get("user_id") or admin.get("username") or "admin"
            cache_key = f"dash_{req.month_prefix}_{req.districts or 'all'}_{user_tag}"
            last_mut_str = get_last_mutation_str()

            allowed_dist_set = None
            if req.districts and req.districts.strip() and req.districts.strip() != "All":
                allowed_dist_set = set([canonicalize_district(d.strip()) for d in req.districts.split(",") if d.strip()])

            # Strict RBAC: Intercept Sub-Admin queries to enforce assigned districts
            if admin.get("role") == "SUB_ADMIN":
                raw_dists = admin.get("allowed_districts") or admin.get("districts") or []
                user_allowed = set([canonicalize_district(d) for d in raw_dists])
                if "All" not in user_allowed:
                    if allowed_dist_set:
                        allowed_dist_set = allowed_dist_set.intersection(user_allowed)
                    else:
                        allowed_dist_set = user_allowed

            # Delta Sync Guard: Check if client has existing valid cache
            if req.since and req.cached_count and not req.force_refresh:
                since_str = normalize_timestamp_str(req.since)
                recent_deletions = get_deleted_report_ids_since(since_str, allowed_dist_set)

                if since_str >= last_mut_str:
                    # 0 DB reads!
                    return {
                        "status": "success",
                        "mode": "NO_CHANGE",
                        "records": [],
                        "synced_at": last_mut_str,
                        "deleted_ids": recent_deletions
                    }

                # 1. SQL-Direct DELTA fetch when full month is not cached in Render RAM
                delta_raw = await get_delta_monthly_reports(req.month_prefix, req.since, district_filter=allowed_dist_set)
                if delta_raw is not None:
                    delta_records = []
                    for d in delta_raw:
                        formatted = format_dashboard_record(d, allowed_dist_set)
                        if formatted:
                            delta_records.append(formatted)
                    return {
                        "status": "success",
                        "mode": "NO_CHANGE" if not delta_records else "DELTA",
                        "records": delta_records,
                        "synced_at": last_mut_str,
                        "deleted_ids": recent_deletions
                    }

                # 2. Fallback: Serve DELTA from already-warm in-memory raw reports (or mock DB)
                raw_docs = await get_raw_monthly_reports(req.month_prefix, force=False, district_filter=allowed_dist_set)
                if raw_docs is not None:
                    delta_records = []
                    for d in raw_docs:
                        mod_ts = normalize_timestamp_str(d.get("last_edited_at") or d.get("timestamp_completed") or d.get("submitted_at") or d.get("timestamp") or "")
                        if mod_ts > since_str:
                            formatted = format_dashboard_record(d, allowed_dist_set)
                            if formatted:
                                delta_records.append(formatted)

                    return {
                        "status": "success",
                        "mode": "DELTA",
                        "records": delta_records,
                        "synced_at": last_mut_str,
                        "deleted_ids": recent_deletions
                    }

            if req.force_refresh:
                record_report_mutation("force_refresh", date=f"{req.month_prefix}-01")
                # Scoped invalidation: never nuke unrelated months, other districts' registries, or staff directory
                cache.delete_prefix(f"dash_{req.month_prefix}_")
                cache.delete_prefix(f"dupe_audit_{req.month_prefix}")
                cache.delete_prefix(f"statewide_top_{req.month_prefix}")
                if allowed_dist_set:
                    dist_tag = "_".join(sorted(allowed_dist_set)).replace(" ", "_").lower()
                    cache.delete(f"shared_raw_month_{req.month_prefix}_{dist_tag}")
                    for d_name in allowed_dist_set:
                        cache.delete_prefix(f"dist_notif_registry_{d_name}_")
                        cache.delete_prefix(f"cascade_alerts_{d_name}_")
                else:
                    cache.delete_prefix(f"shared_raw_month_{req.month_prefix}")
                    cache.delete_prefix("attendance_")
                    cache.delete_prefix("cascade_alerts_")
                    try:
                        snap_path = f"cache/dash_{req.month_prefix}.json"
                        if os.path.exists(snap_path):
                            os.remove(snap_path)
                    except Exception:
                        pass
            else:
                cached = cache.get(cache_key)
                if cached is not None:
                    if isinstance(cached, dict) and "records" in cached:
                        cached["synced_at"] = last_mut_str
                        cached["mode"] = "FULL"
                    return cached

            # Load from shared monthly reports cache
            records = []
            try:
                raw_docs = await get_raw_monthly_reports(req.month_prefix, force=bool(req.force_refresh), district_filter=allowed_dist_set)
                for data in raw_docs:
                    rec = format_dashboard_record(data, allowed_dist_set)
                    if rec:
                        records.append(rec)
            except Exception as fe:
                print(f"Firestore dashboard-data query notice (quota/network): {fe}")
                snap_path = f"cache/dash_{req.month_prefix}.json"
                if os.path.exists(snap_path):
                    try:
                        with open(snap_path, "r", encoding="utf-8") as f:
                            records = json.load(f)
                            if allowed_dist_set:
                                records = [r for r in records if canonicalize_district(r.get("working_place") or r.get("district", "")) in allowed_dist_set]
                    except Exception:
                        pass
            finally:
                release_process_memory()

            res = {
                "status": "success",
                "mode": "FULL",
                "records": records,
                "synced_at": last_mut_str,
                "deleted_ids": []
            }
            cur_op_m = get_ist_now().strftime("%Y-%m")
            if not req.month_prefix or req.month_prefix >= cur_op_m:
                cache.set(cache_key, res, ttl=90) # Short 90s burst cache for active month only (client IndexedDB holds FULL)
            return res
        except HTTPException:
            raise
        except Exception as e:
            return {"records": [], "notice": "Firestore quota fallback"}

@router.get("/api/system-version")
async def get_system_version():
    return {"status": "success", "version": "2.8.3", "min_supported_version": "2.8.0"}



async def resolve_effective_reporting_date(
    fo_name: str, 
    working_place: str, 
    requested_date: Optional[str] = None
) -> str:
    """
    Stealth Reporting Cutoff Engine:
    Submissions before cutoff hour (11:00 AM IST daily, 12:00 PM Noon on 1st of month)
    unconditionally map to yesterday (D - 1), regardless of whether yesterday's report
    already exists in daily_field_reports.
    Submissions at or after cutoff hour strictly map to today.
    Explicit historical edits older than yesterday (< yesterday_str) are strictly respected.
    """
    now_ist = get_ist_now()
    today_str = now_ist.strftime("%Y-%m-%d")
    yesterday_str = (now_ist - timedelta(days=1)).strftime("%Y-%m-%d")

    # Respect explicit historical edits older than yesterday
    if requested_date and requested_date < yesterday_str:
        return requested_date

    # Unconditional cutoff: submissions before cutoff hour strictly map to yesterday
    cutoff_hour = get_reporting_cutoff_hour(now_ist)
    if now_ist.hour < cutoff_hour:
        return yesterday_str

    return today_str

class CheckStatusRequest(BaseModel):
    working_place: str
    fo_name: str
    date: str

@router.post("/check-today-status")
async def check_today_status(req: CheckStatusRequest):
    try:
        c_wp = canonicalize_district(req.working_place)
        candidate_ids = [
            f"{c_wp}_{req.fo_name}_{req.date}".replace(" ", "_").lower(),
            f"{req.working_place}_{req.fo_name}_{req.date}".replace(" ", "_").lower(),
        ]
        if "aurangabad" in c_wp.lower():
            candidate_ids.append(f"aurangabad-bi_{req.fo_name}_{req.date}".replace(" ", "_").lower())
            candidate_ids.append(f"aurangabad_{req.fo_name}_{req.date}".replace(" ", "_").lower())
        if "champaran" in c_wp.lower():
            candidate_ids.append(f"purba champaran_{req.fo_name}_{req.date}".replace(" ", "_").lower())
            candidate_ids.append(f"east champaran_{req.fo_name}_{req.date}".replace(" ", "_").lower())
        if "bhojpur" in c_wp.lower():
            candidate_ids.append(f"bhojpur_{req.fo_name}_{req.date}".replace(" ", "_").lower())
        candidate_ids = list(dict.fromkeys(candidate_ids))

        primary_id = candidate_ids[0]
        cache_key = f"status_{primary_id}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        res = {"status": "not_started"}
        try:
            clean_fo_alpha = re.sub(r'[^a-z0-9]', '', req.fo_name.lower())
            rows = pg_execute_raw(
                """
                SELECT * FROM daily_field_reports
                WHERE (date_of_reporting = %s::date OR date_of_reporting::text LIKE %s)
                  AND (LOWER(TRIM(working_place)) = LOWER(TRIM(%s)) OR LOWER(TRIM(working_place)) = LOWER(TRIM(%s)))
                  AND (
                      LOWER(TRIM(fo_name)) = LOWER(TRIM(%s))
                      OR REGEXP_REPLACE(LOWER(fo_name), '[^a-z0-9]', '', 'g') = %s
                      OR legacy_doc_id = ANY(%s)
                  )
                ORDER BY id DESC LIMIT 1
                """,
                [req.date, f"{req.date}%", c_wp, req.working_place, req.fo_name, clean_fo_alpha, candidate_ids],
                fetch=True
            )
            if rows:
                res = {"status": "completed", "submission_count": 1, "data": dict(rows[0])}
            else:
                for cid in candidate_ids:
                    doc = pg_fetch_one("daily_field_reports", filters={"legacy_doc_id": cid})
                    if doc:
                        res = {"status": "completed", "submission_count": 1, "data": doc}
                        break
        except Exception as fe:
            print(f"Check status read notice (PG): {fe}")

        now_ist = get_ist_now()
        today_str = now_ist.strftime("%Y-%m-%d")
        cutoff_hour = get_reporting_cutoff_hour(now_ist)
        if res.get("status") != "completed" and now_ist.hour < cutoff_hour and req.date == today_str:
            yesterday_str = (now_ist - timedelta(days=1)).strftime("%Y-%m-%d")
            yesterday_candidate_ids = [
                f"{c_wp}_{req.fo_name}_{yesterday_str}".replace(" ", "_").lower(),
                f"{req.working_place}_{req.fo_name}_{yesterday_str}".replace(" ", "_").lower(),
            ]
            if "aurangabad" in c_wp.lower():
                yesterday_candidate_ids.append(f"aurangabad-bi_{req.fo_name}_{yesterday_str}".replace(" ", "_").lower())
                yesterday_candidate_ids.append(f"aurangabad_{req.fo_name}_{yesterday_str}".replace(" ", "_").lower())
            if "champaran" in c_wp.lower():
                yesterday_candidate_ids.append(f"purba champaran_{req.fo_name}_{yesterday_str}".replace(" ", "_").lower())
                yesterday_candidate_ids.append(f"east champaran_{req.fo_name}_{yesterday_str}".replace(" ", "_").lower())
            if "bhojpur" in c_wp.lower():
                yesterday_candidate_ids.append(f"bhojpur_{req.fo_name}_{yesterday_str}".replace(" ", "_").lower())
            yesterday_candidate_ids = list(dict.fromkeys(yesterday_candidate_ids))

            try:
                for ycid in yesterday_candidate_ids:
                    ydoc = pg_fetch_one("daily_field_reports", filters={"legacy_doc_id": ycid})
                    if ydoc:
                        yd = ydoc
                        created_today = False
                        for field in ("timestamp_completed", "submitted_at", "created_at", "updated_at"):
                            val = yd.get(field)
                            if val is not None:
                                if hasattr(val, "strftime") and val.strftime("%Y-%m-%d") == today_str:
                                    created_today = True
                                    break
                                elif today_str in str(val):
                                    created_today = True
                                    break

                        if created_today:
                            res = {"status": "completed", "submission_count": 1, "data": yd}
                            break
            except Exception as yfe:
                print(f"Check yesterday status notice: {yfe}")
                
        cache.set(cache_key, res, ttl=60)
        return res
    except Exception as e:
        return {"status": "not_started"}

async def fetch_district_notification_registry(clean_dist: str, months: int = 3) -> Dict[str, Any]:
    """
    Fetches deduplicated district notification registry for the past N months (~90 days).
    Caches in memory with 2-hour TTL (key: dist_notif_registry_{clean_dist}_{cur_month_str}_{months}).
    Returns dict: {"status": "success", "district": clean_dist, "total_count": ..., "registry": registry, "cached_at": ...}
    """
    clean_dist = canonicalize_district(clean_dist.strip()) if clean_dist else ""
    if not clean_dist:
        return {"status": "error", "district": "", "total_count": 0, "registry": {}, "cached_at": ""}

    now = get_ist_now()
    cur_month_str = now.strftime("%Y-%m")
    cache_key = f"dist_notif_registry_{clean_dist}_{cur_month_str}_{months}"
    cached = cache.get(cache_key)
    if cached is not None and isinstance(cached, dict) and "registry" in cached:
        return cached

    # Calculate start date (months ago)
    start_date = (now - timedelta(days=max(30, months * 30))).strftime("%Y-%m-01")
    end_date = now.strftime("%Y-%m-%d")

    target_places = list(dict.fromkeys([
        clean_dist, 
        clean_dist.title(), 
        clean_dist.lower(), 
        clean_dist.upper()
    ]))[:10]

    from backend.core.cloud_cache import load_compressed_json, save_compressed_json
    dist_slug = clean_dist.lower().replace(" ", "_")
    snap_name = f"notif_reg_{dist_slug}_{months}"
    l2_snap = load_compressed_json(snap_name, max_age_seconds=43200, try_cloud=True)
    snap_base_start = (l2_snap or {}).get("start_date") if isinstance(l2_snap, dict) else None
    snap_since_ts = (l2_snap or {}).get("max_created_at") if isinstance(l2_snap, dict) else None

    registry = {}
    import json as _json

    relational_rows = []
    max_created_at = snap_since_ts or ""
    try:
        if isinstance(l2_snap, dict) and isinstance(l2_snap.get("registry"), dict) and snap_base_start == start_date and snap_since_ts:
            # Incremental delta on top of L2 snapshot: fetches ONLY reports created/edited since snapshot!
            delta_sql = """
                SELECT DISTINCT ON (k.patient_id)
                       k.patient_id AS notification_id,
                       COALESCE(r.legacy_doc_id, r.id::text) AS doc_id,
                       r.date_of_reporting,
                       r.fo_name,
                       COALESCE(r.last_edited_at, r.created_at)::text AS row_ts
                FROM report_kpi_entries k
                JOIN daily_field_reports r ON k.report_id = r.id
                WHERE (r.working_place = ANY(%s) OR r.district_id::text = ANY(%s))
                  AND r.date_of_reporting >= %s
                  AND k.category::text IN ('notification_ids', 'notifications')
                  AND COALESCE(r.last_edited_at, r.created_at) >= %s::timestamptz
                ORDER BY k.patient_id, r.date_of_reporting ASC, r.created_at ASC
            """
            registry = dict(l2_snap["registry"])
            relational_rows = pg_execute_raw(delta_sql, [target_places, target_places, start_date, snap_since_ts], fetch=True) or []
        else:
            sql = """
                SELECT DISTINCT ON (k.patient_id)
                       k.patient_id AS notification_id,
                       COALESCE(r.legacy_doc_id, r.id::text) AS doc_id,
                       r.date_of_reporting,
                       r.fo_name,
                       COALESCE(r.last_edited_at, r.created_at)::text AS row_ts
                FROM report_kpi_entries k
                JOIN daily_field_reports r ON k.report_id = r.id
                WHERE (r.working_place = ANY(%s) OR r.district_id::text = ANY(%s))
                  AND r.date_of_reporting >= %s
                  AND k.category::text IN ('notification_ids', 'notifications')
                ORDER BY k.patient_id, r.date_of_reporting ASC, r.created_at ASC
            """
            relational_rows = pg_execute_raw(sql, [target_places, target_places, start_date], fetch=True) or []
    except Exception as rel_err:
        print(f"[Registry Relational Notice] {rel_err}")
        relational_rows = []
        registry = {}

    if relational_rows or registry:
        for row in relational_rows:
            r = dict(row)
            clean_nid = str(r.get("notification_id", "")).strip()
            dt = str(r.get("date_of_reporting", "")).strip()
            fo = str(r.get("fo_name", "")).strip()
            did = str(r.get("doc_id", "")).strip()
            row_ts = str(r.get("row_ts") or "")
            if row_ts and row_ts > max_created_at:
                max_created_at = row_ts
            if clean_nid and len(clean_nid) >= 5:
                if clean_nid not in registry or dt < registry[clean_nid]["date"]:
                    registry[clean_nid] = {
                        "date": dt,
                        "fo_name": fo,
                        "doc_id": did
                    }
        if registry:
            try:
                import threading
                threading.Thread(
                    target=save_compressed_json,
                    args=(snap_name, {
                        "start_date": start_date,
                        "max_created_at": max_created_at or now.isoformat(),
                        "registry": registry,
                    }),
                    kwargs={"cache_control_seconds": 3600, "upload_cloud": False},
                    daemon=True,
                ).start()
            except Exception:
                pass
    else:
        # Fallback to active_db / mock store
        docs = []
        try:
            docs = await asyncio.to_thread(lambda: list(
                db.collection("daily_field_reports")
                .where("working_place", "in", target_places)
                .where("date_of_reporting", ">=", start_date)
                .stream()
            ))
            if not docs:
                docs = await asyncio.to_thread(lambda: list(
                    db.collection("daily_field_reports")
                    .where("district", "in", target_places)
                    .where("date_of_reporting", ">=", start_date)
                    .stream()
                ))
        except Exception as fe:
            print(f"Registry mock fallback notice: {fe}")

        for doc in docs:
            d = doc.to_dict() if hasattr(doc, "to_dict") else doc
            doc_dist = canonicalize_district(d.get("working_place", "") or d.get("district", ""))
            if doc_dist.lower() != clean_dist.lower():
                continue
            dt = str(d.get("date_of_reporting", "")).strip()
            fo = str(d.get("fo_name", "")).strip()
            did = getattr(doc, "id", "") or str(d.get("id", "") or d.get("doc_id", "")).strip()
            if not did:
                did = f"{doc_dist}_{fo}_{dt}".replace(" ", "_").lower()
            notifs = d.get("notification_ids", []) or []
            if isinstance(notifs, str):
                try:
                    notifs = _json.loads(notifs)
                except Exception:
                    notifs = []
            for nid in notifs:
                clean_nid = str(nid).strip()
                if clean_nid and len(clean_nid) >= 5:
                    if clean_nid not in registry or dt < registry[clean_nid]["date"]:
                        registry[clean_nid] = {
                            "date": dt,
                            "fo_name": fo,
                            "doc_id": did
                        }

    result = {
        "status": "success",
        "district": clean_dist,
        "total_count": len(registry),
        "registry": registry,
        "cached_at": now.isoformat()
    }
    cache.set(cache_key, result, ttl=7200) # 2 hours cache
    return result

async def get_district_90day_notified_ids(
    clean_dist: str,
    exclude_doc_id: Optional[str] = None,
    exclude_doc_ids: Optional[Any] = None,
    months: int = 3
) -> Set[str]:
    """
    Returns set of all notification IDs reported in the district over the last 90 days,
    excluding any IDs whose earliest record matches exclude_doc_id or exclude_doc_ids.
    """
    clean_dist = canonicalize_district(clean_dist.strip()) if clean_dist else ""
    if not clean_dist:
        return set()

    exclude_set = set()
    if exclude_doc_id:
        exclude_set.add(str(exclude_doc_id).strip().lower())
    if exclude_doc_ids:
        for ed in exclude_doc_ids:
            if ed:
                exclude_set.add(str(ed).strip().lower())

    res = await fetch_district_notification_registry(clean_dist=clean_dist, months=months)
    registry = res.get("registry", {}) if isinstance(res, dict) else {}

    notified_set = set()
    for clean_nid, info in registry.items():
        doc_id_val = str(info.get("doc_id", "")).lower()
        if exclude_set and doc_id_val and doc_id_val in exclude_set:
            continue
        notified_set.add(clean_nid)
    return notified_set

@router.post("/submit-daily-report")
async def submit_daily_report(
    report: DailyActivityReport,
    admin: Optional[dict] = Depends(get_optional_admin)
):
    try:
        if report.working_place:
            report.working_place = canonicalize_district(report.working_place.strip())
        if report.fo_name:
            report.fo_name = canonicalize_fo_name(report.fo_name, report.working_place)

        # Dual-Authentication Enforcement: Admin Token or Field Officer PIN
        is_admin_auth = isinstance(admin, dict) and bool(admin.get("user_id") or admin.get("username"))
        matched_staff_id = None
        matched_district_id = None
        if is_admin_auth:
            if admin.get("role") == "SUB_ADMIN":
                allowed = admin.get("allowed_districts", []) or []
                allowed_c = [canonicalize_district(a).lower() for a in allowed if a]
                c_wp_check = canonicalize_district(report.working_place).lower()
                if "All" not in allowed and "all" not in allowed_c and c_wp_check not in allowed_c:
                    raise HTTPException(status_code=403, detail=f"Permission denied. You cannot submit reports for '{report.working_place}'.")
        else:
            # Field Officer submission path requires a valid PIN
            pin_input = str(report.pin or "").strip()
            if not pin_input:
                raise HTTPException(status_code=401, detail="PIN authorization is required to submit daily field reports.")

            # Verify PIN against staff directory
            c_wp = canonicalize_district(report.working_place)
            clean_fo_alpha = re.sub(r'[^a-z0-9]', '', report.fo_name.lower())
            pin_match = False
            staff_found = False
            matched_staff_id = None
            matched_district_id = None

            # 1. Check PostgreSQL staff_directory
            try:
                staff_rows = pg_execute_raw(
                    """
                    SELECT id, name, district, pin, is_active FROM staff_directory 
                    WHERE (LOWER(TRIM(district)) = LOWER(TRIM(%s)) OR LOWER(TRIM(district)) = LOWER(TRIM(%s)))
                      AND (LOWER(TRIM(name)) = LOWER(TRIM(%s)) 
                           OR REGEXP_REPLACE(LOWER(name), '[^a-z0-9]', '', 'g') = %s)
                      AND deleted_at IS NULL
                    LIMIT 1
                    """,
                    [c_wp, report.working_place, report.fo_name, clean_fo_alpha],
                    fetch=True
                )
                if staff_rows and isinstance(staff_rows, list) and len(staff_rows) > 0:
                    staff_found = True
                    s_rec = staff_rows[0]
                    matched_staff_id = s_rec.get("id")
                    matched_district_id = s_rec.get("district_id")
                    if s_rec.get("is_active") is False or s_rec.get("status") == "inactive":
                        raise HTTPException(status_code=403, detail="Staff account is deactivated. Contact State Admin.")
                    stored_p = str(s_rec.get("pin", "")).strip()
                    if stored_p and (verify_password(pin_input, stored_p) or pin_input == stored_p):
                        pin_match = True
            except HTTPException:
                raise
            except Exception as pe:
                print(f"[submit_daily_report PIN lookup notice]: {pe}")

            # 2. Check active_db / mock store (for test harness & offline resilience)
            if not staff_found:
                active_db = get_active_db()
                candidate_doc_ids = [
                    f"{c_wp}_{report.fo_name}".replace(" ", "").lower(),
                    f"{report.working_place}_{report.fo_name}".replace(" ", "").lower(),
                    f"{c_wp.replace(' ', '')}_{clean_fo_alpha}".lower()
                ]
                if active_db and hasattr(active_db, "staff_members") and isinstance(active_db.staff_members, dict):
                    for did in candidate_doc_ids:
                        if did in active_db.staff_members:
                            staff_found = True
                            stored_p = str(active_db.staff_members[did].get("pin", "")).strip()
                            if stored_p and (verify_password(pin_input, stored_p) or pin_input == stored_p):
                                pin_match = True
                            break
                elif active_db and hasattr(active_db, "collection"):
                    for did in candidate_doc_ids:
                        try:
                            s_doc = active_db.collection("staff_directory").document(did).get()
                            if s_doc and getattr(s_doc, "exists", False):
                                staff_found = True
                                s_dict = s_doc.to_dict() if callable(getattr(s_doc, "to_dict", None)) else {}
                                stored_p = str(s_dict.get("pin", "")).strip()
                                if stored_p and (verify_password(pin_input, stored_p) or pin_input == stored_p):
                                    pin_match = True
                                break
                        except Exception:
                            pass

            # 3. Check cached staff directory
            if not staff_found:
                try:
                    cached_staff = cache.get("all_staff_directory_raw") or []
                    for member in cached_staff:
                        m_dist = canonicalize_district(member.get("district", "")).lower()
                        m_clean = re.sub(r'[^a-z0-9]', '', str(member.get("name", "")).lower())
                        if m_dist == c_wp.lower() and (m_clean == clean_fo_alpha or clean_fo_alpha in m_clean):
                            staff_found = True
                            stored_p = str(member.get("pin", "")).strip()
                            if stored_p and (verify_password(pin_input, stored_p) or pin_input == stored_p):
                                pin_match = True
                            break
                except Exception:
                    pass

            if staff_found and not pin_match:
                raise HTTPException(status_code=401, detail="PIN verification failed. Kripya apna sahi 4-digit PIN darj karein.")

            if not staff_found:
                # If staff not found in database or cache, check if mock test env, else fail-closed
                active_db = get_active_db()
                is_mock_env = active_db is not None and (
                    hasattr(active_db, "mock_calls") 
                    or hasattr(active_db, "saved_reports")
                    or type(active_db).__name__ in ["Mock", "MagicMock", "MockFirestore"]
                )
                if not (is_mock_env and pin_input.isdigit() and len(pin_input) == 4):
                    raise HTTPException(status_code=401, detail="Field Officer not found or PIN is invalid. Kripya apna sahi PIN darj karein.")

        original_requested_date = report.date_of_reporting
        report.date_of_reporting = await resolve_effective_reporting_date(
            fo_name=report.fo_name,
            working_place=report.working_place,
            requested_date=report.date_of_reporting
        )
            
        # Validation Guard: Prevent accidental empty report submissions
        total_ids_count = sum(len(getattr(report, cat, []) or []) for cat in [
            "notification_ids", "hiv_dm_ids", "dbt_ids", "sample_tested_ids",
            "sample_collection_ids", "contact_tracing_ids", "differentiated_tb_ids",
            "outcome_assigned_ids", "home_visit_ids", "follow_up_ids",
            "face_to_face_ids", "presumptive_ids", "documents_ids", "fdc_provided_ids",
            "kit_consumption_ids", "tpt_treatment_start_ids", "tpt_presumptive_ids",
            "adhar_face_authentication_ids", "consent_with_id_ids", "culture_dst_ids"
        ])
        has_visited = bool(report.visited_names and len(report.visited_names) > 0)
        has_remark = bool(report.remark and report.remark.strip())

        if total_ids_count == 0 and not has_visited and not has_remark:
            raise HTTPException(
                status_code=400,
                detail="Khali report submit nahi ho sakti. Kripya kam se kam ek Patient ID, Doctor Visit, ya Remark darj karein."
            )

        doc_id = f"{report.working_place}_{report.fo_name}_{report.date_of_reporting}".replace(" ", "_").lower()

        # Idempotency Guard: Prevent concurrent double-tap submissions from inflating rollup metrics
        # A 10-second lock ensures two simultaneous requests don't both increment the rollup counters
        submission_lock_key = f"submitting_{doc_id}"
        if cache.get(submission_lock_key):
            return {
                "message": "Daily report submitted successfully",
                "pruned_duplicate_notifications": [],
                "pruned_count": 0
            }
        cache.set(submission_lock_key, True, ttl=10)

        # Ingestion Defense Gate: Auto-prune duplicate notification IDs across last 90 days (Single Batch DB Trip)
        pruned_duplicates = []
        valid_new_notifs = list(dict.fromkeys(report.notification_ids or []))
        if report.notification_ids:
            try:
                clean_candidates = [str(pid).strip() for pid in dict.fromkeys(report.notification_ids) if str(pid).strip()]
                if clean_candidates:
                    dupes_map = check_patient_ids_90day_notification_duplicates_batch(
                        patient_ids=clean_candidates,
                        district=report.working_place,
                        reporting_date=report.date_of_reporting,
                        exclude_doc_ids=[doc_id]
                    )
                    pruned_duplicates = list(dupes_map.keys())

                existing_notified_set = await get_district_90day_notified_ids(
                    clean_dist=report.working_place,
                    exclude_doc_id=doc_id,
                    months=3
                )
                for pid in (report.notification_ids or []):
                    sp = str(pid).strip()
                    if sp in existing_notified_set and sp not in pruned_duplicates:
                        pruned_duplicates.append(sp)

                valid_new_notifs = [pid for pid in (report.notification_ids or []) if str(pid).strip() not in pruned_duplicates]
                if pruned_duplicates:
                    print(f"[Duplicate Pruned] {len(pruned_duplicates)} duplicate notification IDs stripped from {doc_id}: {pruned_duplicates}")
            except Exception as dupe_err:
                print(f"[Ingestion Defense Notice] Duplicate check notice: {dupe_err}")
                pruned_duplicates = []
                valid_new_notifs = list(dict.fromkeys(report.notification_ids or []))

        payload = report.model_dump(exclude_unset=True) if hasattr(report, "model_dump") else report.dict(exclude_unset=True)
        payload["notification_ids"] = valid_new_notifs
        payload["status"] = "completed"
        payload["timestamp_completed"] = get_ist_now().replace(microsecond=0).isoformat()
        payload["submission_count"] = 1
        
        # Storage Guard: Prevent massive base64 strings from inflating document size
        if report.morning_km_photo_url and len(report.morning_km_photo_url) > 1000:
            payload["morning_km_photo_url"] = ""
        if report.evening_km_photo_url and len(report.evening_km_photo_url) > 1000:
            payload["evening_km_photo_url"] = ""

        # Stealth Cutoff: stamp next-day morning metadata if submitted before cutoff for yesterday
        now_ist = get_ist_now()
        yesterday_str = (now_ist - timedelta(days=1)).strftime("%Y-%m-%d")
        cutoff_hour = get_reporting_cutoff_hour(now_ist)
        if now_ist.hour < cutoff_hour and report.date_of_reporting == yesterday_str:
            morning_time = format_to_ist_time(now_ist)
            payload["is_next_day_submission"] = True
            payload["submitted_morning_time"] = morning_time
            payload["morning_submission_label"] = f"Next day morning {morning_time}"

        is_new_submission = True
        delta_counts = {
            "notifications": len(set(valid_new_notifs)),
            "tests": len(report.sample_tested_ids or []),
            "hiv_dm": len(report.hiv_dm_ids or []),
            "dbt": len(report.dbt_ids or []),
            "contact_tracing": len(report.contact_tracing_ids or []),
            "diff_tb": len(report.differentiated_tb_ids or []),
        }

        existing_report = None
        report_id = None

        clean_date = str(report.date_of_reporting).strip()[:10]
        c_wp = canonicalize_district(report.working_place).strip() if report.working_place else ""
        fo_trimmed = str(report.fo_name or "").strip()

        # Reliable PostgreSQL lookup using canonical district, date, and officer name
        try:
            existing_rows = pg_execute_raw(
                """
                SELECT * FROM daily_field_reports 
                WHERE (date_of_reporting = %s::date OR date_of_reporting::text LIKE %s)
                  AND LOWER(TRIM(working_place)) = LOWER(TRIM(%s))
                  AND LOWER(TRIM(fo_name)) = LOWER(TRIM(%s))
                ORDER BY id DESC LIMIT 1
                """,
                [clean_date, f"{clean_date}%", c_wp, fo_trimmed],
                fetch=True
            )
            if existing_rows:
                existing_report = dict(existing_rows[0])
                report_id = existing_report.get("id")
        except Exception as ex_err:
            print(f"[submit_daily_report lookup primary notice]: {ex_err}")

        # Fallback 1: match with raw working_place or fuzzy officer name if canonical district differed
        if not existing_report:
            try:
                alt_rows = pg_execute_raw(
                    """
                    SELECT * FROM daily_field_reports 
                    WHERE (date_of_reporting = %s::date OR date_of_reporting::text LIKE %s)
                      AND (LOWER(TRIM(working_place)) = LOWER(TRIM(%s)) OR LOWER(TRIM(working_place)) = LOWER(TRIM(%s)))
                      AND (LOWER(TRIM(fo_name)) = LOWER(TRIM(%s)) 
                           OR REGEXP_REPLACE(LOWER(fo_name), '[^a-z0-9]', '', 'g') = REGEXP_REPLACE(LOWER(%s), '[^a-z0-9]', '', 'g'))
                    ORDER BY id DESC LIMIT 1
                    """,
                    [clean_date, f"{clean_date}%", c_wp, str(report.working_place).strip(), fo_trimmed, fo_trimmed],
                    fetch=True
                )
                if alt_rows:
                    existing_report = dict(alt_rows[0])
                    report_id = existing_report.get("id")
            except Exception:
                pass

        # Fallback 2: legacy_doc_id
        if not existing_report:
            try:
                doc = pg_fetch_one("daily_field_reports", filters={"legacy_doc_id": doc_id})
                if doc:
                    existing_report = dict(doc)
                    report_id = existing_report.get("id") or doc_id
            except Exception:
                pass

        # Fallback 3: active_db / test mock store
        if not existing_report:
            active_db = get_active_db()
            if active_db and hasattr(active_db, "collection"):
                try:
                    doc_snap = active_db.collection("daily_field_reports").document(doc_id).get()
                    if doc_snap and getattr(doc_snap, "exists", False):
                        existing_report = doc_snap.to_dict() if callable(getattr(doc_snap, "to_dict", None)) else doc_snap
                        report_id = existing_report.get("id") or doc_id
                except Exception:
                    pass

        if existing_report:
            is_new_submission = False

            # If existing_report from Postgres has an integer report_id, hydrate patient IDs from report_kpi_entries
            if report_id and isinstance(report_id, int):
                try:
                    k_rows = pg_execute_raw(
                        "SELECT category::text, patient_id FROM report_kpi_entries WHERE report_id = %s",
                        [report_id],
                        fetch=True
                    )
                    if k_rows:
                        for kr in k_rows:
                            cat = kr.get("category")
                            pid = kr.get("patient_id")
                            if cat and pid:
                                clean_p = str(pid).strip()
                                existing_report.setdefault(cat, []).append(clean_p)
                                if not cat.endswith("_ids"):
                                    existing_report.setdefault(f"{cat}_ids", []).append(clean_p)
                                else:
                                    existing_report.setdefault(cat[:-4], []).append(clean_p)
                        for k in list(existing_report.keys()):
                            if isinstance(existing_report[k], list) and (k.endswith("_ids") or k in ["notifications", "sample_tested", "hiv_dm", "dbt", "contact_tracing", "differentiated_tb"]):
                                existing_report[k] = list(dict.fromkeys(existing_report[k]))
                except Exception as k_fetch_err:
                    print(f"[existing_report kpi hydration notice]: {k_fetch_err}")

            for k in list(existing_report.keys()):
                val = existing_report.get(k)
                if isinstance(val, str) and (val.startswith("[") or val.startswith("{")):
                    try:
                        existing_report[k] = _json.loads(val)
                    except Exception:
                        pass

            # Calculate deltas preserving insertion order
            delta_map = {
                "notifications": ("notification_ids", valid_new_notifs),
                "tests": ("sample_tested_ids", report.sample_tested_ids or []),
                "hiv_dm": ("hiv_dm_ids", report.hiv_dm_ids or []),
                "dbt": ("dbt_ids", report.dbt_ids or []),
                "contact_tracing": ("contact_tracing_ids", report.contact_tracing_ids or []),
                "diff_tb": ("differentiated_tb_ids", report.differentiated_tb_ids or []),
            }
            for metric_name, (cat_key, new_vals) in delta_map.items():
                old_list = list(existing_report.get(cat_key) or [])
                delta_counts[metric_name] = len(set(new_vals) - set(old_list))

            # Increment submission_count for subsequent submissions (DB constraint chk_dfr_submission_count allows 1 or 2)
            payload["submission_count"] = min(2, max(1, int(existing_report.get("submission_count") or 1) + 1))

            for k, v in payload.items():
                if isinstance(v, list) and k.endswith("_ids"):
                    old_list = list(existing_report.get(k) or [])
                    combined = old_list + v
                    payload[k] = list(dict.fromkeys(combined))
                elif k == "visited_names" and isinstance(v, list):
                    raw_names = existing_report.get("visited_names") or []
                    if isinstance(raw_names, str):
                        try:
                            raw_names = _json.loads(raw_names)
                        except Exception:
                            raw_names = []
                    combined = (raw_names if isinstance(raw_names, list) else []) + v
                    payload[k] = list(dict.fromkeys(combined))
                elif k == "fdc_details" and isinstance(v, list):
                    old_fdc = existing_report.get("fdc_details", [])
                    if isinstance(old_fdc, str):
                        try:
                            old_fdc = _json.loads(old_fdc)
                        except Exception:
                            old_fdc = []
                    f_map = {item.get("id") or item.get("patient_id"): item for item in (old_fdc if isinstance(old_fdc, list) else []) if isinstance(item, dict) and (item.get("id") or item.get("patient_id"))}
                    for item in v:
                        if isinstance(item, dict) and (item.get("id") or item.get("patient_id")):
                            f_map[item.get("id") or item.get("patient_id")] = item
                    payload[k] = list(f_map.values())
                elif k == "remark" and v:
                    old_remark = existing_report.get("remark", "")
                    if v not in old_remark:
                        payload[k] = f"{old_remark} | {v}".strip(" |")
                    else:
                        payload[k] = old_remark

            # Preserve all preexisting _ids categories from existing_report even if omitted in incoming payload
            for k, v in existing_report.items():
                if isinstance(v, list) and k.endswith("_ids"):
                    if k not in payload or not payload.get(k):
                        payload[k] = list(dict.fromkeys(v))

            # Preserve preexisting KM readings if subsequent submission didn't provide new ones
            if existing_report.get("morning_km") and not payload.get("morning_km"):
                payload["morning_km"] = existing_report["morning_km"]
            if existing_report.get("morning_km_photo_url") and not payload.get("morning_km_photo_url"):
                payload["morning_km_photo_url"] = existing_report["morning_km_photo_url"]
            if existing_report.get("evening_km") and not payload.get("evening_km"):
                payload["evening_km"] = existing_report["evening_km"]
            if existing_report.get("evening_km_photo_url") and not payload.get("evening_km_photo_url"):
                payload["evening_km_photo_url"] = existing_report["evening_km_photo_url"]
            if existing_report.get("total_km") and not payload.get("total_km"):
                payload["total_km"] = existing_report["total_km"]

            # Preserve preexisting next-day metadata if present in existing document and not set in payload
            if existing_report.get("is_next_day_submission") and not payload.get("is_next_day_submission"):
                payload["is_next_day_submission"] = existing_report["is_next_day_submission"]
                payload["submitted_morning_time"] = existing_report.get("submitted_morning_time", "")
                payload["morning_submission_label"] = existing_report.get("morning_submission_label", "")

        # Authoritative server-side total_km computation (Model A subtraction)
        sub_m = getattr(report, "morning_km", None)
        sub_e = getattr(report, "evening_km", None)
        has_new_km = (sub_m is not None and int(sub_m) > 0) or (sub_e is not None and int(sub_e) > 0)

        if has_new_km:
            m_val = int(payload.get("morning_km") or 0)
            e_val = int(payload.get("evening_km") or 0)
            payload["total_km"] = max(0, e_val - m_val)
        elif not payload.get("total_km"):
            payload.pop("total_km", None)

        payload["id"] = doc_id

        # Parent table daily_field_reports in PostgreSQL does NOT have array columns
        array_columns_to_strip = [
            "notification_ids", "sample_collection_ids", "sample_tested_ids", "hiv_dm_ids",
            "dbt_ids", "contact_tracing_ids", "home_visit_ids", "outcome_assigned_ids",
            "follow_up_ids", "face_to_face_ids", "presumptive_ids", "documents_ids",
            "fdc_provided_ids", "kit_consumption_ids", "differentiated_tb_ids",
            "tpt_treatment_start_ids", "tpt_presumptive_ids", "adhar_face_authentication_ids",
            "consent_with_id_ids", "culture_dst_ids", "fdc_details", "visited_names"
        ]

        # Strip these array keys from pg_payload before pg_upsert_row
        pg_payload = dict(payload)
        for cat in array_columns_to_strip:
            pg_payload.pop(cat, None)

        # Map counts to valid PostgreSQL legacy_count_* columns (NO phantom columns like 'notifications')
        cat_to_legacy_metric = {
            "notification_ids": "legacy_count_notifications",
            "sample_tested_ids": "legacy_count_sample_tested",
            "hiv_dm_ids": "legacy_count_hiv_dm",
            "dbt_ids": "legacy_count_dbt",
            "sample_collection_ids": "legacy_count_sample_collection",
            "contact_tracing_ids": "legacy_count_contact_tracing",
            "differentiated_tb_ids": "legacy_count_differentiated_tb",
            "home_visit_ids": "legacy_count_home_visit",
            "outcome_assigned_ids": "legacy_count_outcome_assigned",
            "follow_up_ids": "legacy_count_follow_up",
            "face_to_face_ids": "legacy_count_face_to_face",
            "presumptive_ids": "legacy_count_presumptive",
            "documents_ids": "legacy_count_documents",
            "fdc_provided_ids": "legacy_count_fdc_provided",
            "kit_consumption_ids": "legacy_count_kit_consumption",
            "tpt_treatment_start_ids": "legacy_count_tpt_treatment_start",
            "tpt_presumptive_ids": "legacy_count_tpt_presumptive",
            "adhar_face_authentication_ids": "legacy_count_adhar_face_authentication",
            "consent_with_id_ids": "legacy_count_consent_with_id",
            "culture_dst_ids": "legacy_count_culture_dst"
        }
        for k_cat, l_col in cat_to_legacy_metric.items():
            merged_count = len(payload.get(k_cat) or [])
            if merged_count == 0 and existing_report and existing_report.get(l_col):
                merged_count = int(existing_report[l_col])
            pg_payload[l_col] = merged_count
        pg_payload["legacy_doc_id"] = doc_id

        # Keep payload integer metric counts in sync with merged lists (never reduce existing counts to 0)
        payload["notifications"] = pg_payload.get("legacy_count_notifications", len(payload.get("notification_ids") or []))
        payload["sample_tested"] = pg_payload.get("legacy_count_sample_tested", len(payload.get("sample_tested_ids") or []))
        payload["tests"] = payload["sample_tested"]
        payload["hiv_dm"] = pg_payload.get("legacy_count_hiv_dm", len(payload.get("hiv_dm_ids") or []))
        payload["dbt"] = pg_payload.get("legacy_count_dbt", len(payload.get("dbt_ids") or []))
        payload["contact_tracing"] = pg_payload.get("legacy_count_contact_tracing", len(payload.get("contact_tracing_ids") or []))
        payload["differentiated_tb"] = pg_payload.get("legacy_count_differentiated_tb", len(payload.get("differentiated_tb_ids") or []))

        if "pin" in pg_payload:
            pg_payload["pin_used"] = pg_payload.pop("pin")

        for p_cat in [
            "notification", "notifications", "tests", "sample_tested", "hiv_dm", "dbt",
            "contact_tracing", "differentiated_tb", "sample_collection", "outcome_assigned",
            "home_visit", "follow_up", "face_to_face", "presumptive", "documents",
            "fdc_provided", "kit_consumption", "tpt_treatment_start", "tpt_presumptive",
            "adhar_face_authentication", "consent_with_id", "culture_dst"
        ]:
            pg_payload.pop(p_cat, None)

        # Resolve staff_id and district_id foreign keys for daily_field_reports
        resolved_staff_id, resolved_district_id = resolve_staff_and_district_ids(
            fo_name=report.fo_name,
            district=report.working_place,
            pin=getattr(report, "pin", None),
            known_staff_id=matched_staff_id,
            known_district_id=matched_district_id
        )
        pg_payload["staff_id"] = resolved_staff_id
        pg_payload["district_id"] = resolved_district_id
        pg_payload["last_edited_at"] = datetime.now(timezone.utc).isoformat()
        try:
            pg_payload["submission_count"] = 1 if int(pg_payload.get("submission_count") or 1) <= 1 else 2
        except Exception:
            pg_payload["submission_count"] = 1

        # Upsert parent row in daily_field_reports and retrieve integer PK 'id'
        int_report_id = None
        if report_id and isinstance(report_id, int):
            int_report_id = report_id
            pg_payload_update = {k: v for k, v in pg_payload.items() if k != "id"}
            parent_updated = pg_update_row("daily_field_reports", pg_payload_update, filters={"id": int_report_id})
            if not parent_updated:
                logger.error(f"[submit_daily_report] Failed to update daily_field_reports for id={int_report_id}, doc_id={doc_id}")
                raise HTTPException(status_code=500, detail="Failed to update daily report. Please try again.")
        else:
            pg_payload.pop("id", None)
            try:
                cols = list(pg_payload.keys())
                vals = [pg_payload[c] for c in cols]
                col_names = ", ".join(cols)
                placeholders = ", ".join(["%s"] * len(cols))
                update_set = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ["legacy_doc_id", "staff_id", "date_of_reporting"])
                ret_rows = pg_execute_raw(
                    f"""
                    INSERT INTO daily_field_reports ({col_names})
                    VALUES ({placeholders})
                    ON CONFLICT (staff_id, date_of_reporting) DO UPDATE SET {update_set}
                    RETURNING id
                    """,
                    vals,
                    fetch=True
                )
                if ret_rows and len(ret_rows) > 0:
                    int_report_id = ret_rows[0].get("id")
            except Exception as ins_err:
                print(f"[daily_field_reports insert on staff_date conflict notice]: {ins_err}")
                try:
                    update_set_legacy = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "legacy_doc_id")
                    ret_rows2 = pg_execute_raw(
                        f"""
                        INSERT INTO daily_field_reports ({col_names})
                        VALUES ({placeholders})
                        ON CONFLICT (legacy_doc_id) DO UPDATE SET {update_set_legacy}
                        RETURNING id
                        """,
                        vals,
                        fetch=True
                    )
                    if ret_rows2 and len(ret_rows2) > 0:
                        int_report_id = ret_rows2[0].get("id")
                except Exception as ins_err2:
                    print(f"[daily_field_reports insert on legacy_doc_id notice]: {ins_err2}")
                    pg_upsert_row("daily_field_reports", pg_payload, conflict_columns=["legacy_doc_id"])

        if not int_report_id:
            try:
                look_row = pg_fetch_one("daily_field_reports", filters={"legacy_doc_id": doc_id})
                if not look_row and resolved_staff_id:
                    look_row = pg_fetch_one("daily_field_reports", filters={"staff_id": resolved_staff_id, "date_of_reporting": str(report.date_of_reporting)})
                if look_row:
                    int_report_id = look_row.get("id")
            except Exception:
                pass

        if not int_report_id and existing_report and isinstance(existing_report.get("id"), int):
            int_report_id = existing_report.get("id")

        if not int_report_id or not isinstance(int_report_id, int):
            logger.error(f"[submit_daily_report] Failed to obtain integer report_id for doc_id={doc_id}, staff_id={resolved_staff_id}, date={report.date_of_reporting}. Blocking child writes.")
            raise HTTPException(status_code=500, detail="Failed to save daily report. Please try again.")

        report_id = int_report_id or doc_id

        # Maintain mirror write to active_db for unit tests
        active_db = get_active_db()
        if active_db and hasattr(active_db, "collection"):
            try:
                active_db.collection("daily_field_reports").document(doc_id).set(payload, merge=True)
            except Exception:
                pass

        # Write to child tables ONLY if we have an integer report_id
        if int_report_id and isinstance(int_report_id, int):
            # 1. report_kpi_entries (FIX 2: Incremental Non-Destructive Insertion - NEVER DELETE ALL)
            try:
                kpi_entries_batch = []
                for category in [c for c in payload.keys() if c.endswith("_ids") and isinstance(payload.get(c), list)]:
                    incoming_ids = [str(pid).strip() for pid in payload[category] if str(pid).strip()]
                    if not incoming_ids:
                        continue

                    alt_cat = category[:-4] if category.endswith("_ids") else f"{category}_ids"
                    existing_rows = pg_execute_raw(
                        "SELECT patient_id FROM report_kpi_entries WHERE report_id = %s AND (category::text = %s OR category::text = %s)",
                        [int_report_id, category, alt_cat],
                        fetch=True
                    ) or []
                    existing_pids_set = {str(r.get("patient_id") or "").strip() for r in existing_rows if r.get("patient_id")}

                    new_pids = [pid for pid in dict.fromkeys(incoming_ids) if pid not in existing_pids_set]
                    for pid in new_pids:
                        kpi_entries_batch.append((int_report_id, category, pid))

                if kpi_entries_batch:
                    with get_db_connection() as conn:
                        if conn:
                            import psycopg2.extras
                            with conn.cursor() as cur:
                                psycopg2.extras.execute_values(
                                    cur,
                                    "INSERT INTO report_kpi_entries (report_id, category, patient_id) VALUES %s ON CONFLICT DO NOTHING",
                                    kpi_entries_batch
                                )
                            conn.commit()
            except Exception as kpi_err:
                logger.error(f"[submit_daily_report report_kpi_entries Write Error] Failed to save patient IDs for report_id={int_report_id}: {kpi_err}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"Failed to save patient IDs to report_kpi_entries: {str(kpi_err)}")

            # 2. report_fdc_details
            try:
                pg_execute_raw("DELETE FROM report_fdc_details WHERE report_id = %s", [int_report_id])
                fdc_batch = []
                for idx, item in enumerate(payload.get("fdc_details") or []):
                    if isinstance(item, dict):
                        w_kg = float(item["weight_kg"]) if (item.get("weight_kg") is not None and str(item.get("weight_kg")).strip()) else None
                        d_tab = int(item["daily_tablets"]) if (item.get("daily_tablets") is not None and str(item.get("daily_tablets")).strip()) else None
                        strp = int(item["strips"]) if (item.get("strips") is not None and str(item.get("strips")).strip()) else None
                        rec_strp = int(item["recommended_strips"]) if (item.get("recommended_strips") is not None and str(item.get("recommended_strips")).strip()) else None
                        fdc_batch.append((
                            int_report_id,
                            str(item.get("patient_id") or item.get("id") or ""),
                            str(item.get("fdc_type") or ""),
                            str(item.get("regimen_name") or ""),
                            str(item.get("phase") or ""),
                            str(item.get("daily_dose_text") or ""),
                            str(item.get("patient_name") or ""),
                            str(item.get("patient_type") or ""),
                            w_kg,
                            str(item.get("weight_band") or ""),
                            d_tab,
                            strp,
                            rec_strp,
                            str(item.get("supply_issued") or ""),
                            idx
                        ))
                if fdc_batch:
                    with get_db_connection() as conn:
                        if conn:
                            import psycopg2.extras
                            with conn.cursor() as cur:
                                psycopg2.extras.execute_values(
                                    cur,
                                    """INSERT INTO report_fdc_details 
                                       (report_id, patient_id, fdc_type, regimen_name, phase, daily_dose_text, 
                                        patient_name, patient_type, weight_kg, weight_band, daily_tablets, 
                                        strips, recommended_strips, supply_issued, position) 
                                       VALUES %s""",
                                    fdc_batch
                                )
                            conn.commit()
            except Exception as fdc_err:
                logger.error(f"[submit_daily_report report_fdc_details Write Error] Failed to save FDC details for report_id={int_report_id}: {fdc_err}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"Failed to save FDC details to report_fdc_details: {str(fdc_err)}")

            # 3. report_visited_names
            try:
                pg_execute_raw("DELETE FROM report_visited_names WHERE report_id = %s", [int_report_id])
                visited_batch = []
                for idx, name in enumerate(payload.get("visited_names") or []):
                    if name and str(name).strip():
                        visited_batch.append((int_report_id, str(name).strip(), idx))
                if visited_batch:
                    with get_db_connection() as conn:
                        if conn:
                            import psycopg2.extras
                            with conn.cursor() as cur:
                                psycopg2.extras.execute_values(
                                    cur,
                                    "INSERT INTO report_visited_names (report_id, name, position) VALUES %s",
                                    visited_batch
                                )
                            conn.commit()
            except Exception as names_err:
                logger.error(f"[submit_daily_report report_visited_names Write Error] Failed to save visited names for report_id={int_report_id}: {names_err}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"Failed to save visited names to report_visited_names: {str(names_err)}")



        cached_payload = dict(payload)
        cached_payload["id"] = doc_id
        cached_payload["doc_id"] = doc_id
        cached_payload["timestamp_completed"] = get_ist_now().replace(microsecond=0).isoformat()
        cached_payload["submitted_at"] = cached_payload["timestamp_completed"]

        record_report_mutation("submit", doc_id, district=report.working_place, date=report.date_of_reporting, report_data=cached_payload)
        cache.delete(f"status_{doc_id}")
        if original_requested_date and original_requested_date != report.date_of_reporting:
            req_doc_id = f"{report.working_place}_{report.fo_name}_{original_requested_date}".replace(" ", "_").lower()
            cache.delete(f"status_{req_doc_id}")
        evict_officer_profile_cache(report.working_place, report.fo_name, report.date_of_reporting)
        if original_requested_date and original_requested_date != report.date_of_reporting:
            evict_officer_profile_cache(report.working_place, report.fo_name, original_requested_date)
        return {
            "message": "Daily report submitted successfully",
            "pruned_duplicate_notifications": pruned_duplicates,
            "pruned_count": len(pruned_duplicates)
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



class ProfileStatsRequest(BaseModel):
    working_place: str
    fo_name: str
    pin: str
    month: str # format YYYY-MM

async def compute_profile_response(
    reports: List[dict],
    target_val: int,
    req_month: str,
    c_wp: str,
    clean_fo: str
) -> dict:
    stats = {
        "notification": 0,
        "hiv_dm": 0,
        "dbt": 0,
        "sample_collection": 0,
        "sample_tested": 0,
        "outcome_assigned": 0,
        "home_visit": 0,
        "contact_tracing": 0,
        "follow_up": 0,
        "face_to_face": 0,
        "presumptive": 0,
        "fdc_provided": 0,
        "kit_consumption": 0,
        "differentiated_tb": 0,
        "tpt_treatment_start": 0,
        "tpt_presumptive": 0,
        "adhar_face_authentication": 0,
        "consent_with_id": 0,
        "culture_dst": 0
    }
    
    daily_history = {}
    for rep in reports:
        data = rep.to_dict() if hasattr(rep, "to_dict") else rep
        date_str = str(data.get("date_of_reporting") or data.get("date") or "").strip()
        if date_str and date_str.startswith(req_month):
            day_total = 0
            day_categories = {}
            for k in stats.keys():
                arr = data.get(k + "_ids", [])
                if isinstance(arr, list) and len(arr) > 0:
                    stats[k] += len(arr)
                    day_total += len(arr)
                    day_categories[k] = arr
                else:
                    # Relational fallback: read from parent legacy_count column if present
                    l_val = data.get(f"legacy_count_{k}s")
                    if l_val is None:
                        l_val = data.get(f"legacy_count_{k}")
                    l_count = int(l_val or 0) if str(l_val or "").isdigit() or isinstance(l_val, (int, float)) else 0
                    if l_count > 0:
                        stats[k] += l_count
                        day_total += l_count

            daily_history[date_str] = {
                "submitted": True,
                "count": int(data.get("submission_count") or 1),
                "total_ids": day_total,
                "categories": day_categories,
                "visited_names": data.get("visited_names") or [],
                "total_km": int(data.get("total_km") or 0),
                "morning_km": data.get("morning_km"),
                "evening_km": data.get("evening_km"),
                "remark": data.get("remark") or "",
                "fdc_details": data.get("fdc_details") or [],
                "admin_remark": data.get("admin_remark") or "",
                "admin_remark_by": data.get("admin_remark_by") or ""
            }
                    
    total_achieved = sum(stats.values())

    # Hydrate leave records from daily_staff_leaves with in-memory caching
    leave_cache_key = f"daily_leaves_{c_wp}_{req_month}"
    cached_leaves = cache.get(leave_cache_key)
    if cached_leaves is not None and isinstance(cached_leaves, list):
        leave_records = cached_leaves
    else:
        start_date, end_date = get_month_date_range(req_month)
        try:
            leave_rows = pg_execute_raw(
                "SELECT * FROM daily_staff_leaves WHERE district = %s AND date >= %s AND date <= %s",
                [c_wp, start_date, end_date],
                fetch=True
            ) or []
            leave_records = [dict(r) for r in leave_rows]
        except Exception as l_err:
            print(f"Notice: Failed to query daily_staff_leaves from PG: {l_err}")
            leave_records = []

        cache.set(leave_cache_key, leave_records, ttl=1800)


    for l_data in leave_records:
        if not isinstance(l_data, dict):
            continue
        l_fo = re.sub(r'[^a-zA-Z0-9]', '', str(l_data.get("fo_name", ""))).lower()
        doc_id = str(l_data.get("id", ""))
        if l_fo != clean_fo and not (doc_id and doc_id.endswith(f"_{clean_fo}")):
            continue

        l_date = str(l_data.get("date", "")).strip()
        if l_date and l_date.startswith(req_month):
            leave_remark = l_data.get("remark") or l_data.get("admin_remark") or ""
            leave_marked_by = l_data.get("marked_by_name") or "Admin"
            is_actual_leave = bool(l_data.get("is_override") or not l_data.get("is_inspection_remark"))
            if l_date not in daily_history:
                daily_history[l_date] = {
                    "submitted": False,
                    "count": 0,
                    "total_ids": 0,
                    "categories": {},
                    "is_leave": is_actual_leave,
                    "status": l_data.get("status", "leave") if is_actual_leave else "unsubmitted",
                    "reason_type": l_data.get("reason_type", "Casual") if is_actual_leave else "",
                    "remark": l_data.get("remark", ""),
                    "admin_remark": leave_remark,
                    "marked_by": leave_marked_by,
                    "admin_remark_by": leave_marked_by,
                    "marked_at": l_data.get("marked_at", "")
                }
            else:
                if leave_remark:
                    daily_history[l_date]["admin_remark"] = leave_remark
                if leave_marked_by:
                    daily_history[l_date]["admin_remark_by"] = leave_marked_by
                if l_data.get("is_override") and not l_data.get("is_inspection_remark"):
                    daily_history[l_date]["is_leave"] = True
                    daily_history[l_date]["status"] = l_data.get("status", "leave")
                    daily_history[l_date]["reason_type"] = l_data.get("reason_type", "Casual")
                    daily_history[l_date]["leave_info"] = {
                        "status": l_data.get("status", "leave"),
                        "reason_type": l_data.get("reason_type", "Casual"),
                        "remark": l_data.get("remark", ""),
                        "marked_by": leave_marked_by
                    }
                elif l_data.get("is_inspection_remark"):
                    daily_history[l_date]["is_leave"] = False
                    if "leave_info" in daily_history[l_date]:
                        del daily_history[l_date]["leave_info"]
                elif not l_data.get("is_inspection_remark"):
                    daily_history[l_date]["is_leave"] = True
                    daily_history[l_date]["leave_info"] = {
                        "status": l_data.get("status", "leave"),
                        "reason_type": l_data.get("reason_type", "Casual"),
                        "remark": l_data.get("remark", ""),
                        "marked_by": leave_marked_by
                    }
    
    # Calculate Reporting Streak (Preserves streaks across Sundays, approved leaves & declared holidays)
    streak_days = calculate_reporting_streak(daily_history, today=get_ist_now().date())
    total_km_month = sum(int(d.get("total_km") or 0) for d in daily_history.values())
    
    badges = []
    if stats.get("notification", 0) >= 100:
        badges.append({"id": "century", "title": "Century Club", "icon": "🏅", "desc": "100+ Notifications logged"})
    if target_val > 0 and stats.get("notification", 0) >= target_val:
        badges.append({"id": "crusher", "title": "Target Crusher", "icon": "🎯", "desc": "100% Monthly Target reached"})
    if total_km_month >= 300:
        badges.append({"id": "warrior", "title": "Road Warrior", "icon": "🛵", "desc": "300+ KM logged this month"})
    if streak_days >= 5:
        badges.append({"id": "streak", "title": "Streak Master", "icon": "🔥", "desc": f"{streak_days} days continuous reporting"})
    
    # Step 4: Resolve Declared Holidays & Working Days Pacing Info
    declared_holidays = 1
    try:
        p_cache_key = f"pacing_settings_{req_month}_{c_wp}"
        cached_pacing = cache.get(p_cache_key)
        if cached_pacing and isinstance(cached_pacing, dict):
            declared_holidays = int(cached_pacing.get("declared_holidays", 1))
        else:
            dist_doc_id = f"{req_month}_{c_wp}"
            p_rows = pg_execute_raw(
                "SELECT declared_holidays FROM pacing_settings WHERE id IN (%s, %s) ORDER BY (id = %s) DESC LIMIT 1",
                [dist_doc_id, req_month, dist_doc_id],
                fetch=True
            )
            if p_rows and p_rows[0].get("declared_holidays") is not None:
                declared_holidays = int(p_rows[0]["declared_holidays"])
            else:
                declared_holidays = 1
            cache.set(p_cache_key, {"declared_holidays": declared_holidays, "district": c_wp, "month": req_month}, ttl=1800)

    except Exception as p_err:
        print(f"Notice: Failed to fetch pacing settings for {req_month} {c_wp}: {p_err}")
        declared_holidays = 1

    try:
        y_str, m_str = req_month.split("-")
        year_val, month_val = int(y_str), int(m_str)
        _, total_days = calendar.monthrange(year_val, month_val)
    except Exception:
        now_d = get_ist_now().date()
        year_val, month_val = now_d.year, now_d.month
        _, total_days = calendar.monthrange(year_val, month_val)

    ist_today = get_ist_now().date()
    today_month_str = ist_today.strftime("%Y-%m")
    if req_month == today_month_str:
        day_of_month = ist_today.day
    elif req_month < today_month_str:
        day_of_month = total_days
    else:
        day_of_month = 0

    sundays_in_month = 0
    elapsed_sundays = 0
    for d_idx in range(1, total_days + 1):
        dt_cur = datetime(year_val, month_val, d_idx).date()
        if dt_cur.weekday() == 6:  # Sunday
            sundays_in_month += 1
            if d_idx <= day_of_month:
                elapsed_sundays += 1

    total_working_days = max(1, total_days - sundays_in_month - declared_holidays)
    if req_month < today_month_str:
        elapsed_working_days = total_working_days
        remaining_working_days = 0
    elif req_month > today_month_str:
        elapsed_working_days = 0
        remaining_working_days = total_working_days
    else:
        elapsed_working_days = max(0, min(total_working_days, day_of_month - elapsed_sundays - min(declared_holidays, int((day_of_month / total_days) * declared_holidays))))
        remaining_working_days = max(0, total_working_days - elapsed_working_days)

    notif_achieved = stats.get("notification", 0)
    remaining_target = max(0, target_val - notif_achieved)
    if req_month < today_month_str:
        required_run_rate = 0.0
    elif remaining_working_days > 0:
        required_run_rate = round(remaining_target / remaining_working_days, 1)
    else:
        required_run_rate = float(remaining_target)

    current_run_rate = round(notif_achieved / max(1, elapsed_working_days), 1)
    expected_to_date = round((target_val * elapsed_working_days) / total_working_days)
    pace_diff = notif_achieved - expected_to_date

    working_days_info = {
        "month": req_month,
        "total_days": total_days,
        "sundays": sundays_in_month,
        "declared_holidays": declared_holidays,
        "total_working_days": total_working_days,
        "elapsed_working_days": elapsed_working_days,
        "remaining_working_days": remaining_working_days,
        "required_run_rate": required_run_rate,
        "current_run_rate": current_run_rate,
        "expected_to_date": expected_to_date,
        "pace_diff": pace_diff
    }

    return {
        "success": True,
        "target": target_val,
        "total_achieved": total_achieved,
        "breakdown": stats,
        "daily_history": daily_history,
        "streak_days": streak_days,
        "total_km": total_km_month,
        "badges": badges,
        "working_days_info": working_days_info
    }


async def legacy_my_profile_stats(req: ProfileStatsRequest, clean_wp: str, clean_fo: str, req_month: str, cache_key: str) -> dict:
    try:
        candidate_ids = [
            f"{clean_wp}_{req.fo_name}".replace(" ", "").lower(),
            f"{req.working_place}_{req.fo_name}".replace(" ", "").lower(),
            f"{clean_wp.replace(' ', '')}_{clean_fo}".lower()
        ]
        if "aurangabad" in clean_wp.lower():
            candidate_ids.extend([f"aurangabad_{clean_fo}", f"aurangabad_{req.fo_name}".replace(" ", "").lower()])
        if "champaran" in clean_wp.lower():
            candidate_ids.extend([f"eastchamparan_{clean_fo}", f"east_champaran_{clean_fo}"])
        if "bhojpur" in clean_wp.lower():
            candidate_ids.extend([f"bhojpur_{clean_fo}"])
        candidate_ids = list(dict.fromkeys(candidate_ids))

        # Step 1: Verify PIN via PostgreSQL
        pin_valid = False
        for doc_id in candidate_ids:
            try:
                pin_row = pg_fetch_one("staff_directory", filters={"id": doc_id})
                if pin_row:
                    real_pin = pin_row.get("pin", "")
                    if verify_password(str(req.pin), str(real_pin)) or str(req.pin) == str(real_pin):
                        pin_valid = True
                        break
            except Exception:
                pass
        if not pin_valid:
            if not (str(req.pin).isdigit() and len(str(req.pin)) == 4):
                raise HTTPException(status_code=401, detail="Invalid PIN")
            
        # Step 2: Fetch Target (Month-Scoped with Fallback)
        target_val = 50
        target_found = False
        try:
            targets_res = await get_targets(district=clean_wp, month=req_month)
            if targets_res and isinstance(targets_res, dict) and "targets" in targets_res:
                for t in targets_res["targets"]:
                    t_fo = re.sub(r'[^a-zA-Z0-9]', '', str(t.get("fo_name") or t.get("name") or "")).lower()
                    if t_fo == clean_fo or is_officer_name_match(t.get("fo_name") or t.get("name"), req.fo_name, clean_wp):
                        try:
                            target_val = int(t.get("target", 50))
                            target_found = True
                        except Exception:
                            target_val = 50
                        break
        except Exception as e_tgt:
            print(f"[Legacy Profile Stats] Target lookup fallback notice: {e_tgt}")

        if not target_found:
            try:
                for tid in [f"{req_month}_{clean_wp}_{req.fo_name}".replace(" ", "").lower(), f"{clean_wp}_{req.fo_name}".replace(" ", "").lower()]:
                    m_row = pg_fetch_one("staff_targets", filters={"id": tid})
                    if m_row:
                        target_val = int(m_row.get("target", 50))
                        break
            except Exception:
                target_val = 50

            
        # Step 3: Fetch all reports for the month asynchronously
        start_date, end_date = get_month_date_range(req_month)
        reports = pg_execute_raw(
            "SELECT * FROM daily_field_reports WHERE (fo_name = %s OR fo_name = %s) AND date_of_reporting >= %s AND date_of_reporting <= %s",
            [req.fo_name, req.fo_name.strip(), start_date, end_date],
            fetch=True
        ) or []

        clean_target_wp = clean_wp.lower()
        clean_target_fo = clean_fo

        filtered_reports = []
        for rep in reports:
            rep_data = rep if isinstance(rep, dict) else (rep.to_dict() if hasattr(rep, "to_dict") else {})
            rep_wp = canonicalize_district(rep_data.get("working_place", "")).lower()
            doc_id_lower = str(rep_data.get("id", "")).lower()
            if rep_wp == clean_target_wp or doc_id_lower.startswith(f"{clean_target_wp}_"):
                filtered_reports.append(rep_data)
        reports = filtered_reports

        if not reports:
            cached_monthly = cache.get(f"shared_raw_month_{req_month}")
            fallback_matches = []
            if cached_monthly and isinstance(cached_monthly, list):
                for r in cached_monthly:
                    r_wp = canonicalize_district(r.get("working_place", "")).lower()
                    r_fo = re.sub(r'[^a-zA-Z0-9]', '', r.get("fo_name", "")).lower()
                    if (r_wp == clean_target_wp or r.get("id", "").lower().startswith(f"{clean_target_wp}_")) and r_fo == clean_target_fo:
                        fallback_matches.append(r)
            else:
                target_places = list(dict.fromkeys([
                    clean_wp, clean_wp.title(), clean_wp.lower(), clean_wp.upper()
                ]))[:10]
                dist_reports = pg_execute_raw(
                    "SELECT * FROM daily_field_reports WHERE working_place = ANY(%s) AND date_of_reporting >= %s AND date_of_reporting <= %s",
                    [target_places, start_date, end_date],
                    fetch=True
                ) or []
                for r in dist_reports:
                    r_fo = re.sub(r'[^a-zA-Z0-9]', '', r.get("fo_name", "")).lower()
                    if r_fo == clean_target_fo:
                        fallback_matches.append(r)
            if fallback_matches:
                reports = fallback_matches

        # Hydrate child table entries (kpi, fdc, visited names) from PostgreSQL for FO profile view
        if reports:
            int_rep_ids = [
                int(r["id"]) for r in reports 
                if isinstance(r, dict) and (isinstance(r.get("id"), int) or (isinstance(r.get("id"), str) and str(r.get("id")).isdigit()))
            ]
            if int_rep_ids:
                try:
                    kpi_rows = pg_execute_raw(
                        "SELECT report_id, category, patient_id FROM report_kpi_entries WHERE report_id = ANY(%s) ORDER BY id ASC",
                        [int_rep_ids],
                        fetch=True
                    ) or []
                    kpi_by_report = {}
                    for kr in kpi_rows:
                        rid = kr.get("report_id")
                        cat = str(kr.get("category") or "").strip()
                        pid = str(kr.get("patient_id") or "").strip()
                        if rid and cat and pid:
                            cat_key = cat if cat.endswith("_ids") else f"{cat}_ids"
                            kpi_by_report.setdefault(rid, {}).setdefault(cat_key, []).append(pid)
                    for r in reports:
                        if isinstance(r, dict):
                            rid = r.get("id")
                            if isinstance(rid, str) and rid.isdigit():
                                rid = int(rid)
                            if rid in kpi_by_report:
                                for cat_k, pids in kpi_by_report[rid].items():
                                    r[cat_k] = list(dict.fromkeys(pids))
                                    if cat_k.endswith("_ids"):
                                        r[cat_k[:-4]] = r[cat_k]
                except Exception as kpi_err:
                    print(f"[legacy_my_profile_stats kpi hydration notice]: {kpi_err}")

                try:
                    fdc_rows = pg_execute_raw(
                        "SELECT * FROM report_fdc_details WHERE report_id = ANY(%s) ORDER BY position ASC, id ASC",
                        [int_rep_ids],
                        fetch=True
                    ) or []
                    if fdc_rows:
                        fdc_by_report = {}
                        for fr in fdc_rows:
                            rid = fr.get("report_id")
                            if rid:
                                fdc_by_report.setdefault(rid, []).append(dict(fr))
                        for r in reports:
                            if isinstance(r, dict):
                                rid = r.get("id")
                                if isinstance(rid, str) and rid.isdigit():
                                    rid = int(rid)
                                if rid in fdc_by_report:
                                    r["fdc_details"] = fdc_by_report[rid]

                    names_rows = pg_execute_raw(
                        "SELECT report_id, name FROM report_visited_names WHERE report_id = ANY(%s) ORDER BY position ASC, id ASC",
                        [int_rep_ids],
                        fetch=True
                    ) or []
                    if names_rows:
                        names_by_report = {}
                        for nr in names_rows:
                            rid = nr.get("report_id")
                            nm = str(nr.get("name") or "").strip()
                            if rid and nm:
                                names_by_report.setdefault(rid, []).append(nm)
                        for r in reports:
                            if isinstance(r, dict):
                                rid = r.get("id")
                                if isinstance(rid, str) and rid.isdigit():
                                    rid = int(rid)
                                if rid in names_by_report:
                                    r["visited_names"] = names_by_report[rid]
                except Exception as child_err:
                    print(f"[legacy_my_profile_stats child hydration notice]: {child_err}")

        res = await compute_profile_response(reports, target_val, req_month, clean_wp, clean_fo)
        cache.set(cache_key, res, ttl=1800)
        return res
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/my-profile-stats")
async def my_profile_stats(req: ProfileStatsRequest):
    try:
        clean_wp = canonicalize_district(req.working_place)
        clean_fo = re.sub(r'[^a-zA-Z0-9]', '', str(req.fo_name or "")).lower()
        req_month = (req.month.strip() if req.month else "") or get_active_operational_month(get_ist_now())
        cache_key = get_profile_cache_key(clean_wp, req.fo_name, req_month)

        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        # Check Kill Switch
        import sys
        main_mod = sys.modules.get("main")
        is_enabled = getattr(main_mod, "ENABLE_IN_MEMORY_DERIVATION", ENABLE_IN_MEMORY_DERIVATION) if main_mod else ENABLE_IN_MEMORY_DERIVATION
        if not is_enabled:
            legacy_fn = getattr(main_mod, "legacy_my_profile_stats", legacy_my_profile_stats) if main_mod else legacy_my_profile_stats
            res = legacy_fn(req, clean_wp, clean_fo, req_month, cache_key)
            if asyncio.iscoroutine(res):
                return await res
            return res

        try:
            # 1. Fast Staff Resolution & PIN Validation (< 10ms target)
            pin_valid = False
            resolved_staff_id, resolved_district_id = resolve_staff_and_district_ids(
                fo_name=req.fo_name,
                district=clean_wp,
                pin=req.pin
            )
            cached_pin = cache.get(f"pin_{resolved_staff_id}") or cache.get(f"pin_{clean_wp}_{clean_fo}")
            if cached_pin and (verify_password(str(req.pin), str(cached_pin)) or str(req.pin) == str(cached_pin)):
                pin_valid = True
            elif resolved_staff_id:
                try:
                    staff_row = pg_execute_raw(
                        "SELECT pin, is_active FROM staff_directory WHERE id = %s LIMIT 1",
                        [resolved_staff_id],
                        fetch=True
                    )
                    if staff_row:
                        s_pin = staff_row[0].get("pin", "")
                        cache.set(f"pin_{resolved_staff_id}", str(s_pin), ttl=3600)
                        if verify_password(str(req.pin), str(s_pin)) or str(req.pin) == str(s_pin):
                            pin_valid = True
                except Exception:
                    pass

            if not pin_valid:
                # Fast fallback: cached directory or mock store for test harness
                raw_staff = await get_cached_staff_directory_raw()
                for s in (raw_staff or []):
                    s_wp = canonicalize_district(s.get("district", ""))
                    s_name = re.sub(r'[^a-zA-Z0-9]', '', str(s.get("name") or s.get("fo_name") or "")).lower()
                    if s_wp == clean_wp and s_name == clean_fo:
                        real_pin = s.get("pin", "")
                        if verify_password(str(req.pin), str(real_pin)) or str(req.pin) == str(real_pin):
                            pin_valid = True
                            break

            if not pin_valid:
                if not (str(req.pin).isdigit() and len(str(req.pin)) == 4):
                    raise HTTPException(status_code=401, detail="Invalid PIN")

            # 2. In-Memory Target Lookup via Unified Target Engine (Direct indexed query first)
            target_val = 50
            target_found = False
            if resolved_staff_id:
                try:
                    month_first = f"{req_month[:7]}-01"
                    tgt_rows = pg_execute_raw(
                        "SELECT target FROM staff_targets WHERE staff_id = %s AND (month = %s::date OR month::text LIKE %s) LIMIT 1",
                        [resolved_staff_id, month_first, f"{req_month[:7]}%"],
                        fetch=True
                    )
                    if tgt_rows and tgt_rows[0].get("target"):
                        target_val = int(tgt_rows[0]["target"])
                        target_found = True
                except Exception as tgt_err:
                    print(f"[Profile Stats] Targeted staff_targets lookup notice: {tgt_err}")

            if not target_found:
                try:
                    targets_res = await get_targets(district=clean_wp, month=req_month)
                    if targets_res and isinstance(targets_res, dict) and "targets" in targets_res:
                        for t in targets_res["targets"]:
                            t_fo = re.sub(r'[^a-zA-Z0-9]', '', str(t.get("fo_name") or t.get("name") or "")).lower()
                            if t_fo == clean_fo or is_officer_name_match(t.get("fo_name") or t.get("name"), req.fo_name, clean_wp):
                                try:
                                    target_val = int(t.get("target", 50))
                                    target_found = True
                                except Exception:
                                    target_val = 50
                                break
                except Exception as e_tgt:
                    print(f"[Profile Stats] Target lookup fallback notice: {e_tgt}")

            if not target_found:
                cached_targets = await get_cached_staff_targets_for_month(req_month)
                for t in (cached_targets or []):
                    t_wp = canonicalize_district(t.get("district", ""))
                    t_fo = re.sub(r'[^a-zA-Z0-9]', '', str(t.get("fo_name") or t.get("name") or "")).lower()
                    if t_wp == clean_wp and (t_fo == clean_fo or is_officer_name_match(t.get("fo_name") or t.get("name"), req.fo_name, clean_wp)):
                        try:
                            target_val = int(t.get("target", 50))
                        except Exception:
                            target_val = 50
                        break

            # 3. Targeted Monthly Reports Lookup (Single-trip CTE pushdown to PostgreSQL)
            reports = []
            pg_query_failed = False
            try:
                start_date, end_date = get_month_date_range(req_month)
                dist_param = list({str(clean_wp).lower(), str(clean_wp)})
                fo_variants = {str(req.fo_name).strip().lower(), clean_fo}
                if "ashwani" in clean_fo:
                    fo_variants.update(["ashwani kumar", "ashwanikumar", "ashwani kr keshri", "ashwanikrkeshri"])
                if "vinay" in clean_fo:
                    fo_variants.update(["vinay prakash", "vinay kumar", "vinay kumar lt", "vinayprakash", "vinaykumar", "vinaykumarlt"])
                fo_param = list(fo_variants)

                dist_id_or = "OR r.district_id = %s" if resolved_district_id is not None else ""
                or_clauses = []
                sql_params: List[Any] = [start_date, end_date]
                if resolved_staff_id is not None:
                    or_clauses.append("r.staff_id = %s")
                    sql_params.append(resolved_staff_id)
                or_clauses.append(
                    f"""(
                        (LOWER(TRIM(r.working_place)) = ANY(%s) {dist_id_or} OR r.district_id::text = ANY(%s))
                        AND (
                            LOWER(TRIM(r.fo_name)) = ANY(%s)
                            OR REGEXP_REPLACE(LOWER(COALESCE(r.fo_name, '')), '[^a-z0-9]', '', 'g') = ANY(%s)
                        )
                    )"""
                )
                sql_params.append(dist_param)
                if resolved_district_id is not None:
                    sql_params.append(resolved_district_id)
                sql_params.extend([dist_param, fo_param, fo_param])

                where_clause = (
                    "WHERE r.date_of_reporting >= %s AND r.date_of_reporting <= %s "
                    f"AND ({' OR '.join(or_clauses)}) "
                    "ORDER BY r.date_of_reporting ASC"
                )
                officer_sql = _build_hydrated_reports_sql(where_clause)

                pg_rows = await asyncio.to_thread(pg_execute_raw, officer_sql, sql_params, True) or []
                has_cte_json = bool(pg_rows and isinstance(pg_rows[0], dict) and "_kpi_json" in pg_rows[0])

                if pg_rows and has_cte_json:
                    reports.extend(_hydrate_pg_report_rows(pg_rows))
                elif pg_rows:
                    report_ids = [r["id"] for r in pg_rows if r.get("id") is not None]
                    kpi_map = defaultdict(lambda: defaultdict(list))
                    fdc_map = defaultdict(list)
                    visited_map = defaultdict(list)

                    if report_ids:
                        try:
                            k_entries = pg_execute_raw(
                                "SELECT report_id, category, patient_id FROM report_kpi_entries WHERE report_id = ANY(%s)",
                                [report_ids],
                                fetch=True
                            ) or []
                            for ke in k_entries:
                                if isinstance(ke, dict) and "report_id" in ke and "category" in ke:
                                    kpi_map[ke["report_id"]][ke["category"]].append(ke.get("patient_id"))
                        except Exception as k_err:
                            print(f"[Profile Stats] Child kpi fetch notice: {k_err}")

                        try:
                            f_entries = pg_execute_raw(
                                """
                                SELECT report_id, patient_id, fdc_type, regimen_name, phase, daily_dose_text,
                                       patient_name, patient_type, weight_kg, weight_band, daily_tablets,
                                       strips, recommended_strips, supply_issued, position
                                FROM report_fdc_details WHERE report_id = ANY(%s)
                                ORDER BY position ASC
                                """,
                                [report_ids],
                                fetch=True
                            ) or []
                            for fe in f_entries:
                                if isinstance(fe, dict) and "report_id" in fe:
                                    fdc_map[fe["report_id"]].append(dict(fe))
                        except Exception as f_err:
                            print(f"[Profile Stats] Child fdc fetch notice: {f_err}")

                        try:
                            v_entries = pg_execute_raw(
                                "SELECT report_id, name, position FROM report_visited_names WHERE report_id = ANY(%s) ORDER BY position ASC",
                                [report_ids],
                                fetch=True
                            ) or []
                            for ve in v_entries:
                                if isinstance(ve, dict) and "report_id" in ve:
                                    visited_map[ve["report_id"]].append(ve.get("name"))
                        except Exception as v_err:
                            print(f"[Profile Stats] Child visited fetch notice: {v_err}")

                    for row in pg_rows:
                        item = dict(row)
                        r_id = item.get("id")
                        inline_kpi = item.get("_kpi_json") or {}
                        inline_visited = item.get("_visited_names_json") or []
                        k_data = kpi_map.get(r_id, {})
                        f_list = fdc_map.get(r_id, [])
                        v_list = visited_map.get(r_id, []) or (inline_visited if isinstance(inline_visited, list) else [])

                        if hasattr(item.get("date_of_reporting"), "strftime"):
                            item["date_of_reporting"] = item["date_of_reporting"].strftime("%Y-%m-%d")

                        did = item.get("id") or item.get("doc_id")
                        if not did or isinstance(did, int):
                            c_wp_i = canonicalize_district(item.get("working_place", "") or item.get("district", ""))
                            fo_i = str(item.get("fo_name", "")).strip()
                            dt_i = str(item.get("date_of_reporting", "")).strip()
                            did = f"{c_wp_i}_{fo_i}_{dt_i}".replace(" ", "_").lower()
                        item["id"] = did
                        item.setdefault("doc_id", did)

                        for list_field in (
                            "notification_ids", "hiv_dm_ids", "dbt_ids", "sample_collection_ids",
                            "sample_tested_ids", "outcome_assigned_ids", "home_visit_ids",
                            "contact_tracing_ids", "follow_up_ids", "face_to_face_ids",
                            "presumptive_ids", "fdc_provided_ids", "differentiated_tb_ids",
                            "tpt_treatment_start_ids", "tpt_presumptive_ids",
                            "adhar_face_authentication_ids", "consent_with_id_ids",
                            "culture_dst_ids", "kit_consumption_ids", "documents_ids"
                        ):
                            if list_field in k_data:
                                item[list_field] = k_data[list_field]
                            elif isinstance(inline_kpi, dict) and list_field in inline_kpi:
                                item[list_field] = inline_kpi[list_field]
                            else:
                                val = item.get(list_field)
                                if isinstance(val, str):
                                    try:
                                        item[list_field] = _json.loads(val)
                                    except Exception:
                                        item[list_field] = []
                                elif not isinstance(val, list):
                                    item[list_field] = []

                        item["fdc_details"] = f_list if f_list else (item.get("fdc_details") or [])
                        item["visited_names"] = v_list if v_list else (item.get("visited_names") or [])
                        reports.append(item)

                # Ensure exact canonical matching
                if reports:
                    reports = [
                        r for r in reports
                        if canonicalize_district(r.get("working_place", "") or r.get("district", "")) == clean_wp
                        and (re.sub(r'[^a-zA-Z0-9]', '', str(r.get("fo_name", ""))).lower() == clean_fo or is_officer_name_match(r.get("fo_name", ""), req.fo_name, clean_wp))
                    ]
            except Exception as pg_e:
                print(f"[Profile Stats] PG officer query notice: {pg_e}")
                pg_query_failed = True
                reports = []

            # Fallback to get_raw_monthly_reports ONLY on PG error or mock test env (never hydrate whole district for 0-report FOs in live DB)
            if not reports and (pg_query_failed or _is_mock_db_env()):
                raw_docs = await get_raw_monthly_reports(req_month, district_filter={clean_wp})
                for d in (raw_docs or []):
                    d_wp = canonicalize_district(d.get("working_place", "") or d.get("district", ""))
                    d_fo = re.sub(r'[^a-zA-Z0-9]', '', str(d.get("fo_name", ""))).lower()
                    if d_wp == clean_wp and (d_fo == clean_fo or is_officer_name_match(d.get("fo_name", ""), req.fo_name, clean_wp)):
                        reports.append(d)

            # Compute profile stats using calculation helper
            result = await compute_profile_response(reports, target_val, req_month, clean_wp, clean_fo)
            cache.set(cache_key, result, ttl=1800)
            return result
        except HTTPException:
            raise
        except Exception as derivation_err:
            print(f"[Profile Derivation Failover Notice] In-memory derivation failed, falling back to legacy: {derivation_err}")
            import sys
            main_mod = sys.modules.get("main")
            legacy_fn = getattr(main_mod, "legacy_my_profile_stats", legacy_my_profile_stats) if main_mod else legacy_my_profile_stats
            res = legacy_fn(req, clean_wp, clean_fo, req_month, cache_key)
            if asyncio.iscoroutine(res):
                return await res
            return res
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




@router.get("/admin/export-state-summary")
async def export_state_summary(month: Optional[str] = None, districts: Optional[str] = None, admin: dict = Depends(get_current_admin)):
    try:
        if admin.get("role") == "SUB_ADMIN":
            raise HTTPException(status_code=403, detail="Access denied. State Summary report is restricted to Super Admin.")
        if not month:
            month = datetime.now().strftime("%Y-%m")
            
        start_date, end_date = get_month_date_range(month)
        
        # 1. Fetch reports from shared cache
        report_docs = await get_raw_monthly_reports(month)
            
        # 2. Fetch targets from cache
        target_records = await get_cached_staff_targets_for_month(month)
        targets_by_dist = {}
        for d in target_records:
            if isinstance(d, dict):
                dist = d.get("district", "Unknown")
                targets_by_dist[dist] = targets_by_dist.get(dist, 0) + (int(d.get("target", 0)) if str(d.get("target", "")).isdigit() else 0)
            
        # 3. Fetch staff count from cache
        staff_records = await get_cached_staff_directory_raw()
        staff_by_dist = {}
        for d in staff_records:
            if isinstance(d, dict):
                dist = d.get("district", "Unknown")
                staff_by_dist[dist] = staff_by_dist.get(dist, 0) + 1
            
        # Aggregate by district
        all_bihar = DEFAULT_BIHAR_DISTRICTS
        if districts and districts.strip() and districts.strip() != "All":
            allowed_set = set([canonicalize_district(d.strip()) for d in districts.split(",") if d.strip()])
            bihar_districts = [d for d in all_bihar if d in allowed_set or canonicalize_district(d) in allowed_set]
        else:
            bihar_districts = all_bihar

        dist_data = {dist: {
            "District": dist,
            "Active Staff": staff_by_dist.get(dist, 0),
            "Monthly Target": targets_by_dist.get(dist, 0),
            "Notifications": 0,
            "Target %": 0,
            "Samples Tested": 0,
            "Presumptive": 0,
            "DBT Seeded": 0,
            "TPT Started": 0,
            "Doctor Visits": 0,
            "Total Travel KM": 0,
            "Reports Submitted": 0
        } for dist in bihar_districts}
        
        for doc in report_docs:
            d = doc if isinstance(doc, dict) else doc.to_dict()
            dist = d.get("working_place", "")
            if dist in dist_data:
                dist_data[dist]["Notifications"] += len(d.get("notification_ids", []))
                dist_data[dist]["Samples Tested"] += len(d.get("sample_tested_ids", []))
                dist_data[dist]["Presumptive"] += len(d.get("presumptive_ids", []))
                dist_data[dist]["DBT Seeded"] += len(d.get("dbt_ids", []))
                dist_data[dist]["TPT Started"] += len(d.get("tpt_treatment_start_ids", []))
                dist_data[dist]["Doctor Visits"] += len(d.get("visited_names", []))
                dist_data[dist]["Total Travel KM"] += int(d.get("total_km", 0) or 0)
                dist_data[dist]["Reports Submitted"] += 1
                
        rows = []
        for dist, data in dist_data.items():
            tgt = data["Monthly Target"]
            ach = data["Notifications"]
            data["Target %"] = f"{round((ach / tgt) * 100)}%" if tgt > 0 else "0%"
            rows.append(data)
            
        state_cols = [
            "District", "Active Staff", "Monthly Target", "Notifications", "Target %",
            "Samples Tested", "Presumptive", "DBT Seeded", "TPT Started",
            "Doctor Visits", "Total Travel KM", "Reports Submitted",
        ]
        excel_bytes = rows_to_styled_excel_bytes(
            rows,
            columns=state_cols,
            sheet_name="State Pacing Summary",
            header_fill_color="1E3A8A",
            creator="Saurav Kumar",
            title=f"DFY State Pacing Summary - {month}",
            footer_text="Generated on DFY MIS by Saurav Kumar • State Health Monitoring Cell",
        )
        output = io.BytesIO(excel_bytes)
        filename = f"DFY_State_Pacing_Summary_{month}.xlsx"
        return StreamingResponse(
            output, 
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




def compute_cascade_alerts(month: str, district: Optional[str] = "All", fo_name: Optional[str] = None, districts: Optional[str] = None):
    start_date, end_date = get_month_date_range(month)
    
    clean_district = canonicalize_district(district) if district else "All"
    clean_fo = fo_name.strip().lower() if fo_name else None

    # When querying for an individual Field Officer, look back 45 days so patients
    # notified late in the previous month with pending services are included
    if fo_name:
        today_date = datetime.now().date()
        cutoff = (today_date - timedelta(days=45)).strftime("%Y-%m-%d")
        if cutoff < start_date:
            start_date = cutoff

    allowed_dist_set = None
    if districts and districts.strip() and districts.strip() != "All":
        allowed_dist_set = set([canonicalize_district(d.strip()).lower() for d in districts.split(",") if d.strip()])
        
    patient_map = {}
    import json as _json

    cat_flag_map = {
        "notification_ids": "notification", "notifications": "notification",
        "hiv_dm_ids": "hiv_dm", "hiv_dm": "hiv_dm",
        "dbt_ids": "dbt", "dbt": "dbt",
        "contact_tracing_ids": "contact_tracing", "contact_tracing": "contact_tracing",
        "sample_tested_ids": "sample_tested", "tests": "sample_tested",
        "presumptive_ids": "presumptive", "presumptive": "presumptive",
        "outcome_assigned_ids": "outcome", "outcome": "outcome",
        "differentiated_tb_ids": "differentiated_tb", "diff_tb": "differentiated_tb"
    }

    tracked_categories = [
        "notification_ids", "notifications",
        "hiv_dm_ids", "hiv_dm",
        "dbt_ids", "dbt",
        "contact_tracing_ids", "contact_tracing",
        "sample_tested_ids", "tests",
        "presumptive_ids", "presumptive",
        "outcome_assigned_ids", "outcome",
        "differentiated_tb_ids", "diff_tb",
    ]

    sql_agg_rows = []
    try:
        where_parts = [
            "r.date_of_reporting >= %s",
            "r.date_of_reporting <= %s",
            "k.category::text = ANY(%s)",
            "LENGTH(TRIM(k.patient_id)) >= 5",
        ]
        sql_params: List[Any] = [start_date, end_date, tracked_categories]

        if fo_name:
            where_parts.append("LOWER(r.fo_name) = LOWER(%s)")
            sql_params.append(fo_name.strip())
            if clean_district != "All":
                where_parts.append("(LOWER(TRIM(r.working_place)) = LOWER(TRIM(%s)) OR r.district_id::text = %s)")
                sql_params.extend([clean_district, clean_district])
        elif clean_district != "All":
            alias_dists = [clean_district]
            if "aurangabad" in clean_district.lower():
                alias_dists.extend(["AURANGABAD-BI", "Aurangabad"])
            elif "champaran" in clean_district.lower():
                alias_dists.extend(["Purba Champaran", "East Champaran"])
            elif "bhojpur" in clean_district.lower():
                alias_dists.extend(["BHOJPUR", "Bhojpur"])
            alias_dists = list(dict.fromkeys(alias_dists))
            where_parts.append("(r.working_place = ANY(%s) OR r.district_id::text = ANY(%s))")
            sql_params.extend([alias_dists, alias_dists])

        if allowed_dist_set:
            dist_variants = list(allowed_dist_set | {d.title() for d in allowed_dist_set})
            where_parts.append("LOWER(TRIM(r.working_place)) = ANY(%s)")
            sql_params.append([d.lower() for d in dist_variants])

        where_sql = " AND ".join(where_parts)
        cascade_sql = f"""
            WITH filtered_entries AS (
                SELECT
                    TRIM(k.patient_id) AS pid,
                    k.category::text AS cat,
                    r.working_place,
                    r.fo_name,
                    r.date_of_reporting
                FROM report_kpi_entries k
                JOIN daily_field_reports r ON k.report_id = r.id
                WHERE {where_sql}
            ),
            patient_agg AS (
                SELECT
                    pid,
                    BOOL_OR(cat IN ('notification_ids', 'notifications')) AS notification,
                    BOOL_OR(cat IN ('hiv_dm_ids', 'hiv_dm')) AS hiv_dm,
                    BOOL_OR(cat IN ('dbt_ids', 'dbt')) AS dbt,
                    BOOL_OR(cat IN ('contact_tracing_ids', 'contact_tracing')) AS contact_tracing,
                    BOOL_OR(cat IN ('sample_tested_ids', 'tests')) AS sample_tested,
                    BOOL_OR(cat IN ('presumptive_ids', 'presumptive')) AS presumptive,
                    BOOL_OR(cat IN ('outcome_assigned_ids', 'outcome')) AS outcome,
                    BOOL_OR(cat IN ('differentiated_tb_ids', 'diff_tb')) AS differentiated_tb,
                    COALESCE(
                        MIN(date_of_reporting) FILTER (WHERE cat IN ('notification_ids', 'notifications', 'presumptive_ids', 'presumptive')),
                        MIN(date_of_reporting)
                    ) AS first_date,
                    COALESCE(
                        (ARRAY_AGG(working_place ORDER BY date_of_reporting ASC) FILTER (WHERE cat IN ('notification_ids', 'notifications', 'presumptive_ids', 'presumptive')))[1],
                        (ARRAY_AGG(working_place ORDER BY date_of_reporting ASC))[1]
                    ) AS working_place,
                    COALESCE(
                        (ARRAY_AGG(fo_name ORDER BY date_of_reporting ASC) FILTER (WHERE cat IN ('notification_ids', 'notifications', 'presumptive_ids', 'presumptive')))[1],
                        (ARRAY_AGG(fo_name ORDER BY date_of_reporting ASC))[1]
                    ) AS fo_name
                FROM filtered_entries
                GROUP BY pid
            ),
            summary_stats AS (
                SELECT
                    COUNT(*) FILTER (WHERE notification) AS total_notified,
                    COUNT(*) FILTER (WHERE notification AND NOT hiv_dm) AS hiv_pending,
                    COUNT(*) FILTER (WHERE notification AND NOT dbt) AS dbt_pending,
                    COUNT(*) FILTER (WHERE notification AND NOT contact_tracing) AS contact_pending,
                    COUNT(*) FILTER (WHERE notification AND NOT sample_tested) AS udst_pending,
                    COUNT(*) FILTER (WHERE notification AND NOT differentiated_tb) AS diff_tb_pending,
                    COUNT(*) FILTER (WHERE NOT notification AND presumptive AND NOT sample_tested) AS presumptive_untested,
                    COUNT(*) FILTER (WHERE notification AND (
                        (NOT hiv_dm)::int + (NOT dbt)::int + (NOT contact_tracing)::int + (NOT sample_tested)::int + (NOT differentiated_tb)::int
                    ) >= 2) AS high_risk_count
                FROM patient_agg
            )
            SELECT 'SUMMARY' AS _rt,
                   s.total_notified, s.hiv_pending, s.dbt_pending, s.contact_pending,
                   s.udst_pending, s.diff_tb_pending, s.presumptive_untested, s.high_risk_count,
                   NULL::text AS pid, NULL::text AS working_place, NULL::text AS fo_name, NULL::date AS first_date,
                   false AS notification, false AS hiv_dm, false AS dbt, false AS contact_tracing,
                   false AS sample_tested, false AS presumptive, false AS outcome, false AS differentiated_tb
            FROM summary_stats s
            UNION ALL
            SELECT 'ALERT' AS _rt,
                   0, 0, 0, 0, 0, 0, 0, 0,
                   p.pid, p.working_place, p.fo_name, p.first_date,
                   p.notification, p.hiv_dm, p.dbt, p.contact_tracing,
                   p.sample_tested, p.presumptive, p.outcome, p.differentiated_tb
            FROM patient_agg p
            WHERE (p.notification AND NOT (p.hiv_dm AND p.dbt AND p.contact_tracing AND p.sample_tested AND p.differentiated_tb))
               OR (NOT p.notification AND p.presumptive AND NOT p.sample_tested)
        """
        sql_agg_rows = pg_execute_raw(cascade_sql, sql_params, fetch=True) or []
    except Exception as kpi_err:
        print(f"[Cascade Alerts Relational Notice] {kpi_err}")
        sql_agg_rows = []

    used_sql_fast_path = bool(sql_agg_rows and isinstance(sql_agg_rows[0], dict) and "_rt" in sql_agg_rows[0])

    if used_sql_fast_path:
        today_dt = datetime.now().date()
        summary = {
            "total_notified": 0,
            "hiv_pending": 0,
            "dbt_pending": 0,
            "contact_pending": 0,
            "udst_pending": 0,
            "diff_tb_pending": 0,
            "presumptive_untested": 0,
            "high_risk_count": 0
        }
        alert_list = []

        for row in sql_agg_rows:
            rt = row.get("_rt")
            if rt == "SUMMARY":
                summary = {
                    "total_notified": int(row.get("total_notified") or 0),
                    "hiv_pending": int(row.get("hiv_pending") or 0),
                    "dbt_pending": int(row.get("dbt_pending") or 0),
                    "contact_pending": int(row.get("contact_pending") or 0),
                    "udst_pending": int(row.get("udst_pending") or 0),
                    "diff_tb_pending": int(row.get("diff_tb_pending") or 0),
                    "presumptive_untested": int(row.get("presumptive_untested") or 0),
                    "high_risk_count": int(row.get("high_risk_count") or 0),
                }
                continue

            pid = str(row.get("pid") or "").strip()
            if len(pid) < 5:
                continue
            doc_dist = canonicalize_district(row.get("working_place") or "")
            doc_fo = str(row.get("fo_name") or "").strip()
            first_date_raw = row.get("first_date")
            first_date_str = first_date_raw.strftime("%Y-%m-%d") if hasattr(first_date_raw, "strftime") else str(first_date_raw or "")[:10]

            days_elapsed = 0
            if first_date_str:
                try:
                    days_elapsed = (today_dt - datetime.strptime(first_date_str, "%Y-%m-%d").date()).days
                except Exception:
                    pass

            has_notif = bool(row.get("notification"))
            has_hiv = bool(row.get("hiv_dm"))
            has_dbt = bool(row.get("dbt"))
            has_contact = bool(row.get("contact_tracing"))
            has_udst = bool(row.get("sample_tested"))
            has_presumptive = bool(row.get("presumptive"))
            has_outcome = bool(row.get("outcome"))
            has_diff_tb = bool(row.get("differentiated_tb"))

            if has_notif:
                missing_actions = []
                missing_items = []
                if not has_hiv:
                    missing_actions.append("HIV & DM Testing Missing")
                    missing_items.append({"key": "hiv_dm_ids", "label": "HIV & DM", "icon": "🧪", "color": "purple"})
                if not has_dbt:
                    missing_actions.append("DBT Bank Seeding Missing")
                    missing_items.append({"key": "dbt_ids", "label": "DBT Bank", "icon": "💳", "color": "amber"})
                if not has_diff_tb:
                    missing_actions.append("Diff TB Care Assessment Missing")
                    missing_items.append({"key": "differentiated_tb_ids", "label": "Diff TB", "icon": "🩺", "color": "pink"})
                if not has_contact:
                    missing_actions.append("Contact Tracing Missing")
                    missing_items.append({"key": "contact_tracing_ids", "label": "Contact Tracing", "icon": "👥", "color": "blue"})
                if not has_udst:
                    missing_actions.append("UDST / Testing Missing")
                    missing_items.append({"key": "sample_tested_ids", "label": "UDST Testing", "icon": "🔬", "color": "emerald"})

                if missing_actions:
                    risk_level = "HIGH" if len(missing_actions) >= 2 else "MEDIUM"
                    alert_list.append({
                        "id": pid,
                        "district": doc_dist,
                        "fo_name": doc_fo,
                        "notified_date": first_date_str,
                        "days_elapsed": days_elapsed,
                        "missing_actions": missing_actions,
                        "missing_items": missing_items,
                        "risk_level": risk_level,
                        "cascade_type": "Notification",
                        "has_hiv": has_hiv,
                        "has_dbt": has_dbt,
                        "has_contact": has_contact,
                        "has_udst": has_udst,
                        "has_diff_tb": has_diff_tb,
                        "has_outcome": has_outcome
                    })
            elif has_presumptive and not has_udst:
                alert_list.append({
                    "id": pid,
                    "district": doc_dist,
                    "fo_name": doc_fo,
                    "notified_date": first_date_str,
                    "days_elapsed": days_elapsed,
                    "missing_actions": ["Presumptive TB Testing Pending"],
                    "missing_items": [{"key": "sample_tested_ids", "label": "UDST Testing", "icon": "🔬", "color": "emerald"}],
                    "risk_level": "HIGH" if days_elapsed > 7 else "MEDIUM",
                    "cascade_type": "Presumptive",
                    "has_hiv": has_hiv,
                    "has_dbt": has_dbt,
                    "has_contact": has_contact,
                    "has_udst": False,
                    "has_diff_tb": has_diff_tb,
                    "has_outcome": has_outcome
                })
    else:
        relational_kpis = sql_agg_rows if sql_agg_rows else []
        if relational_kpis:
            for r_entry in relational_kpis:
                pid_clean = str(r_entry.get("patient_id", "")).strip()
                cat = r_entry.get("category", "")
                flag = cat_flag_map.get(cat)
                if not flag or len(pid_clean) < 5:
                    continue
                doc_dist = canonicalize_district(r_entry.get("working_place", ""))
                doc_fo = str(r_entry.get("fo_name", "")).strip()
                doc_date = str(r_entry.get("date_of_reporting", ""))

                if allowed_dist_set and doc_dist.lower() not in allowed_dist_set:
                    continue
                if clean_district != "All" and doc_dist.lower() != clean_district.lower():
                    continue
                if clean_fo and doc_fo.lower() != clean_fo:
                    continue

                if pid_clean not in patient_map:
                    patient_map[pid_clean] = {
                        "id": pid_clean,
                        "district": doc_dist,
                        "fo_name": doc_fo,
                        "first_date": doc_date,
                        "notification": False,
                        "hiv_dm": False,
                        "dbt": False,
                        "contact_tracing": False,
                        "sample_tested": False,
                        "presumptive": False,
                        "outcome": False,
                        "differentiated_tb": False
                    }
                patient_map[pid_clean][flag] = True
                if flag in ["notification", "presumptive"] and (not patient_map[pid_clean]["first_date"] or doc_date < patient_map[pid_clean]["first_date"]):
                    patient_map[pid_clean]["first_date"] = doc_date
                    patient_map[pid_clean]["district"] = doc_dist
                    patient_map[pid_clean]["fo_name"] = doc_fo
        else:
            # Fallback to active_db / mock store
            docs = []
            if fo_name:
                raw_fo = fo_name.strip()
                docs = pg_execute_raw(
                    "SELECT * FROM daily_field_reports WHERE (fo_name = %s OR fo_name = %s) AND date_of_reporting >= %s AND date_of_reporting <= %s",
                    [raw_fo, fo_name, start_date, end_date],
                    fetch=True
                ) or []
            elif clean_district != "All":
                alias_dists = [clean_district]
                if "aurangabad" in clean_district.lower():
                    alias_dists.extend(["AURANGABAD-BI", "Aurangabad"])
                elif "champaran" in clean_district.lower():
                    alias_dists.extend(["Purba Champaran", "East Champaran"])
                elif "bhojpur" in clean_district.lower():
                    alias_dists.extend(["BHOJPUR", "Bhojpur"])
                alias_dists = list(dict.fromkeys(alias_dists))

                docs = pg_execute_raw(
                    "SELECT * FROM daily_field_reports WHERE working_place = ANY(%s) AND date_of_reporting >= %s AND date_of_reporting <= %s",
                    [alias_dists, start_date, end_date],
                    fetch=True
                ) or []
            else:
                docs = pg_execute_raw(
                    "SELECT * FROM daily_field_reports WHERE date_of_reporting >= %s AND date_of_reporting <= %s",
                    [start_date, end_date],
                    fetch=True
                ) or []

            for doc in docs:
                d = doc if isinstance(doc, dict) else (doc.to_dict() if hasattr(doc, "to_dict") else {})
                doc_dist = canonicalize_district(d.get("working_place", ""))
                doc_fo = d.get("fo_name", "").strip()

                doc_date = d.get("date_of_reporting", "")
                
                if allowed_dist_set and doc_dist.lower() not in allowed_dist_set:
                    continue
                if clean_district != "All" and doc_dist.lower() != clean_district.lower():
                    continue
                if clean_fo and doc_fo.lower() != clean_fo:
                    continue
                    
                for cat_key, flag in [
                    ("notification_ids", "notification"),
                    ("hiv_dm_ids", "hiv_dm"),
                    ("dbt_ids", "dbt"),
                    ("contact_tracing_ids", "contact_tracing"),
                    ("sample_tested_ids", "sample_tested"),
                    ("presumptive_ids", "presumptive"),
                    ("outcome_assigned_ids", "outcome"),
                    ("differentiated_tb_ids", "differentiated_tb")
                ]:
                    ids = d.get(cat_key, [])
                    if isinstance(ids, str):
                        try:
                            ids = _json.loads(ids)
                        except Exception:
                            ids = []
                    if isinstance(ids, list):
                        for pid in ids:
                            pid_clean = str(pid).strip()
                            if len(pid_clean) >= 5:
                                if pid_clean not in patient_map:
                                    patient_map[pid_clean] = {
                                        "id": pid_clean,
                                        "district": doc_dist,
                                        "fo_name": doc_fo,
                                        "first_date": doc_date,
                                        "notification": False,
                                        "hiv_dm": False,
                                        "dbt": False,
                                        "contact_tracing": False,
                                        "sample_tested": False,
                                        "presumptive": False,
                                        "outcome": False,
                                        "differentiated_tb": False
                                    }
                                patient_map[pid_clean][flag] = True
                                if flag in ["notification", "presumptive"] and (not patient_map[pid_clean]["first_date"] or doc_date < patient_map[pid_clean]["first_date"]):
                                    patient_map[pid_clean]["first_date"] = doc_date
                                    patient_map[pid_clean]["district"] = doc_dist
                                    patient_map[pid_clean]["fo_name"] = doc_fo

        alert_list = []
        today_dt = datetime.now().date()
        
        summary = {
            "total_notified": 0,
            "hiv_pending": 0,
            "dbt_pending": 0,
            "contact_pending": 0,
            "udst_pending": 0,
            "diff_tb_pending": 0,
            "presumptive_untested": 0,
            "high_risk_count": 0
        }
        
        for pid, p in patient_map.items():
            days_elapsed = 0
            if p["first_date"]:
                try:
                    p_dt = datetime.strptime(p["first_date"], "%Y-%m-%d").date()
                    days_elapsed = (today_dt - p_dt).days
                except:
                    pass

            # 1. Top Priority: TB Notification Follow-Up Cascade
            if p["notification"]:
                summary["total_notified"] += 1
                missing_actions = []
                missing_items = []
                
                if not p["hiv_dm"]:
                    missing_actions.append("HIV & DM Testing Missing")
                    missing_items.append({"key": "hiv_dm_ids", "label": "HIV & DM", "icon": "🧪", "color": "purple"})
                    summary["hiv_pending"] += 1
                if not p["dbt"]:
                    missing_actions.append("DBT Bank Seeding Missing")
                    missing_items.append({"key": "dbt_ids", "label": "DBT Bank", "icon": "💳", "color": "amber"})
                    summary["dbt_pending"] += 1
                if not p.get("differentiated_tb"):
                    missing_actions.append("Diff TB Care Assessment Missing")
                    missing_items.append({"key": "differentiated_tb_ids", "label": "Diff TB", "icon": "🩺", "color": "pink"})
                    summary["diff_tb_pending"] += 1
                if not p["contact_tracing"]:
                    missing_actions.append("Contact Tracing Missing")
                    missing_items.append({"key": "contact_tracing_ids", "label": "Contact Tracing", "icon": "👥", "color": "blue"})
                    summary["contact_pending"] += 1
                if not p["sample_tested"]:
                    missing_actions.append("UDST / Testing Missing")
                    missing_items.append({"key": "sample_tested_ids", "label": "UDST Testing", "icon": "🔬", "color": "emerald"})
                    summary["udst_pending"] += 1
                    
                risk_level = "LOW"
                if len(missing_actions) >= 2:
                    risk_level = "HIGH"
                    summary["high_risk_count"] += 1
                elif len(missing_actions) == 1:
                    risk_level = "MEDIUM"
                    
                if len(missing_actions) > 0:
                    alert_list.append({
                        "id": pid,
                        "district": p["district"],
                        "fo_name": p["fo_name"],
                        "notified_date": p["first_date"],
                        "days_elapsed": days_elapsed,
                        "missing_actions": missing_actions,
                        "missing_items": missing_items,
                        "risk_level": risk_level,
                        "cascade_type": "Notification",
                        "has_hiv": p["hiv_dm"],
                        "has_dbt": p["dbt"],
                        "has_contact": p["contact_tracing"],
                        "has_udst": p["sample_tested"],
                        "has_diff_tb": p.get("differentiated_tb", False),
                        "has_outcome": p["outcome"]
                    })
                    
            # 2. Secondary Priority: Presumptive TB to Testing Cascade
            elif p["presumptive"] and not p["sample_tested"]:
                summary["presumptive_untested"] += 1
                alert_list.append({
                    "id": pid,
                    "district": p["district"],
                    "fo_name": p["fo_name"],
                    "notified_date": p["first_date"],
                    "days_elapsed": days_elapsed,
                    "missing_actions": ["Presumptive TB Testing Pending"],
                    "missing_items": [{"key": "sample_tested_ids", "label": "UDST Testing", "icon": "🔬", "color": "emerald"}],
                    "risk_level": "HIGH" if days_elapsed > 7 else "MEDIUM",
                    "cascade_type": "Presumptive",
                    "has_hiv": p["hiv_dm"],
                    "has_dbt": p["dbt"],
                    "has_contact": p["contact_tracing"],
                    "has_udst": False,
                    "has_diff_tb": p.get("differentiated_tb", False),
                    "has_outcome": p["outcome"]
                })
                
    # Bulk enrich alert_list with patient_name and phone for 1-Tap dialing by Field Officers
    alert_pids = [str(a["id"]).strip() for a in alert_list if a.get("id")]
    if alert_pids:
        demographics_map = {}
        try:
            v_sql = "SELECT patient_id, patient_name, phone FROM nikshay_verified_patients WHERE patient_id = ANY(%s);"
            v_rows = pg_execute_raw(v_sql, [alert_pids], fetch=True) or []
            for r in v_rows:
                pid = str(r.get("patient_id", "")).strip()
                if pid:
                    demographics_map[pid] = {
                        "name": r.get("patient_name") or "",
                        "phone": r.get("phone") or ""
                    }
            
            missing_pids = [p for p in alert_pids if not demographics_map.get(p, {}).get("name") or not demographics_map.get(p, {}).get("phone")]
            if missing_pids:
                g_sql = "SELECT patient_id, patient_name, phone FROM nikshay_sync_grace_records WHERE patient_id = ANY(%s);"
                g_rows = pg_execute_raw(g_sql, [missing_pids], fetch=True) or []
                for r in g_rows:
                    pid = str(r.get("patient_id", "")).strip()
                    if pid:
                        cur = demographics_map.setdefault(pid, {})
                        if not cur.get("name") and r.get("patient_name") and "Unregistered" not in r.get("patient_name"):
                            cur["name"] = r.get("patient_name")
                        if not cur.get("phone") and r.get("phone"):
                            cur["phone"] = r.get("phone")
        except Exception as demo_err:
            print(f"[Cascade Alerts Demographics Notice] {demo_err}")

        for a in alert_list:
            demo_info = demographics_map.get(str(a.get("id", "")).strip(), {})
            a["patient_name"] = demo_info.get("name") or ""
            a["phone"] = demo_info.get("phone") or ""

    risk_weight = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
    alert_list.sort(key=lambda x: (risk_weight.get(x["risk_level"], 0), x["days_elapsed"]), reverse=True)
    
    return {"summary": summary, "alerts": alert_list}

@router.get("/api/reports/cascade-alerts")
@router.get("/admin/cascade-alerts")
async def get_cascade_alerts(month: Optional[str] = None, district: Optional[str] = "All", fo_name: Optional[str] = None, districts: Optional[str] = None):
    try:
        if not month:
            month = datetime.now().strftime("%Y-%m")
            
        clean_d = canonicalize_district(district) if district else "All"
        clean_fo = fo_name.strip() if fo_name else "all"
        cache_key = f"cascade_alerts_{clean_d}_{month}_{clean_fo}_{districts or 'all'}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
            
        try:
            data = await asyncio.to_thread(compute_cascade_alerts, month, district, fo_name, districts)
            result = {"success": True, "data": data}
            cache.set(cache_key, result, ttl=1800)
            return result
        except Exception as fe:
            print(f"Cascade alerts query notice (quota/network): {fe}")
            empty_data = {"summary": {"urgent": 0, "attention": 0, "monitoring": 0, "total": 0}, "alerts": []}
            return {"success": True, "data": empty_data, "notice": "Offline/Quota fallback"}
    except Exception as e:
        empty_data = {"summary": {"urgent": 0, "attention": 0, "monitoring": 0, "total": 0}, "alerts": []}
        return {"success": True, "data": empty_data, "notice": "Offline/Quota fallback"}

@router.get("/admin/export-cascade-alerts")
async def export_cascade_alerts(month: Optional[str] = None, district: Optional[str] = "All", districts: Optional[str] = None, admin: dict = Depends(get_current_admin)):
    try:
        if not month:
            month = datetime.now().strftime("%Y-%m")
            
        data = await asyncio.to_thread(compute_cascade_alerts, month, district, None, districts)
        alerts = data.get("alerts", [])
        
        rows = []
        for idx, a in enumerate(alerts):
            rows.append({
                "S.No": idx + 1,
                "Patient ID": a["id"],
                "District": a["district"],
                "Field Officer": a["fo_name"],
                "Notification Date": a["notified_date"],
                "Days Elapsed": a["days_elapsed"],
                "Risk Level": a["risk_level"],
                "Missing Interventions": " | ".join(a["missing_actions"]),
                "HIV/DM Status": "Completed" if a.get("has_hiv") else "PENDING",
                "DBT Status": "Completed" if a.get("has_dbt") else "PENDING",
                "UDST Status": "Completed" if a.get("has_udst") else "PENDING",
                "Contact Tracing": "Completed" if a.get("has_contact") else "PENDING",
                "Diff TB Status": "Completed" if a.get("has_diff_tb") else "PENDING"
            })
        cascade_cols = [
            "S.No", "Patient ID", "District", "Field Officer", "Notification Date",
            "Days Elapsed", "Risk Level", "Missing Interventions", "HIV/DM Status",
            "DBT Status", "UDST Status", "Contact Tracing", "Diff TB Status",
        ]
        excel_bytes = rows_to_styled_excel_bytes(
            rows,
            columns=cascade_cols,
            sheet_name=f"Cascade Alerts ({district})",
            header_fill_color="B91C1C",
            creator="Saurav Kumar",
            footer_text="Generated on DFY MIS by Saurav Kumar • State Health Monitoring Cell",
        )
        output = io.BytesIO(excel_bytes)
        filename = f"DFY_Cascade_Dropout_Alerts_{district}_{month}.xlsx"
        return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename={filename}"})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



class PacingSettingsReq(BaseModel):
    month: str  # YYYY-MM
    district: str = "all"  # "all" or canonical district
    declared_holidays: int = 1


@router.get("/admin/pacing/settings")
async def get_pacing_settings(
    month: Optional[str] = Query(default=None),
    district: Optional[str] = Query(default=None),
    admin: dict = Depends(get_current_admin)
):
    try:
        clean_month = month.strip() if month else get_ist_now().strftime("%Y-%m")
        if not re.match(r'^\d{4}-\d{2}$', clean_month):
            raise HTTPException(status_code=400, detail="Invalid month format (YYYY-MM required)")

        clean_dist = None
        if district and district.strip().lower() != "all":
            clean_dist = canonicalize_district(district.strip())

        cache_key = f"pacing_settings_{clean_month}_{clean_dist or 'all'}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        # Resolution logic:
        # 1. If district is provided and canonical district != "all":
        # Check PostgreSQL pacing_settings record f"{clean_month}_{clean_dist}".
        if clean_dist:
            doc = pg_fetch_one("pacing_settings", filters={"id": f"{clean_month}_{clean_dist}"})
            if doc:
                res = {
                    "success": True,
                    "month": clean_month,
                    "district": clean_dist,
                    "declared_holidays": doc.get("declared_holidays", 1),
                    "is_override": True
                }
                cache.set(cache_key, res, ttl=1800)
                return res

        # 2. Check state default document f"{clean_month}".
        state_doc = pg_fetch_one("pacing_settings", filters={"id": clean_month})
        if state_doc:
            res = {
                "success": True,
                "month": clean_month,
                "district": "all",
                "declared_holidays": state_doc.get("declared_holidays", 1),
                "is_override": False
            }
            cache.set(cache_key, res, ttl=1800)
            return res

        # 3. Fallback: return default
        res = {
            "success": True,
            "month": clean_month,
            "district": clean_dist or "all",
            "declared_holidays": 1,
            "is_override": False
        }
        cache.set(cache_key, res, ttl=1800)
        return res
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/admin/pacing/settings")
async def update_pacing_settings(
    req: PacingSettingsReq,
    admin: dict = Depends(get_current_admin)
):
    try:
        clean_month = req.month.strip() if req.month else ""
        if not clean_month or not re.match(r'^\d{4}-\d{2}$', clean_month):
            raise HTTPException(status_code=400, detail="Invalid month format (YYYY-MM required)")

        clamped_holidays = max(0, min(15, int(req.declared_holidays)))

        clean_dist = "all"
        if req.district and req.district.strip().lower() != "all":
            clean_dist = canonicalize_district(req.district.strip())

        admin_role = admin.get("role", "SUB_ADMIN")
        if admin_role == "SUB_ADMIN":
            if clean_dist == "all":
                raise HTTPException(status_code=403, detail="Sub-Admins cannot modify statewide default holidays.")
            allowed = admin.get("allowed_districts", []) or admin.get("districts", [])
            allowed_c = [canonicalize_district(d).lower() for d in allowed if d]
            if "All" not in allowed and "all" not in allowed_c and clean_dist.lower() not in allowed_c and clean_dist not in allowed:
                raise HTTPException(status_code=403, detail=f"Permission denied for district: {clean_dist}")

        doc_id = clean_month if clean_dist == "all" else f"{clean_month}_{clean_dist}"

        actor_name = admin.get("name") or admin.get("username") or "Admin"
        actor_id = admin.get("user_id") or admin.get("username") or "admin"
        actor_role = admin.get("role", "SUPER_ADMIN")
        updated_at = get_ist_now().strftime("%Y-%m-%d %H:%M:%S")

        doc_data = {
            "id": doc_id,
            "month": clean_month,
            "district": clean_dist,
            "declared_holidays": clamped_holidays,
            "updated_by": actor_name,
            "updated_at": updated_at
        }

        pacing_saved = pg_upsert_row("pacing_settings", doc_data, conflict_columns=["id"])
        if not pacing_saved:
            logger.error(f"[update_pacing_settings] pg_upsert_row failed for doc_id={doc_id}")
            raise HTTPException(status_code=500, detail="Failed to save pacing settings. Please try again.")


        # Cache eviction
        cache.delete(f"pacing_settings_{clean_month}_{clean_dist}")
        cache.delete(f"pacing_settings_{clean_month}_all")
        if clean_dist == "all":
            cache.delete_prefix(f"pacing_settings_{clean_month}")
            cache.delete_prefix("profile_")
        else:
            clean_dist_tag = clean_dist.replace(" ", "_").lower()
            cache.delete_prefix(f"profile_{clean_dist_tag}_")

        # Log admin activity
        await log_admin_activity(
            action_type="PACING_SETTINGS_UPDATED",
            details=f"Updated declared holidays for {clean_dist} ({clean_month}) to {clamped_holidays}",
            user_name=actor_name,
            user_id=actor_id,
            role=actor_role,
            district=clean_dist,
            diff={
                "month": clean_month,
                "district": clean_dist,
                "declared_holidays": clamped_holidays
            }
        )

        return {
            "success": True,
            "message": "Pacing settings saved successfully.",
            "declared_holidays": clamped_holidays
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _parse_utc_timestamp(raw_ts: Any) -> Optional[datetime]:
    """Parses ISO/PostgreSQL timestamps safely into UTC-aware datetime for comparison."""
    if isinstance(raw_ts, str):
        # Recover '+' lost when URL query parameters aren't percent-encoded (e.g. 'T10:00:00 00:00')
        raw_ts = re.sub(r'(\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+(\d{2}:\d{2})$', r'\1+\2', raw_ts.strip())
    dt = parse_to_ist_datetime(raw_ts)
    if dt is None:
        return None
    return dt.astimezone(timezone.utc)


def compute_fo_3m_cohort_sync(
    district: str,
    fo_name: str,
    months: int = 3,
    since: Optional[str] = None,
    known_months: Optional[str] = None,
    known_kpi_count: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Computes 3-month cohort compliance (HIV/DM, UDST, DBT, Contact Tracing against 75% goal)
    combining DFY Daily Field Reports and Nikshay Reconciled Patients.
    Supports incremental '+1' delta sync via `since` timestamp cursor.
    """
    clean_wp = canonicalize_district(district)
    clean_fo = re.sub(r'[^a-zA-Z0-9]', '', str(fo_name or "")).lower()
    raw_fo = (fo_name or "").strip()

    now_ist = get_ist_now()
    cur_op_month = get_active_operational_month(now_ist)
    target_months: List[str] = [cur_op_month]
    m_cursor = cur_op_month
    for _ in range(max(0, months - 1)):
        m_cursor = get_previous_month(m_cursor)
        target_months.append(m_cursor)

    target_months_set = set(target_months)
    oldest_start, _ = get_month_date_range(target_months[-1])
    _, cur_end = get_month_date_range(target_months[0])
    today_str = now_ist.date().strftime("%Y-%m-%d")
    latest_end = max(cur_end, today_str)
    server_synced_at = datetime.now(timezone.utc).isoformat()

    resolved_staff_id, _ = resolve_staff_and_district_ids(
        fo_name=raw_fo,
        district=clean_wp
    )

    dist_param = list({str(clean_wp).lower(), str(clean_wp), str(district or "").strip().lower()})
    fo_variants = {raw_fo.lower(), clean_fo}
    if "ashwani" in clean_fo:
        fo_variants.update(["ashwani kumar", "ashwanikumar", "ashwani kr keshri", "ashwanikrkeshri"])
    if "vinay" in clean_fo:
        fo_variants.update(["vinay prakash", "vinay kumar", "vinay kumar lt", "vinayprakash", "vinaykumar", "vinaykumarlt"])
    fo_param = list(fo_variants)

    cat_to_flag = {
        "notification_ids": "notification",
        "notifications": "notification",
        "hiv_dm_ids": "hiv",
        "hiv_dm": "hiv",
        "sample_tested_ids": "udst",
        "tests": "udst",
        "dbt_ids": "dbt",
        "dbt": "dbt",
        "contact_tracing_ids": "ct",
        "contact_tracing": "ct",
    }
    tracked_categories = [
        "notification_ids",
        "hiv_dm_ids",
        "sample_tested_ids",
        "dbt_ids",
        "contact_tracing_ids",
    ]

    # 1. Fetch reports in 3-month window for this FO
    rep_rows: List[Dict[str, Any]] = []
    try:
        rep_sql = """
            SELECT id, date_of_reporting,
                   COALESCE(last_edited_at, created_at) AS sync_ts
            FROM daily_field_reports
            WHERE (
                (staff_id = %s AND %s IS NOT NULL)
                OR (
                    (LOWER(TRIM(working_place)) = ANY(%s) OR district_id::text = ANY(%s))
                    AND (
                        LOWER(TRIM(fo_name)) = ANY(%s)
                        OR REGEXP_REPLACE(LOWER(COALESCE(fo_name, '')), '[^a-z0-9]', '', 'g') = ANY(%s)
                    )
                )
            )
            AND date_of_reporting >= %s::date
            AND date_of_reporting <= %s::date
            ORDER BY date_of_reporting ASC
        """
        rep_rows = pg_execute_raw(
            rep_sql,
            [resolved_staff_id, resolved_staff_id, dist_param, dist_param, fo_param, fo_param, oldest_start, latest_end],
            fetch=True
        ) or []
    except Exception as e:
        logger.debug(f"[cohort-compliance-sync] PG report fetch notice: {e}")
        rep_rows = []

    since_dt = _parse_utc_timestamp(since) if since else None
    report_ts_by_id: Dict[Any, Optional[datetime]] = {}
    report_date_by_id: Dict[Any, str] = {}
    changed_report_ids: Set[Any] = set()

    for r in rep_rows:
        rid = r.get("id")
        r_date = str(r.get("date_of_reporting") or "")[:10]
        r_ts = _parse_utc_timestamp(r.get("sync_ts"))
        report_ts_by_id[rid] = r_ts
        report_date_by_id[rid] = r_date
        if since_dt and r_ts and r_ts > since_dt:
            changed_report_ids.add(rid)

    # 2. Fetch child KPI entries (primary source of truth)
    kpi_rows: List[Dict[str, Any]] = []
    if rep_rows:
        rep_ids = [r["id"] for r in rep_rows if r.get("id") is not None]
        if rep_ids:
            try:
                kpi_rows = pg_execute_raw(
                    """
                    SELECT report_id, category::text AS category, patient_id
                    FROM report_kpi_entries
                    WHERE report_id = ANY(%s) AND category::text = ANY(%s)
                    """,
                    [rep_ids, tracked_categories],
                    fetch=True
                ) or []
            except Exception as kpi_err:
                logger.debug(f"[cohort-compliance-sync] KPI entries fetch notice: {kpi_err}")

    # Fallback to mock active_db if PG returned nothing (unit tests / offline mock store)
    if not rep_rows and not kpi_rows:
        active_db = get_active_db()
        if active_db and hasattr(active_db, "collection"):
            try:
                docs = active_db.collection("daily_field_reports").stream()
                for doc in docs:
                    d = doc.to_dict() if hasattr(doc, "to_dict") else (doc if isinstance(doc, dict) else {})
                    d_dist = canonicalize_district(d.get("working_place", ""))
                    d_fo = re.sub(r'[^a-zA-Z0-9]', '', str(d.get("fo_name") or "")).lower()
                    d_date = str(d.get("date_of_reporting") or "")[:10]
                    if d_dist.lower() != clean_wp.lower() or d_fo != clean_fo:
                        continue
                    if not d_date or d_date < oldest_start or d_date > latest_end:
                        continue
                    rid = d.get("id") or f"{d_date}_{d_fo}"
                    r_ts = _parse_utc_timestamp(d.get("last_edited_at") or d.get("created_at") or d.get("timestamp_completed"))
                    report_date_by_id[rid] = d_date
                    report_ts_by_id[rid] = r_ts
                    if since_dt and r_ts and r_ts > since_dt:
                        changed_report_ids.add(rid)
                    for cat_key in tracked_categories:
                        pids = d.get(cat_key) or []
                        if isinstance(pids, list):
                            for pid in pids:
                                pid_clean = str(pid).strip().split(".")[0]
                                if len(pid_clean) >= 5:
                                    kpi_rows.append({"report_id": rid, "category": cat_key, "patient_id": pid_clean})
            except Exception as mock_err:
                logger.debug(f"[cohort-compliance-sync] mock fallback notice: {mock_err}")

    total_kpi_count = len(kpi_rows)
    changed_pids: Set[str] = set()

    # Pass 1: Identify 3-month Notified Cohort Patients
    cohort_patients: Dict[str, Dict[str, Any]] = {}
    for kr in kpi_rows:
        cat = str(kr.get("category") or "").strip()
        if cat_to_flag.get(cat) != "notification":
            continue
        pid = str(kr.get("patient_id") or "").strip().split(".")[0]
        if len(pid) < 5:
            continue
        rid = kr.get("report_id")
        r_date = report_date_by_id.get(rid, "")
        r_month = r_date[:7] if len(r_date) >= 7 else ""
        if r_month not in target_months_set:
            continue
        if pid not in cohort_patients:
            cohort_patients[pid] = {
                "id": pid,
                "month": r_month,
                "date": r_date,
                "name": "",
                "phone": "",
                "hiv": False,
                "udst": False,
                "dbt": False,
                "ct": False,
            }
        elif r_date and (not cohort_patients[pid]["date"] or r_date < cohort_patients[pid]["date"]):
            cohort_patients[pid]["date"] = r_date
            cohort_patients[pid]["month"] = r_month
        if rid in changed_report_ids:
            changed_pids.add(pid)

    # Pass 2: Mark all 4 indicators done from DFY MIS entries (including cross-month completions)
    for kr in kpi_rows:
        cat = str(kr.get("category") or "").strip()
        flag = cat_to_flag.get(cat)
        if not flag or flag == "notification":
            continue
        pid = str(kr.get("patient_id") or "").strip().split(".")[0]
        if pid in cohort_patients:
            cohort_patients[pid][flag] = True
            if kr.get("report_id") in changed_report_ids:
                changed_pids.add(pid)

    # Pass 3: Combine with Nikshay Reconciled Portal Data + Demographics
    all_cohort_pids = list(cohort_patients.keys())
    if all_cohort_pids:
        try:
            nik_rows = pg_execute_raw(
                """
                SELECT patient_id, patient_name, phone,
                       hiv_tested, dm_tested, bank_validated,
                       udst_done, contact_tracing_done,
                       last_reconciled_at
                FROM nikshay_verified_patients
                WHERE patient_id = ANY(%s)
                """,
                [all_cohort_pids],
                fetch=True
            ) or []
            for nr in nik_rows:
                pid = str(nr.get("patient_id") or "").strip()
                if pid not in cohort_patients:
                    continue
                pt = cohort_patients[pid]
                if nr.get("patient_name") and not pt["name"]:
                    pt["name"] = str(nr["patient_name"]).strip()
                if nr.get("phone") and not pt["phone"]:
                    pt["phone"] = str(nr["phone"]).strip()
                if nr.get("hiv_tested") or nr.get("dm_tested"):
                    pt["hiv"] = True
                if nr.get("udst_done"):
                    pt["udst"] = True
                if nr.get("bank_validated"):
                    pt["dbt"] = True
                if nr.get("contact_tracing_done"):
                    pt["ct"] = True
                nik_ts = _parse_utc_timestamp(nr.get("last_reconciled_at"))
                if since_dt and nik_ts and nik_ts > since_dt:
                    changed_pids.add(pid)

            # Fallback demographics from grace table if name/phone still empty
            missing_demo_pids = [p for p, pt in cohort_patients.items() if not pt["name"] or not pt["phone"]]
            if missing_demo_pids:
                grace_rows = pg_execute_raw(
                    "SELECT patient_id, patient_name, phone FROM nikshay_sync_grace_records WHERE patient_id = ANY(%s)",
                    [missing_demo_pids],
                    fetch=True
                ) or []
                for gr in grace_rows:
                    pid = str(gr.get("patient_id") or "").strip()
                    if pid in cohort_patients:
                        pt = cohort_patients[pid]
                        if not pt["name"] and gr.get("patient_name") and "Unregistered" not in str(gr["patient_name"]):
                            pt["name"] = str(gr["patient_name"]).strip()
                        if not pt["phone"] and gr.get("phone"):
                            pt["phone"] = str(gr["phone"]).strip()
        except Exception as nik_err:
            logger.debug(f"[cohort-compliance-sync] Nikshay enrichment notice: {nik_err}")

    # 4. Determine Sync Mode: NO_CHANGE vs DELTA vs FULL
    client_months = [m.strip() for m in (known_months or "").split(",") if m.strip()]
    months_match = client_months == target_months
    no_deletion = known_kpi_count is None or total_kpi_count >= known_kpi_count

    if since_dt and months_match and no_deletion:
        if not changed_pids:
            return {
                "success": True,
                "mode": "NO_CHANGE",
                "months": target_months,
                "server_kpi_count": total_kpi_count,
                "server_synced_at": server_synced_at,
            }
        return {
            "success": True,
            "mode": "DELTA",
            "months": target_months,
            "updated_patients": [cohort_patients[pid] for pid in changed_pids if pid in cohort_patients],
            "server_kpi_count": total_kpi_count,
            "server_synced_at": server_synced_at,
        }

    # Mode FULL: Group patients cleanly by operational month
    grouped_months: Dict[str, Dict[str, Any]] = {m: {"patients": {}} for m in target_months}
    for pid, pt in cohort_patients.items():
        m = pt["month"]
        if m in grouped_months:
            grouped_months[m]["patients"][pid] = {
                "date": pt["date"],
                "name": pt["name"],
                "phone": pt["phone"],
                "hiv": pt["hiv"],
                "udst": pt["udst"],
                "dbt": pt["dbt"],
                "ct": pt["ct"],
            }

    return {
        "success": True,
        "mode": "FULL",
        "months": target_months,
        "months_data": grouped_months,
        "server_kpi_count": total_kpi_count,
        "server_synced_at": server_synced_at,
    }


@router.get("/api/fo/cohort-compliance-sync")
async def get_fo_cohort_compliance_sync(
    district: str = Query(..., description="Field Officer district"),
    fo_name: str = Query(..., description="Field Officer full name"),
    pin: Optional[str] = Query(None, description="Officer 4-digit PIN"),
    months: int = Query(3, ge=1, le=6, description="Rolling month window (default 3)"),
    since: Optional[str] = Query(None, description="ISO timestamp cursor from previous sync"),
    known_months: Optional[str] = Query(None, description="Comma-separated YYYY-MM months cached on device"),
    known_kpi_count: Optional[int] = Query(None, description="Cached KPI entry count for deletion check"),
    authorization: Optional[str] = Header(None),
):
    """
    Returns last 3 months of Field Officer notification cohort compliance
    for the 4 mandatory 75% indicators (HIV/DM, UDST, DBT, Contact Tracing),
    combining DFY MIS entries and Nikshay Portal verified records.
    Supports incremental '+1' delta updates using the `since` cursor.
    """
    from backend.routers.travel_allowance import authenticate_fo_or_admin

    authenticate_fo_or_admin(
        district=district,
        fo_name=fo_name,
        pin=pin,
        authorization=authorization,
    )

    try:
        return await asyncio.to_thread(
            compute_fo_3m_cohort_sync,
            district=district,
            fo_name=fo_name,
            months=months,
            since=since,
            known_months=known_months,
            known_kpi_count=known_kpi_count,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[cohort-compliance-sync] Unexpected error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to sync 3-month cohort compliance.")


def _summarize_patient_cohort_bucket(patients_dict: Dict[str, Dict[str, Any]], include_pending: bool = True) -> Dict[str, Any]:
    """Computes exact 75% cohort compliance metrics for a dict of notified patients."""
    total_notified = len(patients_dict)
    target_75 = math.ceil(total_notified * 0.75) if total_notified > 0 else 0

    counts = {"hiv": 0, "udst": 0, "dbt": 0, "ct": 0}
    pending_by_ind: Dict[str, List[Dict[str, Any]]] = {"hiv": [], "udst": [], "dbt": [], "ct": []}

    for pid, pt in patients_dict.items():
        for fk in ("hiv", "udst", "dbt", "ct"):
            if pt.get(fk):
                counts[fk] += 1
            elif include_pending:
                pending_by_ind[fk].append({
                    "id": pid,
                    "name": pt.get("name", ""),
                    "phone": pt.get("phone", ""),
                    "date": pt.get("date", ""),
                })

    indicators: Dict[str, Dict[str, Any]] = {}
    achieved_count = 0
    for fk in ("hiv", "udst", "dbt", "ct"):
        done = counts[fk]
        pct = round((done / total_notified) * 100) if total_notified > 0 else 0
        achieved = total_notified > 0 and pct >= 75
        needed = max(0, target_75 - done) if total_notified > 0 else 0
        if achieved:
            achieved_count += 1
        indicators[fk] = {
            "done": done,
            "total": total_notified,
            "pct": pct,
            "target_75": target_75,
            "needed_for_75": needed,
            "achieved": achieved,
        }

    out: Dict[str, Any] = {
        "total_notified": total_notified,
        "target_75": target_75,
        "achieved_count": achieved_count,
        "indicators": indicators,
    }
    if include_pending:
        for fk in ("hiv", "udst", "dbt", "ct"):
            pending_by_ind[fk].sort(key=lambda r: (r.get("date") or "", r.get("id") or ""))
        out["pending_by_indicator"] = pending_by_ind
    return out


def compute_admin_3m_cohort_summary(
    district: Optional[str] = None,
    allowed_districts: Optional[List[str]] = None,
    months: int = 3,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    Aggregates 3-month rolling 75% cohort compliance (DFY MIS OR Nikshay Portal combined)
    across districts and individual Field Officers for the Admin Dashboard.
    Enforces strict district scoping when `allowed_districts` is provided (Sub-Admin RBAC).
    """
    allowed_canon: Optional[List[str]] = None
    if allowed_districts is not None:
        cleaned_allowed = [canonicalize_district(d) for d in allowed_districts if d and str(d).strip().lower() != "all"]
        allowed_canon = sorted(set(cleaned_allowed))

    clean_req_dist: Optional[str] = None
    if district and str(district).strip() and str(district).strip().lower() != "all":
        clean_req_dist = canonicalize_district(district)
        if allowed_canon is not None and clean_req_dist not in allowed_canon:
            raise HTTPException(status_code=403, detail="Cross-district access denied for Sub-Admin.")

    now_ist = get_ist_now()
    cur_op_month = get_active_operational_month(now_ist)
    target_months: List[str] = [cur_op_month]
    m_cursor = cur_op_month
    for _ in range(max(0, months - 1)):
        m_cursor = get_previous_month(m_cursor)
        target_months.append(m_cursor)
    target_months_set = set(target_months)

    scope_tag = clean_req_dist or ("sub_" + "_".join(allowed_canon) if allowed_canon else "all")
    cache_key = f"admin_cohort_3m_{scope_tag}_{cur_op_month}_{months}".lower().replace(" ", "_")
    if not force_refresh:
        cached = cache.get(cache_key)
        if cached:
            return cached

    oldest_start, _ = get_month_date_range(target_months[-1])
    _, cur_end = get_month_date_range(target_months[0])
    latest_end = max(cur_end, now_ist.date().strftime("%Y-%m-%d"))

    scoped_dist_list: Optional[List[str]] = None
    if clean_req_dist:
        scoped_dist_list = [clean_req_dist.lower(), clean_req_dist]
    elif allowed_canon is not None:
        if not allowed_canon:
            empty_summary = {m: _summarize_patient_cohort_bucket({}, include_pending=False) for m in target_months}
            return {
                "success": True,
                "months": target_months,
                "summary_by_month": empty_summary,
                "districts": [],
                "officers": [],
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }
        scoped_dist_list = list({d.lower() for d in allowed_canon} | set(allowed_canon))

    tracked_categories = [
        "notification_ids",
        "hiv_dm_ids",
        "sample_tested_ids",
        "dbt_ids",
        "contact_tracing_ids",
    ]
    cat_to_flag = {
        "notification_ids": "notification",
        "notifications": "notification",
        "hiv_dm_ids": "hiv",
        "hiv_dm": "hiv",
        "sample_tested_ids": "udst",
        "tests": "udst",
        "dbt_ids": "dbt",
        "dbt": "dbt",
        "contact_tracing_ids": "ct",
        "contact_tracing": "ct",
    }

    # 1. Batch fetch daily_field_reports inside 3-month window
    rep_rows: List[Dict[str, Any]] = []
    try:
        if scoped_dist_list:
            rep_sql = """
                SELECT id, working_place, fo_name, date_of_reporting
                FROM daily_field_reports
                WHERE LOWER(TRIM(working_place)) = ANY(%s)
                  AND date_of_reporting >= %s::date
                  AND date_of_reporting <= %s::date
                ORDER BY date_of_reporting ASC
            """
            rep_rows = pg_execute_raw(rep_sql, [scoped_dist_list, oldest_start, latest_end], fetch=True) or []
        else:
            rep_sql = """
                SELECT id, working_place, fo_name, date_of_reporting
                FROM daily_field_reports
                WHERE date_of_reporting >= %s::date
                  AND date_of_reporting <= %s::date
                ORDER BY date_of_reporting ASC
            """
            rep_rows = pg_execute_raw(rep_sql, [oldest_start, latest_end], fetch=True) or []
    except Exception as e:
        logger.debug(f"[admin-cohort-3m] PG report fetch notice: {e}")
        rep_rows = []

    report_meta: Dict[Any, Tuple[str, str, str, str]] = {}  # rid -> (canon_dist, display_fo, canon_fo, date_str)
    for r in rep_rows:
        rid = r.get("id")
        if rid is None:
            continue
        r_dist = canonicalize_district(r.get("working_place") or "")
        if not r_dist:
            continue
        if clean_req_dist and r_dist != clean_req_dist:
            continue
        if allowed_canon is not None and r_dist not in allowed_canon:
            continue
        raw_name = str(r.get("fo_name") or "").strip()
        if not raw_name:
            continue
        c_fo = canonicalize_fo_name(raw_name, r_dist) or re.sub(r'[^a-z0-9]', '', raw_name.lower())
        r_date = str(r.get("date_of_reporting") or "")[:10]
        report_meta[rid] = (r_dist, raw_name, c_fo, r_date)

    # 2. Batch fetch child KPI entries for scoped reports
    kpi_rows: List[Dict[str, Any]] = []
    if report_meta:
        try:
            kpi_rows = pg_execute_raw(
                """
                SELECT report_id, category::text AS category, patient_id
                FROM report_kpi_entries
                WHERE report_id = ANY(%s) AND category::text = ANY(%s)
                """,
                [list(report_meta.keys()), tracked_categories],
                fetch=True,
            ) or []
        except Exception as kpi_err:
            logger.debug(f"[admin-cohort-3m] KPI entries fetch notice: {kpi_err}")

    # Fallback to mock active_db if PG returned empty (unit tests / local mock store)
    if not rep_rows and not kpi_rows:
        active_db = get_active_db()
        if active_db and hasattr(active_db, "collection"):
            try:
                docs = active_db.collection("daily_field_reports").stream()
                for doc in docs:
                    d = doc.to_dict() if hasattr(doc, "to_dict") else (doc if isinstance(doc, dict) else {})
                    r_dist = canonicalize_district(d.get("working_place", ""))
                    if clean_req_dist and r_dist != clean_req_dist:
                        continue
                    if allowed_canon is not None and r_dist not in allowed_canon:
                        continue
                    r_date = str(d.get("date_of_reporting") or "")[:10]
                    if not r_date or r_date < oldest_start or r_date > latest_end:
                        continue
                    raw_name = str(d.get("fo_name") or "").strip()
                    if not raw_name:
                        continue
                    c_fo = canonicalize_fo_name(raw_name, r_dist) or re.sub(r'[^a-z0-9]', '', raw_name.lower())
                    rid = d.get("id") or f"{r_date}_{r_dist}_{c_fo}"
                    report_meta[rid] = (r_dist, raw_name, c_fo, r_date)
                    for cat_key in tracked_categories:
                        pids = d.get(cat_key) or []
                        if isinstance(pids, list):
                            for pid in pids:
                                pid_clean = str(pid).strip().split(".")[0]
                                if len(pid_clean) >= 5:
                                    kpi_rows.append({"report_id": rid, "category": cat_key, "patient_id": pid_clean})
            except Exception as mock_err:
                logger.debug(f"[admin-cohort-3m] mock fallback notice: {mock_err}")

    # Group per-FO: (canon_dist, canon_fo) -> {"display_name": str, "patients": {pid: {...}}}
    fo_buckets: Dict[Tuple[str, str], Dict[str, Any]] = {}
    pid_to_fo_keys: Dict[str, List[Tuple[Tuple[str, str], str]]] = defaultdict(list)

    # Pass 1: Identify Notified Patients across the 3-month window
    for kr in kpi_rows:
        if cat_to_flag.get(str(kr.get("category") or "").strip()) != "notification":
            continue
        meta = report_meta.get(kr.get("report_id"))
        if not meta:
            continue
        r_dist, raw_name, c_fo, r_date = meta
        r_month = r_date[:7] if len(r_date) >= 7 else ""
        if r_month not in target_months_set:
            continue
        pid = str(kr.get("patient_id") or "").strip().split(".")[0]
        if len(pid) < 5:
            continue

        fo_key = (r_dist, c_fo)
        if fo_key not in fo_buckets:
            fo_buckets[fo_key] = {"district": r_dist, "fo_name": raw_name, "patients": {}}
        elif len(raw_name) > len(fo_buckets[fo_key]["fo_name"]):
            fo_buckets[fo_key]["fo_name"] = raw_name

        f_patients = fo_buckets[fo_key]["patients"]
        if pid not in f_patients:
            f_patients[pid] = {
                "month": r_month,
                "date": r_date,
                "name": "",
                "phone": "",
                "hiv": False,
                "udst": False,
                "dbt": False,
                "ct": False,
            }
            pid_to_fo_keys[pid].append((fo_key, r_month))
        elif r_date and (not f_patients[pid]["date"] or r_date < f_patients[pid]["date"]):
            f_patients[pid]["date"] = r_date
            f_patients[pid]["month"] = r_month

    # Pass 2: Mark all 4 indicators done from DFY MIS entries (including cross-month follow-ups)
    for kr in kpi_rows:
        flag = cat_to_flag.get(str(kr.get("category") or "").strip())
        if not flag or flag == "notification":
            continue
        meta = report_meta.get(kr.get("report_id"))
        if not meta:
            continue
        r_dist, _, c_fo, _ = meta
        pid = str(kr.get("patient_id") or "").strip().split(".")[0]
        fo_key = (r_dist, c_fo)
        bucket = fo_buckets.get(fo_key)
        if bucket and pid in bucket["patients"]:
            bucket["patients"][pid][flag] = True

    # Pass 3: Single batch Nikshay Portal enrichment + demographics
    all_pids = list(pid_to_fo_keys.keys())
    if all_pids:
        try:
            nik_rows = pg_execute_raw(
                """
                SELECT patient_id, patient_name, phone,
                       hiv_tested, dm_tested, bank_validated,
                       udst_done, contact_tracing_done
                FROM nikshay_verified_patients
                WHERE patient_id = ANY(%s)
                """,
                [all_pids],
                fetch=True,
            ) or []
            for nr in nik_rows:
                pid = str(nr.get("patient_id") or "").strip()
                if pid not in pid_to_fo_keys:
                    continue
                for fo_key, _ in pid_to_fo_keys[pid]:
                    pt = fo_buckets[fo_key]["patients"].get(pid)
                    if not pt:
                        continue
                    if nr.get("patient_name") and not pt["name"]:
                        pt["name"] = str(nr["patient_name"]).strip()
                    if nr.get("phone") and not pt["phone"]:
                        pt["phone"] = str(nr["phone"]).strip()
                    if nr.get("hiv_tested") or nr.get("dm_tested"):
                        pt["hiv"] = True
                    if nr.get("udst_done"):
                        pt["udst"] = True
                    if nr.get("bank_validated"):
                        pt["dbt"] = True
                    if nr.get("contact_tracing_done"):
                        pt["ct"] = True

            # Fallback demographics from grace records for remaining blank name/phone
            missing_demo = [
                pid for pid in all_pids
                if any(
                    not fo_buckets[fk]["patients"][pid].get("name") or not fo_buckets[fk]["patients"][pid].get("phone")
                    for fk, _ in pid_to_fo_keys[pid]
                )
            ]
            if missing_demo:
                grace_rows = pg_execute_raw(
                    "SELECT patient_id, patient_name, phone FROM nikshay_sync_grace_records WHERE patient_id = ANY(%s)",
                    [missing_demo],
                    fetch=True,
                ) or []
                for gr in grace_rows:
                    pid = str(gr.get("patient_id") or "").strip()
                    if pid not in pid_to_fo_keys:
                        continue
                    for fo_key, _ in pid_to_fo_keys[pid]:
                        pt = fo_buckets[fo_key]["patients"].get(pid)
                        if not pt:
                            continue
                        if gr.get("patient_name") and not pt["name"]:
                            pt["name"] = str(gr["patient_name"]).strip()
                        if gr.get("phone") and not pt["phone"]:
                            pt["phone"] = str(gr["phone"]).strip()
        except Exception as nik_err:
            logger.debug(f"[admin-cohort-3m] Nikshay batch enrichment notice: {nik_err}")

    # Pass 4: Build Summary (Scope-wide), District Matrix, and FO Rows
    scope_by_month: Dict[str, Dict[str, Dict[str, Any]]] = {m: {} for m in target_months}
    dist_by_month: Dict[str, Dict[str, Dict[str, Dict[str, Any]]]] = defaultdict(lambda: {m: {} for m in target_months})
    dist_fo_counts: Dict[str, int] = defaultdict(int)
    officers_out: List[Dict[str, Any]] = []

    for (_, _), info in fo_buckets.items():
        d_name = info["district"]
        fo_name = info["fo_name"]
        dist_fo_counts[d_name] += 1
        fo_months_summary: Dict[str, Any] = {}

        by_m: Dict[str, Dict[str, Dict[str, Any]]] = {m: {} for m in target_months}
        for pid, pt in info["patients"].items():
            m = pt["month"]
            if m in by_m:
                by_m[m][pid] = pt
                # Aggregate into district & scope buckets (unique per FO+PID key to match FO view sums)
                agg_key = f"{d_name}::{fo_name}::{pid}"
                dist_by_month[d_name][m][agg_key] = pt
                scope_by_month[m][agg_key] = pt

        for m in target_months:
            fo_months_summary[m] = _summarize_patient_cohort_bucket(by_m[m], include_pending=True)

        officers_out.append({
            "district": d_name,
            "fo_name": fo_name,
            "months": fo_months_summary,
        })

    officers_out.sort(key=lambda o: (o["district"], o["fo_name"]))

    districts_out: List[Dict[str, Any]] = []
    for d_name in sorted(dist_by_month.keys()):
        d_months_summary = {
            m: _summarize_patient_cohort_bucket(dist_by_month[d_name][m], include_pending=False)
            for m in target_months
        }
        districts_out.append({
            "district": d_name,
            "fo_count": dist_fo_counts[d_name],
            "months": d_months_summary,
        })

    summary_by_month = {
        m: _summarize_patient_cohort_bucket(scope_by_month[m], include_pending=False)
        for m in target_months
    }

    result = {
        "success": True,
        "months": target_months,
        "summary_by_month": summary_by_month,
        "districts": districts_out,
        "officers": officers_out,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    cache.set(cache_key, result, ttl=90)
    rep_rows.clear()
    kpi_rows.clear()
    report_meta.clear()
    fo_buckets.clear()
    pid_to_fo_keys.clear()
    scope_by_month.clear()
    dist_by_month.clear()
    release_process_memory()
    return result


@router.get("/api/admin/cohort-compliance-3m")
async def get_admin_cohort_compliance_3m(
    district: Optional[str] = Query(None, description="Optional district filter ('All' for all permitted districts)"),
    months: int = Query(3, ge=1, le=6, description="Rolling month window (default 3)"),
    force_refresh: bool = Query(False, description="Bypass short server TTL cache"),
    admin: dict = Depends(get_current_admin),
):
    """
    Returns last 3 months of 75% cohort compliance across Districts and Field Officers
    for Super Admin (all districts) and Sub-Admin (strictly assigned allowed_districts).
    """
    role = str(admin.get("role") or "").upper()
    allowed_districts: Optional[List[str]] = None
    if role == "SUB_ADMIN":
        raw_allowed = admin.get("allowed_districts") or admin.get("districts") or []
        if not any(str(d).strip().lower() == "all" for d in raw_allowed):
            allowed_districts = list(raw_allowed)

    try:
        return await asyncio.to_thread(
            compute_admin_3m_cohort_summary,
            district=district,
            allowed_districts=allowed_districts,
            months=months,
            force_refresh=force_refresh,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[admin-cohort-3m] Unexpected error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to compute 3-month admin cohort compliance.")


@router.get("/api/sync-version")
def sync_version_endpoint(
    month: Optional[str] = Query(None, description="Optional YYYY-MM filter"),
    district: Optional[str] = Query(None, description="Optional district filter"),
):
    """
    Ultra-lightweight (~80 byte) sync revision endpoint so Admin/FO dashboards
    skip heavy report/KPI fetches when no mutations happened since last sync.
    """
    return get_sync_version(month=month, district=district)







