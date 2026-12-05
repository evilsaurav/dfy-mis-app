import os
import sys
import gzip
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import main
from backend.core.cache import cache, ACTIVE_MONTHLY_CACHE_KEYS
from backend.core.helpers import get_ist_now
from backend.core import cloud_cache
from backend.core import realtime_sync


def test_backup_cron_midnight_and_skeleton_excluded():
    cron_yml = (ROOT_DIR / ".github" / "workflows" / "daily_backup_cron.yml").read_text(encoding="utf-8")
    assert "47 18 * * *" in cron_yml
    assert "workflow_dispatch" in cron_yml
    assert "?force=true" in cron_yml
    assert cron_yml.count("- cron:") == 1

    pg_cron_sql = (ROOT_DIR / "supabase" / "migrations" / "20261203_pg_cron_daily_backup.sql").read_text(encoding="utf-8")
    assert "27 18 * * *" in pg_cron_sql
    assert "30 18 * * *" in pg_cron_sql
    assert "vault.decrypted_secrets" in pg_cron_sql
    assert "dfy_backup_cron_secret" in pg_cron_sql

    from backend.routers.backup import BACKUP_TABLES
    assert "kpi_skeleton_cache" not in BACKUP_TABLES


def test_cloud_cache_compressed_encrypted_roundtrip_and_402_breaker(tmp_path):
    sample_payload = [
        {"id": "r1", "working_place": "Patna", "fo_name": "Test Officer", "_kpi_json": {"notification_id": ["10001"]}}
    ]
    with patch.object(cloud_cache, "_LOCAL_L2_DIR", tmp_path), \
         patch.object(cloud_cache, "_storage_blocked_until", 0.0), \
         patch.object(cloud_cache, "_bucket_verified", False), \
         patch.dict(os.environ, {"TEST_LIVE_STORAGE": "1", "SUPABASE_URL": "https://example.supabase.co"}):

        # Mock Supabase client raising HTTP 402 quota error on storage access
        mock_sb = MagicMock()
        mock_sb.storage.list_buckets.side_effect = RuntimeError("402 exceed_egress_quota Payment Required")
        with patch("backend.core.supabase.get_supabase_client", return_value=mock_sb):
            ok = cloud_cache.save_compressed_json("month_2026-07", sample_payload, upload_cloud=True)
            assert ok is True
            # 402 circuit breaker should now be active
            assert cloud_cache._is_storage_blocked() is True

        # Local compressed encrypted snapshot should still decode accurately
        decoded = cloud_cache.load_compressed_json("month_2026-07", try_cloud=False)
        assert decoded == sample_payload

        # Encrypted file on disk must not expose plaintext PII
        enc_file = tmp_path / "snapshots" / "month_2026-07.json.gz.enc"
        assert enc_file.exists()
        raw_disk = enc_file.read_bytes()
        assert b"Test Officer" not in raw_disk
        assert b"10001" not in raw_disk

        # Invalidating prefix removes matching snapshot
        cloud_cache.invalidate_local_snapshot("month_2026-07")
        assert not enc_file.exists()


def test_cascade_alerts_sql_cte_and_scoped_cache_key():
    from backend.routers.reports import compute_cascade_alerts

    mock_sql_rows = [
        {
            "_rt": "SUMMARY",
            "total_notified": 1,
            "hiv_pending": 1,
            "dbt_pending": 1,
            "contact_pending": 0,
            "udst_pending": 0,
            "diff_tb_pending": 0,
            "presumptive_untested": 0,
            "high_risk_count": 1,
            "pid": None,
            "working_place": None,
            "fo_name": None,
            "first_date": None,
            "notification": False,
            "hiv_dm": False,
            "dbt": False,
            "contact_tracing": False,
            "sample_tested": False,
            "presumptive": False,
            "outcome": False,
            "differentiated_tb": False,
        },
        {
            "_rt": "ALERT",
            "total_notified": 0,
            "hiv_pending": 0,
            "dbt_pending": 0,
            "contact_pending": 0,
            "udst_pending": 0,
            "diff_tb_pending": 0,
            "presumptive_untested": 0,
            "high_risk_count": 0,
            "patient_id": None,
            "pid": "987654",
            "notified_date": "2026-11-10",
            "first_date": "2026-11-10",
            "fo_name": "Amit Kumar",
            "working_place": "Gaya",
            "notification": True,
            "hiv_dm": False,
            "dbt": False,
            "contact_tracing": True,
            "sample_tested": True,
            "presumptive": False,
            "outcome": False,
            "differentiated_tb": True,
        },
    ]

    cache.clear()
    captured_queries = []

    def fake_pg_exec(sql, params=None, fetch=False):
        captured_queries.append((sql, params))
        if "patient_agg" in str(sql):
            return mock_sql_rows
        return []

    with patch("backend.routers.reports.pg_execute_raw", side_effect=fake_pg_exec), \
         patch("backend.routers.reports.get_active_db", return_value=MagicMock(spec=[])):
        res = compute_cascade_alerts(month="2026-11", district="Gaya", fo_name="Amit Kumar")

    assert any("GROUP BY pid" in q[0] and "BOOL_OR" in q[0] for q in captured_queries)
    assert res["summary"]["total_notified"] == 1
    assert res["summary"]["hiv_pending"] == 1
    assert res["summary"]["dbt_pending"] == 1
    assert len(res["alerts"]) == 1
    assert res["alerts"][0]["id"] == "987654"
    assert "HIV & DM Testing Missing" in res["alerts"][0]["missing_actions"]
    assert "DBT Bank Seeding Missing" in res["alerts"][0]["missing_actions"]


@pytest.mark.asyncio
async def test_today_attendance_uses_slim_sql_count():
    from backend.routers.attendance import get_today_attendance

    captured_sql = []

    def fake_pg_exec(sql, params=None, fetch=False):
        s = str(sql)
        captured_sql.append(s)
        if "FROM daily_field_reports" in s:
            return [
                {
                    "id": 101,
                    "working_place": "Gaya",
                    "district": "Gaya",
                    "fo_name": "Raju Kumar",
                    "submission_mode": "online",
                    "date_of_reporting": "2026-12-02",
                    "created_at": "2026-12-02T14:15:00+05:30",
                    "timestamp_completed": "2026-12-02T14:15:00+05:30",
                    "last_edited_at": None,
                    "morning_km": 12.5,
                    "evening_km": 14.0,
                    "photo_url": "",
                    "morning_km_photo_url": "",
                    "evening_km_photo_url": "",
                    "total_ids": 7,
                }
            ]
        return []

    cache.clear()
    with patch("backend.routers.attendance.pg_execute_raw", side_effect=fake_pg_exec), \
         patch("backend.routers.attendance.get_attendance_staff_roster", return_value=([{"district": "Gaya", "fo_name": "Raju Kumar", "designation": "FO"}], set())):
        out = await get_today_attendance(
            date="2026-12-02",
            force_refresh=True,
            admin={"username": "superadmin", "role": "SUPER_ADMIN", "allowed_districts": ["All"]},
        )

    assert out["date"] == "2026-12-02"
    assert any("total_ids" in q for q in captured_sql)
    # Must never select unused visited_names child table or raw patient_id arrays
    assert not any("report_visited_names" in q for q in captured_sql)
    assert out["submitted_count"] == 1
    assert out["submitted_fos"][0]["total_ids"] == 7


@pytest.mark.asyncio
async def test_master_ledger_pins_active_month_and_preserves_notif_reg_on_submit():
    from backend.core.master_ledger import record_report_mutation

    # 1. Verify current operational month stays pinned when LRU > 2
    ACTIVE_MONTHLY_CACHE_KEYS.clear()
    cache.clear()
    cur_m = get_ist_now().strftime("%Y-%m")
    older_m1 = "2025-01"
    older_m2 = "2025-02"

    def make_doc(m_str):
        d = MagicMock()
        d.id = f"doc_{m_str}"
        d.to_dict.return_value = {"id": f"doc_{m_str}", "working_place": "Patna", "fo_name": "FO1", "date_of_reporting": f"{m_str}-10"}
        return d

    with patch.object(main, "db") as mock_db:
        mock_coll = MagicMock()
        mock_coll.where.return_value = mock_coll
        mock_coll.stream.side_effect = lambda: [make_doc("x")]
        mock_db.collection.return_value = mock_coll

        await main.get_raw_monthly_reports(cur_m)
        await main.get_raw_monthly_reports(older_m1)
        await main.get_raw_monthly_reports(older_m2)

    assert len(ACTIVE_MONTHLY_CACHE_KEYS) == 2
    assert f"shared_raw_month_{cur_m}" in ACTIVE_MONTHLY_CACHE_KEYS

    # 2. Verify record_report_mutation preserves notif_reg_ L2 file on submit, invalidates on delete
    invalidated_prefixes = []
    with patch("backend.core.master_ledger.invalidate_local_snapshot", side_effect=lambda p: invalidated_prefixes.append(p)):
        rev_before = realtime_sync.get_sync_version()["rev"]
        record_report_mutation(
            action="submit",
            district="Gaya",
            date="2026-12-02",
            doc_id="rep_123",
        )
        assert "month_2026-12" in invalidated_prefixes
        assert not any(p.startswith("notif_reg_") for p in invalidated_prefixes)
        assert realtime_sync.get_sync_version()["rev"] > rev_before

        invalidated_prefixes.clear()
        record_report_mutation(
            action="delete",
            district="Gaya",
            date="2026-12-02",
            doc_id="rep_123",
        )
        assert "notif_reg_gaya" in invalidated_prefixes


def test_realtime_sync_endpoint_and_echo_dedup():
    cache.clear()
    before = realtime_sync.get_sync_version(month="2026-12", district="Patna")["rev"]
    realtime_sync.bump_sync_version(district="Patna", month_prefix="2026-12", doc_id="echo_doc_1")

    # Own echo within window should be ignored by Realtime handler
    after_local = realtime_sync.get_sync_version()["rev"]
    realtime_sync._handle_realtime_change({
        "table": "daily_field_reports",
        "record": {"id": "echo_doc_1", "working_place": "Patna", "date_of_reporting": "2026-12-02"},
    })
    assert realtime_sync.get_sync_version()["rev"] == after_local

    # External mutation (different id) should invalidate cache & bump rev
    cache.set("shared_raw_month_2026-12", [{"id": "stale"}], ttl=600)
    realtime_sync._handle_realtime_change({
        "table": "daily_field_reports",
        "record": {"id": "external_doc_2", "working_place": "Patna", "date_of_reporting": "2026-12-02"},
    })
    assert realtime_sync.get_sync_version()["rev"] > after_local
    assert cache.get("shared_raw_month_2026-12") is None

    # Endpoint check
    client = TestClient(main.app)
    resp = client.get("/api/sync-version?month=2026-12&district=Patna")
    assert resp.status_code == 200
    data = resp.json()
    assert data["rev"] >= after_local
    assert "month_rev" in data
    assert "district_rev" in data
    assert len(resp.content) < 256

    with patch.dict(os.environ, {"SUPABASE_SERVICE_ROLE_KEY": "", "SUPABASE_KEY": "", "SUPABASE_SERVICE_KEY": "render_key_ok"}):
        assert realtime_sync._get_supabase_key() == "render_key_ok"


def test_backup_edge_function_path_and_fallback():
    from backend.routers.backup import _try_create_backup_via_edge_function

    # Unconfigured env returns None cleanly
    with patch.dict(os.environ, {"BACKUP_EDGE_FUNCTION_URL": "", "BACKUP_CRON_SECRET": ""}):
        assert _try_create_backup_via_edge_function() is None

    # Mock valid GZip response from Edge Function
    sample_gz = gzip.compress(b'{"metadata": {}, "tables": {}}')
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = sample_gz
    mock_resp.headers = {
        "X-Backup-Meta": json.dumps({
            "filename": "backup_2026-12-02.json.gz",
            "backup_date": "2026-12-02",
            "total_records": 42,
            "uncompressed_kb": 1.2,
            "table_counts": {"districts": 38},
            "created_at": "2026-12-02 12:00:00 AM",
        })
    }

    with patch.dict(os.environ, {
        "BACKUP_EDGE_FUNCTION_URL": "https://example.supabase.co/functions/v1/backup-and-snapshot",
        "BACKUP_CRON_SECRET": "secret123",
    }), patch("httpx.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.post.return_value = mock_resp
        mock_client_cls.return_value.__enter__.return_value = mock_client

        out = _try_create_backup_via_edge_function("automated_daily")
        assert out is not None
        assert out["filename"] == "backup_2026-12-02.json.gz"
        assert out["total_records"] == 42
        assert os.path.exists(out["temp_path"])
        os.unlink(out["temp_path"])


def test_edge_function_fernet_webcrypto_matches_python_cloud_cache():
    """Verify WebCrypto Fernet encryption in supabase/functions/backup-and-snapshot/index.ts decodes in Python."""
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available in test environment")

    sample = [{"id": "edge_1", "working_place": "Patna", "fo_name": "Test FO"}]
    js_script = r"""
    const secret = process.env.BACKUP_CRON_SECRET || "dfy-mis-default-l2-cache-key-2026";
    const sample = JSON.parse(process.argv[1]);
    (async () => {
      const raw = new TextEncoder().encode(JSON.stringify(sample));
      const cs = new CompressionStream("gzip");
      const writer = cs.writable.getWriter();
      await writer.write(raw);
      await writer.close();
      const gz = new Uint8Array(await new Response(cs.readable).arrayBuffer());

      const keyDigest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(secret)));
      const signingKeyBytes = keyDigest.slice(0, 16);
      const encKeyBytes = keyDigest.slice(16, 32);
      const iv = crypto.getRandomValues(new Uint8Array(16));
      const aesKey = await crypto.subtle.importKey("raw", encKeyBytes, { name: "AES-CBC" }, false, ["encrypt"]);
      const ciphertext = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-CBC", iv }, aesKey, gz));
      const header = new Uint8Array(25);
      header[0] = 0x80;
      new DataView(header.buffer).setBigUint64(1, BigInt(Math.floor(Date.now() / 1000)), false);
      header.set(iv, 9);
      const body = new Uint8Array(header.length + ciphertext.length);
      body.set(header, 0);
      body.set(ciphertext, header.length);
      const hmacKey = await crypto.subtle.importKey("raw", signingKeyBytes, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
      const mac = new Uint8Array(await crypto.subtle.sign("HMAC", hmacKey, body));
      const tok = new Uint8Array(body.length + mac.length);
      tok.set(body, 0);
      tok.set(mac, body.length);
      const b64url = Buffer.from(tok).toString("base64").replace(/\+/g, "-").replace(/\//g, "_");
      process.stdout.write(b64url);
    })();
    """
    with patch.dict(os.environ, {"BACKUP_CRON_SECRET": "parity-secret-2026"}):
        proc = subprocess.run(
            [node_bin, "-e", js_script, json.dumps(sample)],
            capture_output=True,
            text=True,
            check=True,
        )
        decoded = cloud_cache._decode_json_blob(proc.stdout.encode("utf-8"))
        assert decoded == sample


def test_pg_query_table_serializes_date_decimal_and_uuid():
    from datetime import date, datetime
    from decimal import Decimal
    from uuid import UUID
    from backend.core.supabase import _serialize_pg_row

    uid = UUID("12345678-1234-5678-1234-567812345678")
    row = {
        "id": 12,
        "inactive_since": date(2026, 11, 15),
        "created_at": datetime(2026, 12, 1, 9, 30, 0),
        "total_km": Decimal("42.50"),
        "row_uuid": uid,
        "name": "Test FO",
    }
    serialized = _serialize_pg_row(row)
    assert serialized["inactive_since"] == "2026-11-15"
    assert isinstance(serialized["inactive_since"], str)
    assert serialized["created_at"] == "2026-12-01T09:30:00"
    assert serialized["total_km"] == 42.5
    assert isinstance(serialized["total_km"], float)
    assert serialized["row_uuid"] == "12345678-1234-5678-1234-567812345678"


@pytest.mark.asyncio
async def test_attendance_roster_handles_date_object_inactive_since():
    from datetime import date
    from backend.routers.attendance import get_attendance_staff_roster

    raw_staff = [
        {
            "id": 1,
            "district": "Gaya",
            "name": "Active Staff",
            "is_active": True,
            "status": "active",
            "inactive_since": None,
            "designation": "Field Officer",
        },
        {
            "id": 2,
            "district": "Gaya",
            "name": "Deactivated Staff",
            "is_active": False,
            "status": "inactive",
            "inactive_since": date(2026, 12, 1),
            "designation": "Field Officer",
        },
    ]

    cache.clear()
    with patch("backend.routers.attendance.get_cached_staff_directory_raw", return_value=raw_staff):
        roster, inactive_keys = await get_attendance_staff_roster("2026-12-03")
        names = [r["fo_name"] for r in roster]
        assert "Active Staff" in names
        assert "Deactivated Staff" not in names
        assert len(inactive_keys) > 0

        # Date prior to inactive_since still includes staff historically
        roster_before, _ = await get_attendance_staff_roster("2026-11-25")
        assert "Deactivated Staff" in [r["fo_name"] for r in roster_before]


def test_trigger_cron_same_day_idempotency_guard(tmp_path):
    client = TestClient(main.app)
    dummy_gz = tmp_path / "dummy.json.gz"
    dummy_gz.write_bytes(gzip.compress(b"{}"))

    mock_snap = {
        "filename": "backup_2026-12-03.json.gz",
        "temp_path": str(dummy_gz),
        "metadata": {"total_records": "1"},
        "total_records": 1,
        "size_kb": 0.1,
    }
    mock_provider = MagicMock()
    async def _noop(*args, **kwargs):
        return 0
    mock_provider.upload = MagicMock(side_effect=_noop)
    mock_provider.prune_older_than = MagicMock(side_effect=_noop)

    from contextlib import nullcontext
    with patch.dict(os.environ, {"BACKUP_CRON_SECRET": "test_cron_sec"}), \
         patch("backend.routers.backup.hold_advisory_lock", side_effect=lambda _: nullcontext()), \
         patch("backend.routers.backup._was_auto_backup_completed_today", return_value=True), \
         patch("backend.routers.backup._sync_create_database_snapshot") as mock_create:
        resp = client.post(
            "/admin/backup/trigger-cron",
            headers={"X-Backup-Cron-Secret": "test_cron_sec"},
            json={"source": "github_actions"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "SKIPPED_ALREADY_BACKED_UP_TODAY"
        mock_create.assert_not_called()

    dummy_gz.write_bytes(gzip.compress(b"{}"))
    with patch.dict(os.environ, {"BACKUP_CRON_SECRET": "test_cron_sec"}), \
         patch("backend.routers.backup.hold_advisory_lock", side_effect=lambda _: nullcontext()), \
         patch("backend.routers.backup._was_auto_backup_completed_today", return_value=True), \
         patch("backend.routers.backup._try_create_backup_via_edge_function", return_value=None), \
         patch("backend.routers.backup._sync_create_database_snapshot", return_value=dict(mock_snap)), \
         patch("backend.routers.backup.get_storage_provider", return_value=mock_provider), \
         patch("backend.routers.backup.log_admin_activity", side_effect=_noop):
        resp_forced = client.post(
            "/admin/backup/trigger-cron?force=true",
            headers={"X-Backup-Cron-Secret": "test_cron_sec"},
        )
        assert resp_forced.status_code == 200
        assert resp_forced.json()["status"] == "SUCCESS"


def test_simple_ttl_cache_lru_bounded_eviction():
    from backend.core.cache import SimpleTTLCache

    bounded = SimpleTTLCache(max_entries=16)
    for i in range(16):
        bounded.set(f"k_{i}", i, ttl=60)
    # Touch 'k_0' so 'k_1' becomes LRU
    assert bounded.get("k_0") == 0
    bounded.set("k_16", 16, ttl=60)

    assert len(bounded._cache) == 16
    assert bounded.get("k_1") is None
    assert bounded.get("k_0") == 0
    assert bounded.get("k_16") == 16


def test_rbac_audit_does_not_eagerly_import_pandas():
    import subprocess

    code = (
        "import sys; "
        "import backend.routers.rbac_audit; "
        "assert 'pandas' not in sys.modules, 'pandas loaded at import time'; "
        "print('LAZY_PANDAS_OK')"
    )
    res = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT_DIR), capture_output=True, text=True, check=True)
    assert "LAZY_PANDAS_OK" in res.stdout


def test_database_proxy_is_not_treated_as_mock_env():
    from backend.core import database, master_ledger

    assert hasattr(database.db, "_mock_return_value") is False
    assert hasattr(database.db, "_mock_name") is False
    with patch.object(master_ledger, "db", database.db):
        assert master_ledger._is_mock_db_env() is False
    with patch.object(main.db, "collection", MagicMock()):
        assert master_ledger._is_mock_db_env() is True
    with patch.object(master_ledger, "db", MagicMock()):
        assert master_ledger._is_mock_db_env() is True


def test_touch_monthly_lru_cache_evicts_dash_prefix():
    from backend.core import master_ledger

    cache.clear()
    ACTIVE_MONTHLY_CACHE_KEYS.clear()
    cur_m = get_ist_now().strftime("%Y-%m")
    cur_key = f"shared_raw_month_{cur_m}"

    cache.set(cur_key, [{"id": "1"}], ttl=600)
    cache.set(f"dash_{cur_m}_all_superadmin", {"records": []}, ttl=90)
    master_ledger._touch_monthly_lru_cache(cur_key, cur_op_m=cur_m)

    cache.set("shared_raw_month_2026-10", [{"id": "2"}], ttl=300)
    cache.set("dash_2026-10_all_superadmin", {"records": []}, ttl=90)
    master_ledger._touch_monthly_lru_cache("shared_raw_month_2026-10", cur_op_m=cur_m)

    cache.set("shared_raw_month_2026-09", [{"id": "3"}], ttl=300)
    master_ledger._touch_monthly_lru_cache("shared_raw_month_2026-09", cur_op_m=cur_m)

    assert len(ACTIVE_MONTHLY_CACHE_KEYS) == 2
    assert cur_key in ACTIVE_MONTHLY_CACHE_KEYS
    assert "shared_raw_month_2026-10" not in ACTIVE_MONTHLY_CACHE_KEYS
    assert cache.get("dash_2026-10_all_superadmin") is None
    assert cache.get(f"dash_{cur_m}_all_superadmin") is not None


@pytest.mark.asyncio
async def test_get_delta_monthly_reports_sql_direct_and_rbac():
    from datetime import date
    from backend.core import master_ledger

    cache.clear()
    ACTIVE_MONTHLY_CACHE_KEYS.clear()
    captured = {}

    def fake_pg_execute(sql, params=None, fetch=False):
        captured["sql"] = sql
        captured["params"] = params
        return [
            {
                "id": 99,
                "working_place": "Patna",
                "fo_name": "Ramesh Kumar",
                "date_of_reporting": date(2026, 12, 3),
                "_kpi_json": {"notification_ids": ["PAT_101"]},
                "_fdc_json": [],
                "_visited_names_json": ["Facility A"],
            }
        ]

    with patch.object(master_ledger, "_is_mock_db_env", return_value=False), \
         patch.object(master_ledger, "pg_execute_raw", side_effect=fake_pg_execute):
        rows = await master_ledger.get_delta_monthly_reports(
            "2026-12",
            "2026-12-01 00:00:00",
            district_filter={"Patna"},
        )

    assert rows is not None and len(rows) == 1
    assert rows[0]["notification_ids"] == ["PAT_101"]
    assert rows[0]["date_of_reporting"] == "2026-12-03"
    assert "GREATEST(COALESCE(r.last_edited_at, r.created_at), COALESCE(r.timestamp_completed, r.created_at), r.created_at) > %s" in captured["sql"]
    assert "LOWER(TRIM(r.working_place)) = ANY(%s)" in captured["sql"]
    assert cache.get("shared_raw_month_2026-12") is None
    assert "shared_raw_month_2026-12" not in ACTIVE_MONTHLY_CACHE_KEYS


def test_get_deleted_report_ids_since_merges_tombstones_and_audit_logs():
    from backend.core import master_ledger

    original_tombstones = list(master_ledger.DELETED_REPORTS_TOMBSTONES)
    master_ledger.DELETED_REPORTS_TOMBSTONES.clear()
    master_ledger.DELETED_REPORTS_TOMBSTONES.extend([
        {"doc_id": "tomb_patna_1", "deleted_at": "2026-12-04 10:00:00", "district": "Patna"},
        {"doc_id": "tomb_gaya_1", "deleted_at": "2026-12-04 10:00:00", "district": "Gaya"},
    ])
    try:
        pg_audit_rows = [
            {"district_name_snapshot": "Patna", "diff": {"deleted_doc_ids": ["pg_patna_1"]}},
            {"district_name_snapshot": "Gaya", "diff": {"deleted_doc_ids": ["pg_gaya_1"]}},
        ]
        with patch.object(master_ledger, "_is_mock_db_env", return_value=False), \
             patch.object(master_ledger, "pg_execute_raw", return_value=pg_audit_rows):
            patna_deleted = master_ledger.get_deleted_report_ids_since(
                "2026-12-04 09:00:00",
                allowed_dist_set={"Patna"},
            )
            assert patna_deleted == ["tomb_patna_1", "pg_patna_1"]
    finally:
        master_ledger.DELETED_REPORTS_TOMBSTONES.clear()
        master_ledger.DELETED_REPORTS_TOMBSTONES.extend(original_tombstones)


def test_init_last_reports_modified_ts_syncs_from_pg():
    from datetime import datetime, timezone, timedelta
    from backend.core import master_ledger

    ist_tz = timezone(timedelta(hours=5, minutes=30))
    target_dt = datetime(2026, 12, 4, 12, 21, 32, tzinfo=ist_tz)
    prev_ts = master_ledger.LAST_REPORTS_MODIFIED_TS
    prev_flag = master_ledger._LAST_MUT_SYNCED_FROM_DB
    try:
        with patch.object(master_ledger, "_is_mock_db_env", return_value=False), \
             patch.object(master_ledger, "pg_execute_raw", return_value=[{"latest_ts": target_dt}]):
            master_ledger.init_last_reports_modified_ts(force=True)
            assert master_ledger.get_last_mutation_str() == "2026-12-04 12:21:32"
    finally:
        master_ledger.LAST_REPORTS_MODIFIED_TS = prev_ts
        master_ledger._LAST_MUT_SYNCED_FROM_DB = prev_flag


@pytest.mark.asyncio
async def test_realtime_invalidator_disabled_by_default_no_task():
    realtime_sync._realtime_task = None
    realtime_sync._realtime_stop_event = None
    with patch.object(realtime_sync, "_is_test_runtime", return_value=False), \
         patch.dict(os.environ, {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_SERVICE_KEY": "k"}, clear=False):
        os.environ.pop("ENABLE_SUPABASE_REALTIME", None)
        await realtime_sync.start_realtime_invalidator()
        assert realtime_sync._realtime_task is None
        assert realtime_sync.get_sync_version()["realtime_active"] is False


def test_maybe_release_process_memory_throttled():
    from backend.core import cache as cache_mod

    prev_cnt = cache_mod._trim_call_count
    prev_ts = cache_mod._last_trim_mono
    try:
        cache_mod._trim_call_count = 0
        cache_mod._last_trim_mono = 0.0
        with patch.object(cache_mod, "release_process_memory") as mock_rel:
            assert cache_mod.maybe_release_process_memory(min_interval_sec=60.0, every_n_calls=3) is False
            assert cache_mod.maybe_release_process_memory(min_interval_sec=60.0, every_n_calls=3) is False
            assert cache_mod.maybe_release_process_memory(min_interval_sec=60.0, every_n_calls=3) is True
            assert mock_rel.call_count == 1
            # Next batch within cooldown skips release_process_memory
            for _ in range(3):
                assert cache_mod.maybe_release_process_memory(min_interval_sec=60.0, every_n_calls=3) is False
            assert mock_rel.call_count == 1
    finally:
        cache_mod._trim_call_count = prev_cnt
        cache_mod._last_trim_mono = prev_ts


def test_small_excel_exports_avoid_pandas_and_build_valid_xlsx():
    import io
    import openpyxl
    from backend.core.styles import rows_to_styled_excel_bytes

    for mod_path in (
        "backend/routers/kpi.py",
        "backend/routers/rbac_audit.py",
        "backend/routers/staff.py",
        "backend/routers/reports.py",
    ):
        src = (ROOT_DIR / mod_path).read_text(encoding="utf-8")
        assert "import pandas" not in src, f"{mod_path} must not import pandas"

    # Empty rows still produce a valid styled header workbook
    empty_xlsx = rows_to_styled_excel_bytes([], columns=["District", "Target"], sheet_name="Empty", creator="Saurav")
    wb_empty = openpyxl.load_workbook(io.BytesIO(empty_xlsx))
    assert wb_empty.active.cell(1, 1).value == "District"
    wb_empty.close()

    # Populated rows + footer render cleanly
    pop_xlsx = rows_to_styled_excel_bytes(
        [{"District": "Patna", "Count": 12}],
        columns=["District", "Count"],
        sheet_name="Summary",
        header_fill_color="1E3A8A",
        footer_text="Generated on DFY MIS",
    )
    wb_pop = openpyxl.load_workbook(io.BytesIO(pop_xlsx))
    ws = wb_pop.active
    assert ws.cell(2, 1).value == "Patna"
    assert ws.cell(2, 2).value == 12
    assert ws.cell(4, 1).value == "Generated on DFY MIS"
    wb_pop.close()


def test_my_profile_stats_zero_reports_skips_district_hydration_in_pg():
    from unittest.mock import AsyncMock

    cache.delete_prefix("profile_")
    client = TestClient(main.app)
    with patch("backend.routers.reports._is_mock_db_env", return_value=False), \
         patch("backend.routers.reports.resolve_staff_and_district_ids", return_value=(12, 5)), \
         patch("backend.routers.reports.pg_execute_raw", side_effect=[[{"pin": "1234", "is_active": True}], [{"target": 55}], [], []]), \
         patch("backend.routers.reports.get_raw_monthly_reports", new_callable=AsyncMock) as mock_raw:
        resp = client.post(
            "/my-profile-stats",
            json={"working_place": "Patna", "fo_name": "Test Zero FO", "pin": "1234", "month": "2026-12"},
        )
    assert resp.status_code == 200
    assert resp.json()["target"] == 55
    assert resp.json()["total_achieved"] == 0
    mock_raw.assert_not_called()


def test_submit_daily_report_clamps_submission_count_to_2():
    from contextlib import nullcontext
    from unittest.mock import AsyncMock

    client = TestClient(main.app)
    existing = {
        "id": 444,
        "fo_name": "Ramudgar Rajak",
        "working_place": "Madhubani",
        "date_of_reporting": "2026-11-16",
        "submission_count": 2,
        "notification_ids": ["11111"],
    }
    captured_update = {}

    def fake_pg_update(table, payload, filters=None):
        if table == "daily_field_reports":
            captured_update.update(payload)
        return True

    with patch("backend.routers.reports.pg_execute_raw", return_value=[{"id": 135, "name": "Ramudgar Rajak", "district": "Madhubani", "pin": "5566", "is_active": True}]), \
         patch("backend.routers.reports.pg_fetch_one", side_effect=[existing, existing]), \
         patch("backend.routers.reports.check_patient_ids_90day_notification_duplicates_batch", return_value={}), \
         patch("backend.routers.reports.get_district_90day_notified_ids", new_callable=AsyncMock, return_value=set()), \
         patch("backend.routers.reports.resolve_staff_and_district_ids", return_value=(135, 13)), \
         patch("backend.routers.reports.pg_update_row", side_effect=fake_pg_update), \
         patch("backend.routers.reports.get_db_connection", side_effect=lambda: nullcontext(None)):
        resp = client.post(
            "/submit-daily-report",
            json={
                "working_place": "Madhubani",
                "fo_name": "Ramudgar Rajak",
                "pin": "5566",
                "date_of_reporting": "2026-11-16",
                "notification_ids": ["22222"],
            },
        )
    assert resp.status_code == 200
    assert captured_update["submission_count"] == 2


