# Changelog

All notable changes to the Doctors For You (DFY) TB Field MIS & Analytics System will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [2.9.14] - 2026-12-05

### Performance, Memory Stability & Infrastructure
- **Zero-OOM 512MB Render Hardening (`backend/core/cache.py`, `backend/core/realtime_sync.py`, `main.py`)**:
  - Disabled the broken `realtime 2.32` 5-second reconnect loop (`client.listen()` deprecated no-op + unsubscribed `staff_directory`) by defaulting `ENABLE_SUPABASE_REALTIME=false` and fixing reconnect backoff, connection checks, and task teardown when explicitly enabled.
  - Upgraded `SimpleTTLCache` to a bounded thread-safe `OrderedDict` LRU (`max_entries=128`), added `release_process_memory()` + `maybe_release_process_memory(min_interval_sec=60.0, every_n_calls=25)` via lightweight HTTP middleware so `gc.collect()` + Linux `malloc_trim(0)` continuously free glibc heap arenas during FO-only traffic.
  - Fixed `_DatabaseProxy.__getattr__` & `_is_mock_db_env()` in `backend/core/database.py` and `backend/core/master_ledger.py` so live Postgres production is never misclassified as mock test mode, while preserving `patch.object(main.db, "collection")` test mocks.
  - Offloaded closed-month L2 snapshot compression to the Supabase Edge Function (`_trigger_edge_warm_snapshot`) when configured, lowered closed-month L2/PG cache TTLs (`3600 -> 300s`), auto-evicted matching `dash_{month}_*` caches on LRU eviction, and caught `asyncio.CancelledError` cleanly during worker shutdown.
- **Pure OpenPyXL Exports & ~3x Faster District KPI Generation (`backend/routers/kpi.py`, `backend/core/styles.py`, `rbac_audit.py`, `staff.py`, `reports.py`)**:
  - Removed unused `import pandas as pd` from `generate_district_kpi_bytes()` and replaced `pandas.DataFrame` usage across `/download-excel`, `/admin/audit-logs/export`, `/admin/export-staff-pins`, `/admin/export-state-summary`, and `/admin/export-cascade-alerts` with a shared pure-`openpyxl` helper `rows_to_styled_excel_bytes()`.
  - Fixed broken `staff_targets` SQL filter (`column staff_targets.district does not exist`) with a proper `staff_targets JOIN staff_directory` query (cutting East Champaran KPI generation from `196.1s` / `336.2 MB` down to `65.0s` / `191.7 MB` with zero `pandas` memory retention).
- **True `+1` SQL-Direct Delta Sync (`backend/core/master_ledger.py`, `backend/routers/reports.py`, `backend/routers/admin_feed.py`, `dfy-frontend/src/AdminDashboard.jsx`, `useAdminModals.js`)**:
  - Initialized `LAST_REPORTS_MODIFIED_TS` from Postgres `MAX(...)` at startup (`init_last_reports_modified_ts()`), added SQL-Direct `get_delta_monthly_reports()` + persistent deletion lookup `get_deleted_report_ids_since()` (combining tombstones with `deleted_doc_ids` in `admin_audit_logs`), enforced strict Sub-Admin RBAC scoping, updated frontend modals to patch IndexedDB incrementally (`fetchData(false)`) instead of full cache wipes, and fixed fallback `syncStamp` to IST (`+05:30`).
- **FO Profile Speedup, Offline Sync Constraint Guard & Attendance Radar Fix (`backend/routers/reports.py`, `backend/core/supabase.py`)**:
  - Consolidated `/my-profile-stats` report hydration into a single CTE SQL round-trip via `_build_hydrated_reports_sql()`, prevented 0-report FOs from hydrating whole districts/months in live Postgres, clamped `submission_count` to `[1, 2]` (`chk_dfr_submission_count`) to prevent HTTP 500 errors on repeat offline syncs, and serialized Postgres `date`/`Decimal`/`UUID` scalars cleanly in `pg_query_table` for Attendance Radar.
- **Automated Midnight Cloud Backups & Vercel Edge Caching (`supabase/functions/backup-and-snapshot`, `supabase/migrations/20261203_pg_cron_daily_backup.sql`, `dfy-frontend/vercel.json`)**:
  - Scheduled reliable `12:00 AM IST` daily database backups via Supabase `pg_cron` + `pg_net` + Vault with same-day idempotency guard, `/api/sync-version` polling guard (`120s`), and immutable 1-year `Cache-Control` headers for `/assets/(.*)` in `dfy-frontend/vercel.json`.

---

## [2.9.13] - 2026-11-12

### Added & Optimized
- **FO 3-Month 75% Indicator Cohort Tracker & Offline Phone `+1` Delta Sync (`CohortCompliance3MCard.jsx`, `offlineQueue.js`, `App.jsx`)**:
  - Added a persistent 3-month rolling cohort compliance tracker at the top of the FO **⚡ Pending** tab, measuring achievement against the **75% programmatic target (`Math.ceil(Notified * 0.75)`)** across **HIV / DM**, **UDST Testing**, **DBT Bank**, and **Contact Tracing**.
  - **Combined `DFY OR Nikshay` + Cross-Month Rule (`GET /api/fo/cohort-compliance-sync`)**: Uses unique FO `notification_ids` per operational month (`M0`, `M1`, `M2`) as denominator, and marks each indicator Done if recorded in DFY MIS reports (`hiv_dm_ids`, `sample_tested_ids`, `dbt_ids`, `contact_tracing_ids`) **OR** verified in Nikshay (`nikshay_verified_patients`), automatically crediting cross-month follow-ups back to the patient's notification cohort month.
  - **Phone IndexedDB Storage & Optimistic `+1` Formula**: Stores the 3-month cohort map locally in `DFY_MIS_OFFLINE_DB` (`fo_cohort_3m_cache`, with `localStorage` fallback), auto-prunes months older than 3 months, applies instant optimistic `+1` updates on daily report submission (online, offline queue, or fallback), and supports `NO_CHANGE` / `DELTA` (`since` cursor) / `FULL` incremental syncing (falling back cleanly to `FULL` if `known_kpi_count` detects deletions).
  - **Tap-to-Filter Pending Action Center**: Clicking any indicator tile filters `PendingInterventionsActionCenter` below to show only that month and indicator's incomplete patients with 1-tap Calling, ID Copy, Autofill, and filtered WhatsApp export.
- **Admin Dashboard 3-Month 75% Cohort Compliance Suite (`CohortComplianceTab.jsx`, `FoInspectorModal.jsx`)**:
  - Added a dedicated **`🩺 75% Cohort (3M)`** tab in `AdminDashboard` for both **Super Admin** (all districts) and **Sub-Admin** (strictly scoped to `allowed_districts` with HTTP 403 cross-district defense), powered by batch PostgreSQL aggregation (`GET /api/admin/cohort-compliance-3m`) and automatic cache invalidation (`admin_cohort_3m_`) on report mutations and Nikshay reconciliations.
  - Provides 3-month state/district summary cards with 75% threshold markers, interactive District-Wise Matrix, Field Officer Table with `<75% At-Risk` filter, Pending Patient Drill-Down modal, and 1-click WhatsApp Coaching list copy.
  - Embedded the live FO 3-Month 75% Audit card directly inside `FoInspectorModal.jsx` so Admins see an exact 1:1 mirror of the officer's phone tracker.
- **Admin Modal Viewport & Flexbox Clipping Fixes (`FoInspectorModal.jsx`, `ReportsStudioModal.jsx`)**:
  - Fixed flex-shrink clipping on laptop/desktop viewports by expanding both modals to near-fullscreen (`h-[94vh] max-h-[94vh]`, `max-w-5xl` / `max-w-6xl`), adding `shrink-0` to headers/tabs/footers and `min-h-0 flex-1 overflow-y-auto` to scrollable bodies, and compacting the Travel Allowance launch shortcut in `ReportsStudioModal.jsx`.
- **In-App Guides & Documentation (`App.jsx`, `AppGuideModal.jsx`)**:
  - Added a Bento SOP workflow & Chapter 13 in FO Field Manual (`Visual SOP & Bento Flowcharts` + accordion manual) and a dedicated **75% Cohort (3M) & Nikshay Rule** Bento SOP module in Admin SOP Guide.

---

## [2.9.12] - 2026-11-09

### Added & Optimized
- **Tactile Admin Login Animated Feedback & Double-Tap Guard (`AdminLogin.jsx` & `AdminDashboard.jsx`)**:
  - Engineered an immediate tactile response upon clicking *"Enter Admin Portal &rarr;"*: the submit button morphs dynamically into an active loading state displaying a rotating SVG spinner (`animate-spin`) and label `"Entering Admin Portal..."`.
  - Disables form inputs and credentials fields while the authentication handshake is in-flight, preventing accidental rapid double-tapping on latent or high-jitter cellular networks.
  - Automatically recovers and restores interactive state upon authentication failure, displaying clear error feedback without page freezes.
- **Frontline FO Profile Travel Allowance 1-Month Breakdown Suite (`FoMonthlyRecapCard.jsx`)**:
  - Implemented a *"📋 View Details"* button on the Approved Travel Allowance card within the Field Officer Profile tab, opening an accessible, high-density slide-up modal (`max-h-[90vh]`).
  - **1-Month History Window Restriction**: Full day-by-day kilometer logs and deduction breakdowns are strictly visible only for the current active month and immediately preceding operational month (last 1 month). Older records (> 1 month back) display an *"Archive Summary"* lock, protecting client memory and bandwidth.
  - **Prominent Red Deduction Banner**: When a travel allowance has an administrative deduction applied (`deduction_amount > 0`), displays a prominent red warning banner highlighting the exact deduction (`-₹{deduction}`), the administrative reason recorded by the supervisor, and a transparent comparison of **Gross Claim** vs **Net Approved Amount**.
  - **Emerald 100% Passed Banner**: Displays a reassuring emerald confirmation card (`✓ Zero Deduction (100% Passed)`) when full claims are approved without deduction.
  - **Comprehensive Daily Kilometer Feed**: Itemizes daily travel (1st to 31st) with start and end odometer readings (`Start ➔ End`), total approved kilometers, places visited, duty purpose, and admin remarks; displays clean muted rows for unlogged/rest days.
  - **Timezone-Safe Date Parsing & Isolation**: Robust local date parsing preventing UTC midnight rollover bugs, with automatic state reset when switching months to prevent cross-month data bleed.
- **Backend Resilient TA Log Fallback (`backend/routers/travel_allowance.py`)**:
  - Enhanced `/fo/ta/monthly-summary` to automatically fall back and cross-populate daily kilometers, visited locations, and duty remarks directly from `daily_field_reports` when `travel_allowance_daily_logs` has not yet been populated for that month.
  - Added test mock fallbacks and hardened PIN authentication parameter handling.

---

## [2.9.11] - 2026-11-01

### Added & Optimized
- **Official Frontline Digital ID Card & Quick-Access Pass Bar (`FoDigitalIdCard.jsx`)**:
  - Engineered an official Doctors For You Lanyard Identity Badge accessible via a sleek ~70px Quick-Access Pass Bar at the top of the FO Profile tab, opening an immersive full-screen modal that preserves clean profile layout.
  - Features vibrant medical security theme (`from-teal-50 via-slate-50 to-emerald-50`), metallic lanyard grommet, standard 35x45mm dashed photo placeholder for physical passport photo affixing, monospace Employee ID badge (`EP00021`), official designation, district pill, emergency blood group pill, supervisor attribution, and tenure milestone.
  - Stamped with the official Doctors For You registered Mumbai Head Office address (*Flat No - 201/203, Building Number - 22, Lallubhai Compound, Mankhurd, Mumbai-400043, Maharashtra, INDIA*), official portal URL (`https://doctorsforyou.org/`), and official assignment notice (*"This is a digital assigned ID card valid for official field operations under Doctors For You"*).
  - Added "📥 Download ID Card" triggering clean, print-ready CSS rendering for standard ID-1/CR80 PVC cardstock printing.
- **Offline Phone Storage Caching (Stale-While-Revalidate)**:
  - Cached the complete FO identity dossier directly in the officer's device `localStorage` (`dfy_fo_dossier_{district}_{officer}`).
  - Instantaneous 0ms card display upon opening even during zero-connectivity field blackouts.
  - Revalidates silently in the background when connectivity resumes, updating only if changed; minimizes cellular data egress to under 3 MB/month across the entire state.
- **Active Working Staff Filtering & Cascade Seeding Engine**:
  - Filtered out all 177 `Relieved` records from the master HR dataset (`All Employees Master Data - Doctors for you.xlsx`), eliminating former employees and cross-district namesake collisions.
  - Enforced strict canonical district matching (`district_matches(db_dist, excel_loc)`) with alias normalizations (e.g. `tiwary` -> `tiwari`, `manibushan` -> `manibhushan`).
  - Successfully seeded 155 active working field personnel into PostgreSQL, resolving reporting manager attributions (e.g., Aurangabad Prince Kumar & Rahul Kumar correctly assigned to `Shyamsundar Yadav`).
- **PostgreSQL HR Schema Expansion**:
  - Expanded `staff_directory` table with 13 nullable HR master attributes: `emp_no`, `email`, `phone`, `blood_group`, `dob`, `date_joined`, `gender`, `marital_status`, `job_title`, `reporting_to`, `reporting_manager_emp_no`, `location`, `emergency_contact`.
  - Added B-tree indexes on `emp_no` and `phone` for fast administrative lookup.
- **Screen-Fitting Adaptive Admin Staff Dossier Suite (`StaffDossierModal.jsx`)**:
  - Integrated "📋 Dossier" action button on each staff row in the Admin Staff Directory modal.
  - Redesigned the modal with an anchored fixed header (`shrink-0`) and high-density 4-quadrant layout (`max-h-[92vh]`) that fits 100% on laptop/desktop viewports without scrolling, while adaptively stacking on mobile devices.
  - Comprehensive editing form backed by `PUT /admin/staff/{id}/update-dossier` with full audit trail logging (`STAFF_DOSSIER_UPDATED`).
- **Security & Sub-Admin District RBAC Hardening**:
  - Sanitized `GET /fo/profile-dossier` to automatically strip sensitive `pin` fields from JSON payloads before transmission.
  - Enforced strict Sub-Admin district RBAC: Sub-Admins attempting to modify staff belonging to districts outside their permitted portfolio receive HTTP 403 Forbidden.
  - Validated self-service contact updates (`PUT /fo/update-profile-contact`) against strict 10-digit mobile patterns and allowed medical blood groups (`A+`, `A-`, `B+`, `B-`, `AB+`, `AB-`, `O+`, `O-`).

---

## [2.9.10] - 2026-11-01

### Added & Optimized
- **Nikshay Reconciler Zero-Friction Unified Upload Surface**:
  - Removed manual `Target Month` and `District Filter` inputs from the Reconciler upload form.
  - Replaced with a unified upload card supporting single-month or multi-month dumps (e.g. Last 3 Months) with automatic detection of diagnosis dates, districts, and indicator columns across all sheets.
- **Permanent Cumulative Ledger Aggregate Parity & Micro-Caching**:
  - Upgraded `/admin/nikshay/cumulative-ledger` to run high-speed PostgreSQL aggregate queries (`COUNT(*)` and `COUNT(*) FILTER (...)`) instead of returning 50-row sliced counts.
  - Micro-cached collection metrics per `(district, search)` with 300s TTL, ensuring sub-15ms page turns while accurately reflecting full district populations (e.g. 1,334 verified in Bhojpur, 27,000+ statewide).
  - Wired automated cache invalidation for `ledger_*` and `journey_*` prefixes upon every reconciliation sync run.
- **Field Officer Patient Demographics & 1-Tap Calling Direct Dialing**:
  - Fixed `get_patient_journey` to query `nikshay_verified_patients` by `patient_id` (TEXT) first, preventing type mismatch transaction aborts on PostgreSQL `BIGINT` primary keys.
  - Added multi-tier fallback checking `nikshay_sync_grace_records`, `nikshay_sync_flagged_records`, and `report_fdc_details` so patient demographics (`patient_name`, `phone`) are consistently resolved.
  - Upgraded `compute_cascade_alerts` to batch-enrich pending follow-up alerts with patient name and phone number (instantly populating 4,000+ pending alerts).
  - Integrated direct 1-Tap Dialing (`📞 Call <phone>`) and phone number copy button on all pending cards in `PendingInterventionsActionCenter` (`App.jsx`).
  - Enhanced WhatsApp list export with patient names and contact numbers for seamless field coordinator follow-ups.

---

## [2.9.9] - 2026-11-01

### Added & Optimized
- **Nikshay Reconciler Quarterly Multi-Month Ingestion Engine**:
  - Implemented `extract_months_from_date_series()` robustly parsing ISO (`YYYY-MM-DD`), Indian (`DD/MM/YYYY`), `pd.Timestamp`, and mixed date formats into unique sorted operational months.
  - Added support for quarterly dumps spanning multi-months based on `Spectrum_Diagnosis_Date`, automatically detecting reporting periods and cross-matching against cumulative DFY MIS records without row loss.
- **High-Speed Batch Monotonic Smart Merge Engine**:
  - Replaced slow row-by-row updates with PostgreSQL batch upserts via `psycopg2.extras.execute_values` (1,000 records/chunk).
  - Implemented monotonic boolean OR resolution: when re-uploading an existing patient ID with new services (e.g. UDST), previously confirmed services (e.g. HIV) remain `True` and are never wiped.
  - Zero duplicate IDs guaranteed by `ON CONFLICT (patient_id) DO UPDATE SET ...`.
- **3-Month Rolling Retention Pruning with Google Drive Backup**:
  - Added `POST /admin/nikshay/purge-old-records` accepting `retention_months: int = Query(3)`.
  - Computes rolling cutoff date (`COALESCE(diagnosis_date, last_reconciled_at, first_verified_at) < cutoff_date`).
  - Implemented pre-flight dry-run preview (`dry_run=true`) providing exact match counts, cutoff dates, and sample IDs without deleting data.
  - Live execution mode (`dry_run=false`) compresses matching records into `.json.gz`, validates successful Google Drive upload via `BackupStorageProvider`, and deletes in batches of 500 with zero data loss guarantee.
- **Low-Memory Dyno Protection & RAM Safeguards**:
  - Enforced 0-row header sniffing (`pd.read_excel(ef, nrows=0)`) and selective column projections (`usecols`), filtering 70+ column dumps down to essential clinical columns.
  - Enforced single-flight concurrency with `async with NIKSHAY_EXPORT_SEMAPHORE:` and immediate explicit garbage collection (`del df; del content; gc.collect()`), keeping peak Python RAM strictly under 65 MB on 512 MB Render dynos.
- **Frontend Live Stopwatch & Processing ETA Feedback**:
  - Added real-time elapsed timer (`⏱️ Elapsed Time: MM:SSs`) and low-memory dyno advisory message during upload processing.
  - Prevents accidental staff double-taps and tab closures during heavy 16,000-row file processing.
- **Permanent Last Synced Telemetry Status**:
  - Redirected `get_nikshay_sync_status` to query PostgreSQL `nikshay_sync_runs` table (`ORDER BY id DESC LIMIT 1`).
  - Permanently displays accurate IST timestamp, match rate, and uploader in the reconciler modal header.

---

## [2.9.8] - 2026-10-31

### Fixed & Hardened
- **Frontline Monthly Impact Digest Child-Table Resilient Aggregation Engine**:
  - Upgraded `/fo/monthly-recap` query engine to perform an indexed child table join with `report_kpi_entries`, mapping patient counts across all 20 clinical categories.
  - Resolved indicator count discrepancies where older migrated reports containing NULL `legacy_count_*` values caused under-reporting in the monthly digest (e.g. Ram Prasad in Bhojpur reporting 46 instead of 50).
  - Guarantees 100% exact numerical parity between Profile Target stats and the Monthly Impact Digest across historical months (September 2026), active operational months (October 2026), and upcoming cycles (November 2026+).
  - **Zero Database Mutation Safety**: Implemented entirely via read-only SQL aggregation synthesis, ensuring all 7,200+ production reports and 100,000+ patient records remain completely untouched and unpolluted.

### Changed & UI Polish
- **Frontline Profile Deduplication**:
  - Removed legacy redundant 2-column "Work Breakdown" section from `MyProfileDashboard` (`App.jsx`), establishing the Monthly Impact Digest as the single unified command surface for all 30 indicators.
  - Maintained frontline target pacing, streak counter, and Honors studio triggers.
- **3D Atmospheric Corner Fade & Elevation System**:
  - Introduced an outer atmospheric aura envelope (`-inset-1.5 bg-gradient-to-r from-indigo-500/25 via-sky-500/20 to-purple-600/25 blur-xl`) and multi-stop depth shadows (`shadow-[0_20px_50px_-15px_rgba(15,23,42,0.65),0_0_35px_rgba(99,102,241,0.18)]`).
  - Added internal bevel lighting (`ring-1 ring-white/10 ring-inset`) and corner lights that softly bleed into the surrounding canvas, eliminating harsh rectangular borders and providing seamless 3D elevation.

---

## [2.9.7] - 2026-10-31

### Added
- **Frontline Monthly Impact Digest & 30+ Performance Indicators Engine**:
  - Implemented `/fo/monthly-recap` endpoint providing frontline Field Officers with a consolidated, monthly performance recap directly within their mobile profile tab.
  - Aggregates comprehensive indicators across 5 core clinical pillars:
    1. *Clinical Case Finding & Diagnostics*: TB Notifications, Presumptive TB Screened, Sputum Samples Collected, CBNAAT Tests Facilitated, HIV Screenings, Diabetes Screenings, Culture/DST Testing.
    2. *Treatment Adherence & Preventive Therapy*: FDC Patients Initiated, Total FDC Strips Dispensed (via relational join on `report_fdc_details`), TPT Initiated, TPT Presumptive Screened, Differentiated TB Care Assessments, Treatment Outcome Updates, Nutrition Kit Distributions.
    3. *Field Outreach & Direct Stakeholder Engagement*: Face-to-Face Community Meetings, Household Contact Tracing, Follow-Up Home Visits, Doctor / Chemist Provider Visits.
    4. *Digital Compliance, Biometrics & DBT Linkage*: Bank Account DBT Linkages, KYC Documentation Completed, Aadhaar Face Auth Verifications, Signed Patient Consents Uploaded.
    5. *Field Mobility & Travel Allowance*: Field Active Reporting Days, Total Distance (KM), Daily Average Running (KM/day), Approved Rate (₹/KM), Gross Amount, Net Approved Payable Amount.
  - Relational SQL query joins `report_fdc_details` to calculate exact strips dispensed (`COALESCE(SUM(f.strips), 0)`).
  - Micro-cached in Redis (`fo_monthly_recap_{month}_{canon_dist}_{fo}`) with a 300s TTL for sub-millisecond retrieval.
- **FO Mobile PIN Authentication for Travel Allowance**:
  - Added dual-authentication gateway `authenticate_fo_or_admin` supporting both 4-digit FO Mobile PINs (`x-fo-pin` header / `fo_pin` query param against `staff_directory`) and standard Admin JWT Bearer tokens.
  - Resolved `401 Unauthorized` and `Could not load Travel Allowance data` errors on Field Officer mobile devices when loading `/fo/ta/monthly-summary`, `/fo/ta/dispute`, and `/fo/monthly-recap`.
  - Enforced strict canonical Sub-Admin RBAC district isolation (Rule 4): Sub-Admins attempting to query recap or TA data for districts outside their permitted scope receive HTTP `403 Forbidden`.
  - Privacy Masking: Unapproved travel allowance amounts are masked to ₹0.00 with pending status badges until formally passed (`APPROVED`) by the State Incharge.
- **Spotify-Wrapped Style Mobile UI (`FoMonthlyRecapCard.jsx`)**:
  - Designed a dark glassmorphic card (`from-slate-900 via-indigo-950 to-slate-900`) with high-contrast glowing metric badges.
  - 12-Card Bento Highlight Grid surfacing headline achievements.
  - Slide-over Full 30-Point Impact Story modal breaking down all 5 operational pillars.
  - Retrospective Multi-Month Selector supporting seamless navigation across the current month and past 5 operational months.
  - 1-Click WhatsApp Performance Bulletin generator formatting and copying emoji-bulleted monthly achievements ready for district review groups.

---

## [2.9.6] - 2026-10-31

### Fixed & Hardened
- **Statewide Multi-District Staff Isolation & TA Prefill Cross-Contamination Guard**:
  - Enforced strict canonical district filtering across all Travel Allowance endpoints (`get_district_ta_roster`, `prefill_district_ta_from_reports`, `save_travel_allowance_log`, and `save_travel_allowance_log_bulk`).
  - Completely resolved cross-district contamination where field staff sharing identical names across Bihar (e.g., Suraj Kumar in Jehanabad vs Nawada) could have their meter readings, remarks, or prefill rosters intermixed.
  - Normalized staff identity using canonical staff directory primary keys (`staff_id`) rather than statewide name matching.
  - Repaired legacy mismatched roster records and cleaned foreign daily log remarks in PostgreSQL with zero downtime.

---

## [2.9.5] - 2026-10-30

### Added
- **Sunday Roll-Forward Month-End Grace Period Engine**:
  - Implemented automatic Sunday roll-forward resolver in `operationalMonth.js` and `backend/core/helpers.py`.
  - When Day 1 of the new month falls on Sunday (official weekly off for frontline field staff), the grace period extends through the entirety of Sunday (Day 1) and until 12:00 PM (Noon) on Monday (Day 2).
  - Extended reporting cutoff in `get_reporting_cutoff_hour` returns `12:00 PM` on both Sunday and Monday, protecting frontline staff from the standard 11:00 AM weekday cutoff.
  - At 12:00 PM on Monday, the system smoothly transitions to the new operational month and auto-dismisses the mobile grace period banner.
- **Travel Allowance Visual Prefill Highlighting & 1-Click Snapshot Undo Engine**:
  - Auto-calculated prefill rows, odometer readings, and amounts are immediately highlighted with distinct amber visual badges (`bg-amber-500/20 text-amber-300`).
  - Implemented 1-click `Undo` button backed by an in-memory deep snapshot (`taPrefillSnapshotRef`), allowing coordinators to revert all staff logs back to their exact pre-fill state with zero database mutations.
  - Maintained interactive state on the "Save All Staff" bulk button whenever valid staff logs exist in the modal, allowing coordinators to persist district logs at any stage of review.
  - Automatically clears visual highlight badges upon successful local or bulk database save.
- **TA Meter Auto-Calculation & Lock Protection**:
  - Updated meter entry inputs to automatically calculate Day KM (`end_km - start_km`) without forcing unprompted overrides on existing manual numbers.
  - Preserves verified locked audit days during district-wide prefill operations.

---

## [2.9.4] - 2026-10-27

### Added
- **High-Throughput PostgreSQL Batch Deduplication Engine**:
  - Batched 90-day duplicate checking into a single SQL query with array/tuple lookups, slashing database query volume during evening submission spikes.
  - Optimized child table insertions (presumptive cases, TB contacts, lab samples) using bulk `executemany` operations within single transactional connections.
- **Frontline PIN Vault Micro-Interactions & Double-Tap Prevention**:
  - Added animated dynamic typing dots to the 4-digit PIN verification input on the mobile PWA, providing tactile visual feedback in low-connectivity rural environments.
  - Replaced static form submit button with a reactive morphing state machine (`isSubmitting` / `disabled`), preventing duplicate report submissions from rapid double-tapping.
  - Hardened mobile PWA viewport against dynamic Android browser navigation bar resizing (100vh fix) and notch safe-areas.

---

## [2.9.3] - 2026-10-24

### Added
- **Executive Report Studio & Excel Export Author Attribution Metadata**:
  - Dynamically stamped official author attribution metadata ("Designed & Developed by Saurav Kumar, State Data & Documentation Consultant, DFY Bihar") across all Report Studio workbooks, 33-sheet KPI Excel sheets, and attendance exports.
  - Embedded author metadata into OpenPyXL core document properties (`workbook.properties.creator`, `workbook.properties.title`).

### Security
- **Admin Password Hash Sanitization**:
  - Stripped sensitive `password_hash` fields from all admin user serialization endpoints, admin lists, and `/admin/auth/me` responses, enforcing strict principle-of-least-privilege data sanitization.
- **Fail-Closed Frontline PIN Verification & Strict CORS**:
  - Hardened mobile PIN verification pipeline to fail-closed on corrupted or missing offline vault entries, preventing unauthorized duty access.
  - Restricted CORS origins to authorized production and development environments.
- **Supabase Oct 30 Data API Role Permissions**:
  - Applied explicit role grants (`GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO service_role`) across Supabase PostgreSQL tables to ensure seamless continuity through scheduled platform policy updates.

---

## [2.9.2] - 2026-10-18

### Added
- **Dynamic Live-Roster 33-Sheet KPI Workbooks (Backlog #88)**:
  - Upgraded the 33-sheet District KPI Excel generator to synthesize workbooks dynamically from the live `staff_directory` roster rather than static template files.
  - Guarantees 100% synchronization of staff names, designations, and clinical indicators across all 33 sheets.
- **Sub-Admin TA Prefill Delegated Permissions (Backlog #89)**:
  - Super Admins can delegate district prefill permissions to specific Sub-Admins via a new toggle in the admin suite.
  - Added real-time permission sync via `/admin/auth/me` so permissions take effect immediately without requiring re-login.
- **Strict Today's IST Submission Date Guard (Backlog #87)**:
  - Enforced backend validation requiring daily field report submissions to match the active IST calendar date, permanently preventing back-dated or future-dated records.
- **Staff Target Synchronization & UI Input Fix**:
  - Fixed frozen input fields in the Staff Details modal and unified monthly target persistence between the "Set Targets" matrix and the "Staff & PINs" modal.

---

## [2.9.1] - 2026-10-09

### Added
- **Travel Allowance "Save All Staff" Bulk-Save Engine (Backlog #79)**:
  - Added `POST /admin/ta/save-log-bulk` endpoint and `TaLogSaveBulkReq` schema supporting multi-staff batch persistence.
  - Added dynamic `"💾 Save All Staff (N)"` button in `TravelAllowanceModal.jsx` reflecting the real-time count of dirty tabs across the district roster.
  - Added `editedDrafts` in-memory state tracking to retain unsaved edits across visited staff tabs.
  - Added `handleSaveLogBulk` action in `useAdminTA.js`, forwarded via `AdminModals.jsx`.
- **All-or-Nothing Transactional Protection**:
  - Phase 1 upfront batch validation: validates staff existence, Sub-Admin district access, and record lock status (`validate_edit_permission`) across all entries before any write.
  - Immediate atomic rejection (HTTP 423 / 403 / 404) if any entry is locked or unauthorized, reporting the exact staff name and reason with zero rows written.
  - Single atomic PostgreSQL transaction context (`conn.cursor()` context manager) wrapping all roster upserts and daily log replacements with automatic rollback on any exception.
- **Multi-Staff Drilldown Tab Strip & Silent Auto-Saves (Backlog #74c & #79)**:
  - Top tab strip allowing rapid switching between staff members within a district drilldown.
  - Automatic silent background saving on tab switch (switching from Staff A to Staff B immediately saves Staff A).
  - Automatic silent background saving on drilldown modal close or "Back to Roster" navigation.
  - 45-second periodic debounce auto-save during continuous editing.

### Fixed
- **Staff Deactivate Multi-Click Race Fix (Backlog #78 - Bug A)**:
  - Resolved race condition where redundant post-mutation `fetchStaffList()` and `fetchDirectory()` calls clobbered optimistic local state back to stale values.
  - Held optimistic state authoritative upon HTTP 200 confirmation, retaining refetches strictly for failure-path reconciliation.
  - Added user-facing error toast alerts on toggle failure.
- **Soft-Delete Directory & Picker Leakage Elimination (Backlog #78 - Bug B)**:
  - Enforced `deleted_at IS NULL` filters in `get_staff_directory`, `get_staff_full_list`, `targets.py` target queries, and `master_ledger.py` target JOINs.
  - Permanently prevented soft-deleted personnel from appearing in active dropdowns, officer pickers, or target assignment grids.
- **Payroll & Financial Audit Integrity Exception**:
  - In `travel_allowance.py` (`get_ta_roster`), soft-deleted staff (`deleted_at IS NOT NULL`) are conditionally retained in current-month rosters if they recorded odometer readings or financial activity (`total_km > 0` or non-zero amounts), preserving historical expense reconciliation while excluding zero-activity accounts.
- **Substring Match Identity Collision Elimination (Backlog #76)**:
  - Removed risky `ILIKE %name%` substring matching across 6 authentication, lookup, and target locations to resolve identity collision vulnerabilities with Roman numeral suffixes (e.g. "I", "II") and common names.

---

## [2.9.0] - 2026-10-07

### Added
- **Relational Travel Allowance & Bike Log Subsystem**:
  - 4 normalized PostgreSQL relational tables: `travel_allowance_settings`, `travel_allowance_rosters`, `travel_allowance_daily_logs`, and `travel_allowance_permissions`.
  - Dynamic statewide reimbursement rate configuration (default ₹4.00/KM) controllable via Super Admin / Incharge modal.
  - Granular per-staff lifecycle status transitions (`DRAFT` → `SUBMITTED` → `APPROVED` / `REVERTED`).
  - Active 24-hour dispute window for frontline field officers on mobile profile card (`POST /fo/ta/dispute`).
  - Privacy guard concealing calculated financial figures while rosters are under review.
  - Multi-sheet openpyxl Excel export (`GET /admin/ta/export-excel`) with dynamic `=SUM()` formulas and per-officer odometer audit sheets.
  - Statewide Travel Allowance Executive Dashboard (`TravelAllowanceTab.jsx`) with bento KPI cards, approval stage tracking, and cached statewide summary (`GET /admin/ta/statewide-summary`).

### Fixed
- **Attendance Radar District Normalization**:
  - Normalized lookup keys across Attendance Radar, resolving defaulter collisions in multi-word district names (e.g. Purba Champaran / East Champaran) without losing streak history.

---

## [2.8.6] - 2026-09-30

### Added
- **Unified Staff Target Synchronization**:
  - Synchronized target persistence across "Set Targets" and "Staff & PINs" admin suites.
  - Integrated monthly target input inside "Edit Staff Details" modal with instant dashboard refresh.
- **Resilient Master Table & Pacing Name Matching**:
  - Alias-resilient matching engine resolving naming variations across Detailed Master Table, Performance Cards, and Staff Pacing Radar.
- **Smart 12:00 PM Month-End Reporting Cutoff**:
  - Extended daily stealth cutoff to 11:00 AM IST on regular days, and provides an extended 12:00 PM (Noon) cutoff on Day 1 of every month for late month-end field reconciliation.

---

## [2.8.5] - 2026-09-29

### Added
- **17-Indicator 33-Sheet District KPI Excel Engine**:
  - Extended 33-sheet workbook generator across all sheets (Performance Sheet, Consolidated Sheet, and Daily Sheets 1st–31st) to support Differentiated TB Care (`DIFF TB`), Preventive Therapy Treatment (`TPT START`), and Presumptive TPT (`TPT PRESUMTIVE`).
- **Render 512MB RAM Anti-OOM Disk Spooling**:
  - Disk-spooled temporary archive generation (`tempfile.NamedTemporaryFile`), 750ms queue pacing between district workbooks, and deterministic garbage collection (`gc.collect()`) under concurrency semaphores.
- **Strict Sub-Admin RBAC Download Gates & Anti-Double-Tap Guards**:
  - Sub-Admin single-district download isolation with HTTP 403 enforcement.
  - Authenticated blob streaming (`authFetch`) with active spinners and disabled states.

---

## [2.8.4] - 2026-09-26

### Added
- **Bihar Statewide 4-Role Top Performers Studio**:
  - Full-width studio architecture featuring 4 clinical role cadres: Top Districts (DC), Top Field Officers & Hub Agents, Top Lab Technicians (LT), and Top SCT Agents.
  - Added Treatment Coordinators (TC) ranked on verified patient home visits.
  - Client-side 1200x1350 4-quadrant HD Canvas poster generator and 1-click formatted WhatsApp broadcasts.

---

## [2.8.3] - 2026-09-25

### Added
- **100% Native Bento Visual Flowcharts in FO Guide & Centralized Admin SOP**:
  - Responsive Bento Grid flowcharts with sequence badges (`1➔2➔3`), SVG flow connectors, tactical micro-cards, and pro-tip callouts across 10 FO chapters and 11 Admin SOP modules.
- **Retroactive Admin Inspection Remarks & Cross-Portal Leave Sync**:
  - Supervisor notes and 5-status leave overrides directly from Attendance Radar (`POST /admin/attendance/add-remark`).
- **Stealth 10:00 AM Reporting Cutoff**:
  - Unconditional cutoff routing reports submitted before 10:00 AM IST to previous calendar day with zero leakage to field officers.
- **Dual-Sheet Staff Attendance Excel Generator**:
  - Multi-officer attendance grid (Sheet 1) and detailed chronological duty log (Sheet 2) with concurrency semaphore.