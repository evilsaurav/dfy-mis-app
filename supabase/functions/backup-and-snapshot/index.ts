// Supabase Edge Function: backup-and-snapshot
// Runs inside Supabase infrastructure (500,000 free invocations/month).
// Queries Postgres over internal SUPABASE_DB_URL (0 Postgres wire egress) and:
// 1. action="export-backup": Builds GZip-compressed backup matching backend/routers/backup.py v2.0 schema.
// 2. action="warm-snapshot": Builds Fernet-encrypted GZip historical month snapshot directly in
//    `dfy-mis-cache` public Storage CDN so Render reads via Smart CDN Cached Egress instead of Postgres.

import { Client } from "https://deno.land/x/postgres@v0.19.3/mod.ts";
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const BACKUP_TABLES = [
  "districts",
  "admin_users",
  "district_targets",
  "pacing_settings",
  "travel_allowance_settings",
  "broadcast_alerts",
  "staff_directory",
  "admin_permissions",
  "admin_district_access",
  "travel_allowance_permissions",
  "travel_allowance_rosters",
  "daily_field_reports",
  "daily_staff_leaves",
  "staff_targets",
  "patient_id_edit_logs",
  "admin_audit_logs",
  "nikshay_verified_patients",
  "nikshay_sync_runs",
  "travel_allowance_daily_logs",
  "report_kpi_entries",
  "report_fdc_details",
  "report_visited_names",
  "nikshay_sync_flagged_records",
  "nikshay_sync_grace_records",
];

function constantTimeEqual(a: string, b: string): boolean {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

function getIstParts(): { dateStr: string; timeStr: string; monthPrefix: string; prevMonthPrefix: string } {
  const istMs = Date.now() + 330 * 60 * 1000;
  const d = new Date(istMs);
  const pad = (n: number) => String(n).padStart(2, "0");
  const yyyy = d.getUTCFullYear();
  const mm = d.getUTCMonth() + 1;
  const dd = d.getUTCDate();
  let hh = d.getUTCHours();
  const ampm = hh >= 12 ? "PM" : "AM";
  hh = hh % 12 || 12;
  const min = pad(d.getUTCMinutes());
  const sec = pad(d.getUTCSeconds());
  const dateStr = `${yyyy}-${pad(mm)}-${pad(dd)}`;
  const timeStr = `${dateStr} ${pad(hh)}:${min}:${sec} ${ampm}`;
  const monthPrefix = `${yyyy}-${pad(mm)}`;
  const prevDate = new Date(Date.UTC(yyyy, mm - 2, 1));
  const prevMonthPrefix = `${prevDate.getUTCFullYear()}-${pad(prevDate.getUTCMonth() + 1)}`;
  return { dateStr, timeStr, monthPrefix, prevMonthPrefix };
}

async function gzipBytes(input: Uint8Array): Promise<Uint8Array> {
  const cs = new CompressionStream("gzip");
  const writer = cs.writable.getWriter();
  await writer.write(input);
  await writer.close();
  const compressedBuffer = await new Response(cs.readable).arrayBuffer();
  return new Uint8Array(compressedBuffer);
}

function toBase64Url(bytes: Uint8Array): string {
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_");
}

/**
 * Produces a standard Python cryptography.fernet.Fernet token using
 * key = SHA256(secret): signing_key = key[0:16], encryption_key = key[16:32].
 * Matches backend/core/cloud_cache.py::_get_fernet() byte-for-byte.
 */
async function fernetEncrypt(plaintext: Uint8Array, secret: string): Promise<Uint8Array> {
  const keyDigest = new Uint8Array(
    await crypto.subtle.digest("SHA-256", new TextEncoder().encode(secret)),
  );
  const signingKeyBytes = keyDigest.slice(0, 16);
  const encKeyBytes = keyDigest.slice(16, 32);

  const iv = crypto.getRandomValues(new Uint8Array(16));
  const aesKey = await crypto.subtle.importKey(
    "raw",
    encKeyBytes,
    { name: "AES-CBC" },
    false,
    ["encrypt"],
  );
  // WebCrypto AES-CBC automatically applies PKCS#7 padding
  const ciphertext = new Uint8Array(
    await crypto.subtle.encrypt({ name: "AES-CBC", iv }, aesKey, plaintext),
  );

  const header = new Uint8Array(9 + 16);
  header[0] = 0x80; // Fernet version
  const tsSeconds = BigInt(Math.floor(Date.now() / 1000));
  const view = new DataView(header.buffer);
  view.setBigUint64(1, tsSeconds, false); // big-endian 64-bit timestamp
  header.set(iv, 9);

  const signedBody = new Uint8Array(header.length + ciphertext.length);
  signedBody.set(header, 0);
  signedBody.set(ciphertext, header.length);

  const hmacKey = await crypto.subtle.importKey(
    "raw",
    signingKeyBytes,
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", hmacKey, signedBody));

  const rawToken = new Uint8Array(signedBody.length + mac.length);
  rawToken.set(signedBody, 0);
  rawToken.set(mac, signedBody.length);
  return new TextEncoder().encode(toBase64Url(rawToken));
}

async function handleExportBackup(dbUrl: string, source: string) {
  const { dateStr, timeStr } = getIstParts();
  const filename = source === "automated_daily"
    ? `backup_${dateStr}.json.gz`
    : `backup_edge_${dateStr}_${Date.now()}.json.gz`;

  const client = new Client(dbUrl);
  await client.connect();
  try {
    const counts: Record<string, number> = {};
    const tables: Record<string, unknown[]> = {};
    let totalRecords = 0;

    for (const table of BACKUP_TABLES) {
      const res = await client.queryObject<Record<string, unknown>>(
        `SELECT * FROM "${table}" ORDER BY 1 ASC;`,
      );
      tables[table] = res.rows;
      counts[table] = res.rows.length;
      totalRecords += res.rows.length;
    }

    const payload = {
      metadata: {
        version: "2.0",
        engine: "postgresql",
        backup_source: source,
        created_at_utc: new Date().toISOString(),
        created_at_ist: timeStr,
        backup_date: dateStr,
        filename,
        table_counts: counts,
        total_records: totalRecords,
        total_documents: totalRecords,
      },
      tables,
    };

    const rawJsonBytes = new TextEncoder().encode(JSON.stringify(payload));
    const compressed = await gzipBytes(rawJsonBytes);

    const summaryMeta = {
      filename,
      backup_date: dateStr,
      backup_source: source,
      total_records: totalRecords,
      total_documents: totalRecords,
      table_counts: counts,
      size_kb: Math.round((compressed.length / 1024) * 100) / 100,
      uncompressed_kb: Math.round((rawJsonBytes.length / 1024) * 100) / 100,
      created_at: timeStr,
    };

    return new Response(compressed, {
      status: 200,
      headers: {
        "Content-Type": "application/gzip",
        "X-Backup-Filename": filename,
        "X-Backup-Meta": JSON.stringify(summaryMeta),
      },
    });
  } finally {
    await client.end();
  }
}

async function handleWarmSnapshot(dbUrl: string, monthPrefix: string) {
  if (!/^\d{4}-\d{2}$/.test(monthPrefix)) {
    return new Response(JSON.stringify({ error: "Invalid month format (expected YYYY-MM)" }), {
      status: 400,
      headers: { "Content-Type": "application/json" },
    });
  }
  const [y, m] = monthPrefix.split("-").map(Number);
  const lastDay = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const startDate = `${monthPrefix}-01`;
  const endDate = `${monthPrefix}-${String(lastDay).padStart(2, "0")}`;

  const client = new Client(dbUrl);
  await client.connect();
  try {
    const query = `
      WITH target_reports AS (
        SELECT
          r.id, r.legacy_doc_id, r.fo_name, r.working_place, r.date_of_reporting,
          r.timestamp_completed, r.created_at, r.submitted_morning_time,
          r.morning_submission_label, r.is_next_day_submission,
          r.total_km, r.morning_km, r.evening_km,
          r.remark, r.admin_remark, r.admin_remark_by,
          r.submission_count, r.is_override_used, r.last_edited_at
        FROM daily_field_reports r
        WHERE r.date_of_reporting >= $1 AND r.date_of_reporting <= $2
      ),
      kpi_agg AS (
        SELECT report_id, json_object_agg(category, pid_list) AS kpi_data
        FROM (
          SELECT report_id, category, json_agg(patient_id ORDER BY position) AS pid_list
          FROM report_kpi_entries
          WHERE report_id IN (SELECT id FROM target_reports)
          GROUP BY report_id, category
        ) cat_grouped
        GROUP BY report_id
      ),
      fdc_agg AS (
        SELECT
          report_id,
          json_agg(json_build_object(
            'patient_id', patient_id,
            'fdc_type', fdc_type,
            'regimen_name', regimen_name,
            'phase', phase,
            'daily_dose_text', daily_dose_text,
            'patient_name', patient_name,
            'patient_type', patient_type,
            'weight_kg', weight_kg,
            'weight_band', weight_band,
            'daily_tablets', daily_tablets,
            'strips', strips,
            'recommended_strips', recommended_strips,
            'supply_issued', supply_issued
          ) ORDER BY position) AS fdc_data
        FROM report_fdc_details
        WHERE report_id IN (SELECT id FROM target_reports)
        GROUP BY report_id
      ),
      names_agg AS (
        SELECT report_id, json_agg(name ORDER BY position) AS names_data
        FROM report_visited_names
        WHERE report_id IN (SELECT id FROM target_reports)
        GROUP BY report_id
      )
      SELECT
        r.*,
        COALESCE(k.kpi_data, '{}'::json) AS _kpi_json,
        COALESCE(f.fdc_data, '[]'::json) AS _fdc_json,
        COALESCE(v.names_data, '[]'::json) AS _visited_names_json
      FROM target_reports r
      LEFT JOIN kpi_agg k ON r.id = k.report_id
      LEFT JOIN fdc_agg f ON r.id = f.report_id
      LEFT JOIN names_agg v ON r.id = v.report_id
    `;
    const res = await client.queryObject<Record<string, unknown>>(query, [startDate, endDate]);
    const rawRows = res.rows || [];
    const KPI_FIELDS = [
      "notification_ids", "hiv_dm_ids", "dbt_ids", "sample_collection_ids",
      "sample_tested_ids", "outcome_assigned_ids", "home_visit_ids",
      "contact_tracing_ids", "follow_up_ids", "face_to_face_ids",
      "presumptive_ids", "fdc_provided_ids", "differentiated_tb_ids",
      "tpt_treatment_start_ids", "tpt_presumptive_ids",
      "adhar_face_authentication_ids", "consent_with_id_ids",
      "culture_dst_ids", "kit_consumption_ids", "documents_ids",
    ];
    const rows = rawRows.map((row) => {
      const item: Record<string, unknown> = { ...row };
      const kpiMap = (item._kpi_json as Record<string, unknown>) || {};
      const fdcList = (item._fdc_json as unknown[]) || [];
      const namesList = (item._visited_names_json as unknown[]) || [];
      delete item._kpi_json;
      delete item._fdc_json;
      delete item._visited_names_json;

      if (item.date_of_reporting instanceof Date) {
        item.date_of_reporting = item.date_of_reporting.toISOString().slice(0, 10);
      } else if (typeof item.date_of_reporting === "string") {
        item.date_of_reporting = item.date_of_reporting.slice(0, 10);
      }
      if (item.doc_id === undefined) {
        item.doc_id = item.id;
      }
      for (const field of KPI_FIELDS) {
        item[field] = Array.isArray(kpiMap[field]) ? kpiMap[field] : [];
      }
      item.fdc_details = Array.isArray(fdcList) ? fdcList : [];
      item.visited_names = Array.isArray(namesList) ? namesList : [];
      return item;
    });

    const secret =
      Deno.env.get("BACKUP_CRON_SECRET") ||
      Deno.env.get("JWT_SECRET_KEY") ||
      "dfy-mis-default-l2-cache-key-2026";
    const gz = await gzipBytes(new TextEncoder().encode(JSON.stringify(rows)));
    const encrypted = await fernetEncrypt(gz, secret);

    const supabaseUrl = Deno.env.get("SUPABASE_URL") || "";
    const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
    const bucketName = Deno.env.get("SUPABASE_CACHE_BUCKET") || "dfy-mis-cache";
    const blobKey = `snapshots/month_${monthPrefix}.json.gz.enc`;

    if (!supabaseUrl || !serviceKey) {
      return new Response(
        JSON.stringify({
          success: false,
          error: "SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY missing in Edge Function env",
          rows: rows.length,
        }),
        { status: 500, headers: { "Content-Type": "application/json" } },
      );
    }

    const sb = createClient(supabaseUrl, serviceKey);
    const { data: buckets } = await sb.storage.listBuckets();
    const exists = (buckets || []).some((b) => b.name === bucketName);
    if (!exists) {
      await sb.storage.createBucket(bucketName, { public: true });
    }

    const { error: uploadError } = await sb.storage.from(bucketName).upload(blobKey, encrypted, {
      contentType: "application/octet-stream",
      cacheControl: "86400",
      upsert: true,
    });
    if (uploadError) {
      return new Response(JSON.stringify({ success: false, error: uploadError.message }), {
        status: 502,
        headers: { "Content-Type": "application/json" },
      });
    }

    return new Response(
      JSON.stringify({
        success: true,
        month: monthPrefix,
        rows: rows.length,
        blob_key: blobKey,
        encrypted_bytes: encrypted.length,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  } finally {
    await client.end();
  }
}

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") {
    return new Response(JSON.stringify({ error: "Method not allowed" }), {
      status: 405,
      headers: { "Content-Type": "application/json" },
    });
  }

  const expectedSecret = (Deno.env.get("BACKUP_CRON_SECRET") || "").trim();
  const providedSecret = (req.headers.get("X-Backup-Cron-Secret") || "").trim();
  if (!expectedSecret || !constantTimeEqual(providedSecret, expectedSecret)) {
    return new Response(JSON.stringify({ error: "Forbidden" }), {
      status: 403,
      headers: { "Content-Type": "application/json" },
    });
  }

  const dbUrl = (Deno.env.get("SUPABASE_DB_URL") || Deno.env.get("DATABASE_URL") || "").trim();
  if (!dbUrl) {
    return new Response(JSON.stringify({ error: "SUPABASE_DB_URL missing" }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    });
  }

  let body: Record<string, unknown> = {};
  try {
    body = await req.json();
  } catch {
    body = {};
  }

  const action = String(body.action || "export-backup");
  if (action === "warm-snapshot") {
    const { prevMonthPrefix } = getIstParts();
    const targetMonth = String(body.month || prevMonthPrefix);
    return await handleWarmSnapshot(dbUrl, targetMonth);
  }

  const source = String(body.source || "automated_daily");
  return await handleExportBackup(dbUrl, source);
});
