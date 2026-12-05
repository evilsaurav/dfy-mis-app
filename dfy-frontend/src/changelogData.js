// changelogData.js - Application Release Notes & Update History
// High-performance client-side release log (Zero backend / Database load)

export const APP_VERSION = "2.9.14";
export const LAST_UPDATED_DATE = "05 Dec 2026";

export const CHANGELOG_ENTRIES = [
  {
    version: "v2.9.14",
    date: "05 Dec 2026",
    title: "Zero-OOM Stability, True +1 SQL Delta Sync, 3x Faster KPI Exports & Midnight Cloud Backups",
    badge: "Latest Release",
    badgeColor: "emerald",
    highlights: [
      "🛡️ Zero-OOM Render Stability Engine: Eliminated the 5-second WebSocket reconnect/task spin in realtime_sync, removed unused pandas from KPI workbook generation (-144.5 MB RAM), added bounded OrderedDict LRU caching (max 128 entries), and enabled periodic glibc malloc_trim(0) across both FO and Admin traffic.",
      "⚡ True +1 SQL-Direct Delta Sync: Admin logins after server cold starts now initialize mutation timestamps from live PostgreSQL and fetch only delta rows/deletions via SQL directly into IndexedDB without loading full months into Render RAM (with instant NO_CHANGE 0-DB-read refreshes).",
      "📊 3x Faster Pure OpenPyXL Exports: Converted Consolidated Report, State Summary, Cascade Alerts, Staff PINs, and Admin Audit Trail exports to pure openpyxl + fixed the staff_targets SQL join (East Champaran KPI generation cut from 196s to 65s).",
      "🚀 Single-Trip FO Profile & Offline Sync Protection: Consolidated /my-profile-stats into a single CTE SQL round-trip, skipped whole-district loads for 0-report FOs, clamped submission_count (1-2) to prevent 500 constraint errors on offline syncs, and added Attendance Radar Postgres date scalar hardening.",
      "🕛 Reliable 12:00 AM IST Automated Cloud Backups: Configured Supabase pg_cron + Vault + Edge Function backup-and-snapshot with same-day idempotency and CDN egress reduction, plus 1-year immutable Vercel Edge caching on static JS/CSS bundles."
    ],
    details: [
      {
        tag: "Zero OOM",
        color: "emerald",
        text: "Stopped 5s realtime loop leak, dropped unused pandas (~60 MB), added bounded LRU & periodic malloc_trim(0)."
      },
      {
        tag: "+1 Delta Sync",
        color: "indigo",
        text: "SQL-Direct incremental records + audit deletion tombstones preserve Admin IndexedDB across server restarts."
      },
      {
        tag: "FO Speed & Safety",
        color: "teal",
        text: "Single-CTE /my-profile-stats, 0-report guard, and chk_dfr_submission_count 500 error prevention."
      },
      {
        tag: "Auto Backup",
        color: "amber",
        text: "pg_cron 12:00 AM IST trigger with Edge Function offload and Vercel immutable asset caching."
      }
    ]
  },
  {
    version: "v2.9.13",
    date: "12 Nov 2026",
    title: "3-Month 75% Cohort Tracker (DFY + Nikshay), Phone +1 Delta Sync & Full-Screen Modal Fixes",
    badge: "Stable Release",
    badgeColor: "slate",
    highlights: [
      "📊 FO 3-Month 75% Indicator Cohort Tracker: Live 3-month compliance card in the Pending tab tracking HIV/DM, UDST, DBT, and Contact Tracing against the 75% target (Math.ceil(Notified * 0.75)) using combined DFY MIS OR Nikshay Verified Portal data and cross-month follow-up matching.",
      "⚡ Phone Storage & +1 Delta Sync: 3-month patient cohort state is persisted locally in IndexedDB (fo_cohort_3m_cache), updates optimistically (+1) on every report submit even offline, and syncs only incremental changes via since cursor.",
      "🩺 Admin 75% Cohort (3M) Tab & FO Inspector Parity: Dedicated District & FO Compliance Matrix tab (Super Admin + Sub-Admin RBAC scoped) with pending patient drill-down & WhatsApp Coaching list, plus an embedded 1:1 live 3-month card inside FoInspectorModal.",
      "🖥️ Reports Studio & FO Inspector Modal Sizing Fix: Expanded modals to 94vh viewport with shrink-0 headers/footers and min-h-0 scroll bodies so District KPI Excel selection and FO Cohort cards never clip on laptop screens."
    ],
    details: [
      {
        tag: "75% Cohort Math",
        color: "emerald",
        text: "Combines DFY MIS entries OR Nikshay portal flags across cross-month follow-ups; counts exact Ceil(N x 0.75) target per month."
      },
      {
        tag: "Offline +1 Sync",
        color: "indigo",
        text: "IndexedDB + NO_CHANGE/DELTA/FULL cursor sync keeps mobile bandwidth minimal while working 100% offline."
      },
      {
        tag: "Admin Governance",
        color: "teal",
        text: "Strict Sub-Admin allowed_districts RBAC enforcement with HTTP 403 isolation and automatic cache invalidation."
      },
      {
        tag: "UI Polish",
        color: "amber",
        text: "Eliminated flexbox compression bugs in FoInspectorModal and ReportsStudioModal for smooth full-height visibility."
      }
    ]
  },
  {
    version: "v2.9.12",
    date: "09 Nov 2026",
    title: "Tactile Admin Login Feedback, FO TA Month Breakdown & Deduction Transparency Suite",
    badge: "Stable Release",
    badgeColor: "slate",
    highlights: [
      "🔄 Tactile Admin Login Feedback: Enter Admin Portal button now morphs with a rotating SVG spinner and disabled input locks, providing immediate visual feedback and anti-double-tap safety.",
      "📋 FO Travel Allowance 1-Month Breakdown: Field Officers can now inspect full day-by-day travel kilometers, odometer readings, visited locations, and duty remarks directly from the Profile tab.",
      "🔴 Prominent Red Deduction Banner: Any administrative deduction is highlighted in a high-visibility red callout showing exact deduction amount (-₹XX), supervisor reason, and Gross vs Net financial comparison.",
      "🔒 1-Month History Window Restriction: Full daily breakdown is strictly visible for the active and immediately preceding month; older records display an Archive Summary to preserve mobile performance.",
      "🛡️ Resilient Backend Fallback: When dedicated TA logs are empty, the backend automatically enriches daily kilometer feeds directly from daily field reporting tables."
    ],
    details: [
      {
        tag: "Admin Experience",
        color: "teal",
        text: "Interactive spinner and disabled input locks eliminate double taps on slow cellular networks."
      },
      {
        tag: "Financial Transparency",
        color: "rose",
        text: "Prominent red banners and clear deduction reasons give frontline staff 100% transparency into travel allowance calculations."
      },
      {
        tag: "Operational Scope",
        color: "amber",
        text: "1-month history window restriction keeps client-side memory lightweight while meeting audit requirements."
      },
      {
        tag: "Data Resilience",
        color: "indigo",
        text: "Backend auto-enrichment fallback guarantees complete daily kilometer visibility even before manual roster generation."
      }
    ]
  },
  {
    version: "v2.9.11",
    date: "01 Nov 2026",
    title: "Official Staff HR Master Dossier, Frontline Digital ID Card & Admin Dossier Suite",
    badge: "Stable Release",
    badgeColor: "slate",
    highlights: [
      "🪪 Official Frontline Digital ID Card: Introduced a sleek ~70px Quick-Access Pass Bar opening an immersive full-screen DFY Lanyard Badge with medical security styling, 35x45mm dashed photo placeholder, Employee ID (EP00021), official Mumbai Head Office address, and printable PVC-ready rendering.",
      "⚡ Stale-While-Revalidate Offline Phone Caching: Frontline staff ID credentials are saved directly to device storage, providing instant 0ms offline display during rural connectivity outages with low-bandwidth background sync.",
      "✏️ FO Self-Edit Contact & Emergency Info: Field Officers can update their mobile number, emergency blood group, and family emergency contact directly from the Profile tab with real-time badge synchronization.",
      "🏢 PostgreSQL HR Schema Expansion & Relieved Personnel Filter: Expanded staff_directory with 13 HR master columns, indexed on emp_no and phone; seeded 155 active working staff with strict canonical district matching and supervisor resolution.",
      "📋 Screen-Fitting Adaptive Admin Dossier Suite: Admins can inspect and edit complete personnel dossiers with an anchored fixed header and high-density 4-quadrant layout that eliminates vertical scrolling on desktop while adapting to mobile, backed by Sub-Admin district RBAC."
    ],
    details: [
      {
        tag: "Frontline Identity",
        color: "teal",
        text: "Frontline cadre now carry official digital credentials and printable PVC-ready ID badges for field credibility."
      },
      {
        tag: "Offline Resilience",
        color: "amber",
        text: "Zero-latency offline ID card access on field phones guarantees uninterrupted identification during remote village duty."
      },
      {
        tag: "Emergency Safety",
        color: "rose",
        text: "Emergency blood groups and family contacts are now instantly accessible during field travel and road emergencies."
      },
      {
        tag: "HR Governance",
        color: "indigo",
        text: "Staff directory transformed from basic names to a comprehensive, searchable human resources dossier with strict Sub-Admin RBAC."
      }
    ]
  },
  {
    version: "v2.9.10",
    date: "01 Nov 2026",
    title: "Nikshay Reconciler Auto-Detect Ingestion, Cumulative Ledger Aggregation & FO 1-Tap Calling",
    badge: "Latest Release",
    badgeColor: "emerald",
    highlights: [
      "📁 Unified Auto-Detect Upload Surface: Simplified the Nikshay Reconciler by removing manual month and district inputs; automatically detects diagnosis dates and canonical districts across single-month or multi-month dumps (e.g. Last 3 Months).",
      "🔒 Permanent Cumulative Ledger Aggregate Parity: Upgraded ledger queries to execute indexed PostgreSQL aggregation (COUNT(*) and FILTER (...)) micro-cached per district (300s TTL), reflecting exact statewide (27,000+) and district (1,300+ in Bhojpur) counts.",
      "📞 Frontline Direct 1-Tap Calling: Enriched all pending follow-up alerts with patient names and phone numbers from verified and sync grace registries (4,000+ alerts instantly populated), adding a 1-tap dialer and clipboard copy action.",
      "📱 WhatsApp Follow-Up List Enrichment: WhatsApp task share export now formats each patient with their name and phone number for immediate contact by field teams.",
      "🔍 Longitudinal Tracker Demographics Restoration: Fixed patient lookup to query patient_id (TEXT) first, preventing PostgreSQL BIGINT type aborts and restoring patient names and phone numbers across all tracker views."
    ],
    details: [
      {
        tag: "Frontline Efficiency",
        color: "emerald",
        text: "Field Officers can now call pending patients directly from their follow-up list without manually searching IDs."
      },
      {
        tag: "Reconciler UX",
        color: "indigo",
        text: "No more guessing target months or picking districts—just drag and drop the Nikshay export sheet."
      },
      {
        tag: "Data Integrity",
        color: "teal",
        text: "Cumulative Ledger now displays true aggregate statistics across the entire database collection."
      }
    ]
  },
  {
    version: "v2.9.9",
    date: "01 Nov 2026",
    title: "Nikshay Reconciler Quarterly Ingestion, High-Speed Monotonic Smart Merge & 3-Month Rolling Retention Prune",
    badge: "Previous",
    badgeColor: "slate",
    highlights: [
      "⚡ Multi-Month & Quarterly Dump Ingestion: Upgraded the Nikshay Reconciler to seamlessly ingest full quarterly reports spanning multiple months based on Spectrum_Diagnosis_Date, routing records into the cumulative ledger without duplication.",
      "🔒 High-Speed Batch Monotonic Smart Merge Engine: Replaced slow row-by-row updates with atomic PostgreSQL batch upserts (execute_values in 1,000 chunks). Verified indicators (HIV, DM, Bank DBT, UDST, Contact Tracing) now accumulate monotonically using boolean OR logic—never erasing previously validated clinical care.",
      "🧹 3-Month Rolling Retention Pruning with Google Drive Backup: Added a one-click pruning studio with dry-run preview and automated compressed Google Drive backup (.json.gz), keeping the PostgreSQL ledger and Render memory lean.",
      "🛡️ Low-Memory Projection & Concurrency Guard: Enforced 0-row header sniffing (nrows=0) and selective column projections (usecols), capped by an asyncio.Semaphore(1) guard that guarantees peak Python RAM remains strictly under 65 MB on 512 MB Render dynos.",
      "⏱️ Live Stopwatch & Dyno Processing Feedback: Introduced a real-time elapsed timer (⏱️ 00:15s...) and advisory ETA progress banner, providing field officers and admins clear reassurance during heavy 16,000-row file processing.",
      "🕒 Permanent Last Synced Status: Connected the modal header directly to the PostgreSQL nikshay_sync_runs audit table, permanently displaying the accurate IST timestamp and uploader."
    ],
    details: [
      {
        tag: "Data Integrity",
        color: "emerald",
        text: "Monotonic boolean OR updates ensure clinical indicators once verified on Nikshay are permanently preserved across dumps."
      },
      {
        tag: "Memory Hardening",
        color: "indigo",
        text: "Streaming projection and garbage collection keep RAM spikes virtually non-existent on constrained Render dynos."
      },
      {
        tag: "Database Hygiene",
        color: "teal",
        text: "3-month rolling retention prune automatically archives older records to Google Drive before batch deletion."
      }
    ]
  },
  {
    version: "v2.9.8",
    date: "31 Oct 2026",
    title: "Frontline Digest Child-Table Data Parity Engine, 3D Atmospheric Fusion & Work Metrics Deduplication",
    badge: "Previous",
    badgeColor: "slate",
    highlights: [
      "🛡️ Child-Table Resilient Aggregation Engine: Upgraded /fo/monthly-recap to prioritize verified patient IDs from report_kpi_entries over parent legacy counts, guaranteeing 100% exact parity with Profile Work Breakdown across past, present, and future months.",
      "💎 3D Atmospheric Corner Fade: Integrated an outer ambient glow halo (-inset-1.5 blur-xl) and multi-layered depth shadows, seamlessly fading the dark scorecard into the surrounding page canvas without harsh rectangular cutouts.",
      "🧹 Profile View Deduplication: Removed redundant legacy Work Breakdown card grid from MyProfileDashboard, establishing the Monthly Impact Digest as the single authoritative surface for all 30 clinical and mobility indicators.",
      "⚡ Zero-DB-Mutation Safety: Completely resolved indicator discrepancies with 100% non-destructive query-layer synthesis, preserving live database integrity with zero risk of data corruption."
    ],
    details: [
      {
        tag: "Data Parity",
        color: "emerald",
        text: "Ensures frontline officers and coordinators see identical notification and clinical counts across all profile and recap views."
      },
      {
        tag: "3D Design Polish",
        color: "indigo",
        text: "Atmospheric corner fade and ambient lighting merge the glassmorphic card naturally into the mobile dashboard."
      },
      {
        tag: "Production Safety",
        color: "teal",
        text: "Query-level resolution leaves all 7,200+ production reports and 100,000+ patient records completely untouched."
      }
    ]
  },
  {
    version: "v2.9.7",
    date: "31 Oct 2026",
    title: "Frontline Monthly Impact Digest, 30+ Performance Indicators Engine & FO Travel Allowance PIN Auth",
    badge: "Previous",
    badgeColor: "slate",
    highlights: [
      "✨ Consolidated Monthly Impact Digest: Introduced a modern Spotify-Wrapped style glassmorphic scorecard directly in the Field Officer Profile tab, showcasing monthly achievements, treatment linkages, and travel allowance.",
      "📊 30+ Performance Indicators Engine: Aggregates complete metrics across 5 clinical pillars: Clinical Case Finding (Notifications, Presumptive, Sputum Collection, CBNAAT Tests, HIV/DM, Culture DST), Treatment Adherence (FDC Patients, FDC Strips Dispensed, TPT Initiated, TPT Presumptive, Diff TB Care, Outcomes, Kits), Field Outreach (Face-to-Face Meetings, Contact Tracing, Home Visits, Follow-ups, Doctor/Chemist Visits), Digital Compliance (Bank DBT, KYC Documents, Aadhaar Face Auth, Signed Consents), and Mobility/TA (Active Days, Distance, Daily Average KM, Approved Rate, Net Payable).",
      "🔐 FO Mobile PIN Authentication for Travel Allowance: Resolved mobile 401 Unauthorized errors on TA endpoints (/fo/ta/monthly-summary, /fo/ta/dispute, /fo/monthly-recap) by enabling 4-digit PIN authentication against staff_directory without requiring Admin JWTs.",
      "🗓️ Multi-Month Retrospective Selector: Frontline officers can seamlessly switch between current and past 5 operational months with instant Redis micro-cached responses (<5ms latency).",
      "📲 1-Click WhatsApp Performance Bulletin: Formats and copies a comprehensive, emoji-bulleted summary with all 30 indicators ready to share in district coordination groups."
    ],
    details: [
      {
        tag: "Frontline Empowerment",
        color: "emerald",
        text: "Provides field staff transparent, motivational visibility into their monthly healthcare contributions and approved allowances."
      },
      {
        tag: "Mobile Auth Hardening",
        color: "indigo",
        text: "Allows field officers to securely check TA records using their mobile PIN while enforcing cross-district RBAC boundaries for supervisors."
      },
      {
        tag: "High-Performance Aggregation",
        color: "teal",
        text: "Micro-cached in Redis (TTL 300s) with sub-millisecond child table relational queries for FDC strips."
      }
    ]
  },
  {
    version: "v2.9.6",
    date: "31 Oct 2026",
    title: "Statewide Multi-District Staff Isolation & TA Prefill Cross-Contamination Guard",
    badge: "Previous",
    badgeColor: "slate",
    highlights: [
      "🛡️ Strict Multi-District Staff Isolation: Enforced canonical district filtering across all Travel Allowance endpoints (roster retrieval, prefill, single log save, and bulk log save). Staff sharing duplicate names across different districts in Bihar (e.g., Suraj Kumar in Jehanabad vs Nawada) are strictly isolated with zero cross-contamination.",
      "⚡ Canonical ID Normalization: Resolved staff identity using canonical staff directory primary keys instead of statewide name matching, ensuring prefill lookups and saved logs always bind to the officer's true district ledger.",
      "🧹 Database Audit & Self-Healing: Repaired mismatched roster records in PostgreSQL, cleared foreign contaminated remarks on daily field logs, and invalidated stale Redis cache keys."
    ],
    details: [
      {
        tag: "Cross-District Isolation",
        color: "emerald",
        text: "Ensures staff lookups in one district can never accidentally overwrite or prefill logs from another district."
      },
      {
        tag: "Data Integrity",
        color: "teal",
        text: "Automated identity resolution normalizes staff keys to canonical database IDs across single and bulk persistence paths."
      }
    ]
  },
  {
    version: "v2.9.5",
    date: "30 Oct 2026",
    title: "Sunday Roll-Forward Month-End Grace Period Engine, TA Prefill Visual Highlighting & 1-Click Snapshot Undo Revert",
    badge: "Maintenance",
    badgeColor: "indigo",
    highlights: [
      "🗓️ Sunday Roll-Forward Month-End Grace Period: When Day 1 of a month falls on a Sunday (official field weekly off), the month-end grace period automatically rolls forward to cover all of Sunday (Day 1) and Monday (Day 2) until 12:00 PM (Noon). Field officers can submit month-end Saturday reports on Monday morning without disruption.",
      "🎨 Travel Allowance Visual Prefill Highlighting: When coordinators trigger 'Prefill District from MIS', auto-calculated rows and amounts are immediately illuminated with distinct amber visual badges, giving coordinators 100% clarity on newly calculated versus previously saved entries before committing.",
      "↩️ 1-Click Snapshot Undo Revert Engine: Captured a pre-fill memory snapshot before applying calculations. If coordinators notice discrepancies, a dedicated 'Undo' button restores all staff logs to their exact pre-fill state with zero database pollution.",
      "💾 Unlocked 'Save All Staff' Persistence: The 'Save All Staff' action remains interactable whenever valid staff logs exist in the modal, allowing coordinators to persist district-wide logs whenever they choose.",
      "🏍️ Non-Destructive Meter Entry & Verified Lock Protection: Entering start/end odometer readings automatically calculates total KM without overwriting verified days, preserving locked audit records during district-wide prefetching."
    ],
    details: [
      {
        tag: "Grace Period Automation",
        color: "indigo",
        text: "Sunday roll-forward logic prevents reporting lockouts when the 1st of the month lands on an official weekly off."
      },
      {
        tag: "TA Visual Feedback",
        color: "teal",
        text: "Amber prefill badges and 1-click snapshot restore provide total transparency and control during monthly log compilation."
      },
      {
        tag: "Operational Reliability",
        color: "emerald",
        text: "Always-available Save All Staff persistence ensures district data can be saved at any step of the review process."
      }
    ]
  },
  {
    version: "v2.9.4",
    date: "27 Oct 2026",
    title: "High-Throughput PostgreSQL Batch Deduplication, Frontline PIN Vault Dots & Morphing Submission Micro-Interactions",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "⚡ High-Throughput PostgreSQL Batch Deduplication: Consolidated 90-day duplicate checking into a single bulk query and optimized child table writes with executemany bulk insertions, slashing database overhead during high-concurrency evening reporting spikes.",
      "✨ Frontline PIN Vault Typing Dots: Added animated visual indicator dots to the 4-digit PIN verification input on mobile, providing immediate tactile typing feedback to field workers in low-signal environments.",
      "🔘 Morphing Submission State Machine: Converted the final report submission button into a morphing state machine that displays loading spinners and disabled states, eliminating duplicate report submissions caused by rapid double-tapping.",
      "📱 Mobile Viewport & CSS Resiliency: Hardened mobile layouts against 100vh scrolling anomalies and notch safe-areas on budget Android smartphones used in rural operations."
    ],
    details: [
      {
        tag: "Database Performance",
        color: "indigo",
        text: "Single-query 90-day deduplication and executemany batch writes reduce database connection round-trips."
      },
      {
        tag: "Mobile Micro-Interactions",
        color: "teal",
        text: "Dynamic PIN indicator dots and morphing buttons deliver immediate visual response and prevent duplicate clicks."
      }
    ]
  },
  {
    version: "v2.9.3",
    date: "24 Oct 2026",
    title: "Enterprise Security Governance, Fail-Closed PIN Verification, Supabase Data API Role Grants & Executive Attribution Metadata",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🛡️ Admin Password Hash Sanitization: Stripped sensitive password_hash fields from all admin user serialization endpoints and API responses, enforcing strict principle-of-least-privilege data hygiene.",
      "🔒 Fail-Closed Offline PIN Verification: Hardened the frontline offline authentication pipeline to fail-closed on corrupted or missing vault entries, ensuring zero unauthorized access.",
      "🌐 Strict CORS & Environment Boundary Hardening: Restricted CORS origins exclusively to verified production and local development origins, rejecting arbitrary cross-origin requests.",
      "⚙️ Supabase Oct 30 Data API Policy Alignment: Configured explicit schema permissions and role grants across all tables in schema public to ensure full compatibility with Supabase's infrastructure upgrades.",
      "📑 Official Executive Attribution & Metadata Stamping: Dynamically stamped official author attribution metadata ('Designed & Developed by Saurav Kumar, State Data & Documentation Consultant, DFY Bihar') across all Report Studio and system Excel workbooks."
    ],
    details: [
      {
        tag: "Security Governance",
        color: "rose",
        text: "Complete sanitization of credentials and fail-closed authentication hardening across all API gates."
      },
      {
        tag: "Infrastructure Compatibility",
        color: "amber",
        text: "Explicit role grants ensure uninterrupted database connectivity across Supabase API policy updates."
      },
      {
        tag: "Executive Attribution",
        color: "emerald",
        text: "Subtle official stamps and document properties dynamically embedded into executive Excel exports."
      }
    ]
  },
  {
    version: "v2.9.2",
    date: "18 Oct 2026",
    title: "Live-Roster Dynamic 33-Sheet KPI Workbooks (Backlog #88), Sub-Admin TA Prefill Delegated Permissions (Backlog #89) & Strict IST Date Guard",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "📊 Dynamic Live-Roster KPI Generation (Backlog #88): Upgraded the 33-sheet District KPI Excel generator to synthesize workbooks dynamically from the live staff_directory roster instead of static templates, guaranteeing 100% staff name and designation synchronization across all sheets.",
      "🔑 Sub-Admin TA Prefill Delegated Permissions (Backlog #89): Super Admins can delegate district prefill permissions to specific Sub-Admins via a new toggle in the admin suite, with immediate real-time permission sync via /admin/auth/me.",
      "🕒 Strict Today's IST Submission Date Guard (Backlog #87): Enforced backend validation requiring daily field reports to match the active IST calendar date, permanently eliminating back-dated or future-dated submission anomalies.",
      "🎯 Staff Target Synchronization & Freeze Fix: Fixed input freezing in the Staff Details modal and unified target persistence between the Set Targets matrix and Staff & PINs admin tool."
    ],
    details: [
      {
        tag: "Dynamic Excel Architecture",
        color: "indigo",
        text: "Live roster synthesis replaces fragile static templates, ensuring 33-sheet KPI workbooks match current field staff."
      },
      {
        tag: "Delegated RBAC",
        color: "teal",
        text: "Granular sub-admin permission management allows controlled delegation of district-wide prefill operations."
      },
      {
        tag: "Date Integrity",
        color: "emerald",
        text: "Server-side IST calendar validation ensures strict daily submission compliance without date tampering."
      }
    ]
  },
  {
    version: "v2.9.1",
    date: "09 Oct 2026",
    title: "Travel Allowance Multi-Tab Bulk-Save Engine, All-or-Nothing ACID Transactions & Staff Soft-Delete Lifecycle Hardening",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "💾 Travel Allowance 'Save All Staff' Bulk-Save Engine (Backlog #79): Deployed atomic bulk-save endpoint (POST /admin/ta/save-log-bulk) and 'Save All Staff (N)' button in the multi-tab drilldown modal, allowing coordinators to edit multiple staff tabs and persist all changes across the district in a single operation.",
      "🛡️ All-or-Nothing ACID Transactional Semantics: Validates permissions, district scope, and lock status for all staff entries upfront before committing any writes. If any entry is locked (HTTP 423) or invalid, the entire batch is rejected with zero database mutations, rolled back atomically via PostgreSQL connection context.",
      "⚡ Multi-Tab Dirty-State Tracking & Silent Auto-Saves (Backlog #74c & #79): Introduced unified staff tab strip with unpersisted draft tracking (editedDrafts). Retains seamless background auto-saving on tab switches, drilldown modal close/back navigation, and periodic 45-second debounce.",
      "👥 Staff Deactivate Multi-Click Race Fix (Backlog #78 - Bug A): Resolved race condition where redundant post-mutation refetches raced with server cache invalidation and clobbered optimistic local state back to stale values. Made optimistic state authoritative on success with explicit error toast feedback on failures.",
      "🧹 Soft-Delete Directory & Picker Leakage Elimination (Backlog #78 - Bug B): Enforced deleted_at IS NULL filtering across staff directory, staff lists, target selectors, and master ledger queries, permanently preventing soft-deleted staff from leaking into active assignment grids and pickers.",
      "⚖️ Payroll & Financial Audit Integrity Exception: Soft-deleted staff are dynamically retained in the current month's TA roster if and only if they have recorded odometer readings or financial activity (total_km > 0 or non-zero amounts), guaranteeing complete reimbursement auditability while excluding zero-activity accounts.",
      "🔒 Substring Match Identity Collision Elimination (Backlog #76): Removed ILIKE substring matching across 6 authentication, lookup, and target locations to resolve identity collision vulnerabilities with Roman numeral suffixes and common names."
    ],
    details: [
      {
        tag: "Travel Allowance Bulk Engine",
        color: "indigo",
        text: "Atomic all-or-nothing multi-tab bulk persistence with upfront batch validation and single PostgreSQL transaction rollback."
      },
      {
        tag: "Staff Lifecycle & Soft-Delete",
        color: "teal",
        text: "Strict deleted_at IS NULL isolation across directories and targets with authoritative optimistic UI state."
      },
      {
        tag: "Payroll Audit Integrity",
        color: "emerald",
        text: "Conditional TA roster retention guarantees historical travel expense reconciliation for departed personnel."
      },
      {
        tag: "Security Hardening",
        color: "amber",
        text: "Exact-match identity resolution eliminates substring collision vulnerabilities across authentication gates."
      }
    ]
  },
  {
    version: "v2.9.0",
    date: "07 Oct 2026",
    title: "Relational Travel Allowance & Bike Log Engine (PostgreSQL), Super Admin Dynamic Rate Management, Multi-Sheet Excel Studio & Attendance Radar Normalization",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🏍️ Relational Travel Allowance (TA) Engine: Deployed an enterprise-grade, PostgreSQL-backed Travel Allowance subsystem with 4 relational tables (travel_allowance_settings, travel_allowance_rosters, travel_allowance_daily_logs, and travel_allowance_permissions) ensuring zero data loss and strict ACID compliance.",
      "⚙️ Dynamic Rate Management (₹4.00/KM Default): Super Admins and Main Incharges can configure and update the statewide reimbursement rate dynamically via a dedicated admin modal control, automatically invalidating caches and applying to subsequent roster calculations.",
      "🔒 Granular Per-Staff Status & 24h Dispute Window: Replaced all-or-nothing district locking with granular per-staff lifecycle transitions (Draft → Submitted → Approved / Reverted). Approved records are strictly locked against modification, giving Field Officers an active 24-hour window to review and raise disputes directly from their mobile profile.",
      "📊 Multi-Sheet Openpyxl Excel Export: Integrated an executive multi-sheet Excel generator producing TA_<district>_<month>.xlsx with Sheet 1 Executive District Summary (featuring dynamic =SUM() formulas) and Sheets 2..N containing individual staff daily travel logs.",
      "🛡️ Super-Admin Pre-fill Permission Gate: Implemented a security gate allowing Super Admins to authorize specific Sub-Admins to pre-fill district logs from daily field reports, while restricting unauthorized coordinators.",
      "📡 Attendance Radar District Normalization: Normalized district lookup keys across the Attendance Radar, resolving defaulter collisions in multi-word districts (e.g. Purba Champaran / East Champaran) without losing streak history."
    ],
    details: [
      {
        tag: "Travel Allowance Architecture",
        color: "indigo",
        text: "Normalized PostgreSQL relational schema with foreign-key cascade protection and strict transactional persistence."
      },
      {
        tag: "Workflow & RBAC",
        color: "teal",
        text: "Granular per-staff review states (Pass, Revert, Unlock) with privacy guards hiding unapproved amounts from frontline officers."
      },
      {
        tag: "Export Studio",
        color: "emerald",
        text: "High-density openpyxl multi-sheet workbook generation with executive summary and per-officer odometer audit sheets."
      },
      {
        tag: "Attendance Radar Fix",
        color: "amber",
        text: "Canonical district normalization eliminates multi-word naming mismatches in real-time defaulter monitoring."
      }
    ]
  },
  {
    version: "v2.8.6",
    date: "30 Sep 2026",
    title: "Staff Target Synchronization Across Admin Tools, Resilient Master Table Matching & Smart 12 PM Month-End Reporting Cutoff",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🎯 Unified Staff Target Synchronization: Synchronized staff target persistence across 'Set Targets' and 'Staff & PINs' admin suites. Target mutations now atomically write both month-scoped documents and general fallback documents with full cache invalidation.",
      "👥 Staff & PINs Target Management: Added a dedicated Monthly Target input field inside the 'Edit Staff Details' modal, allowing supervisors to adjust designations, PINs, and monthly targets in a single unified form with automatic real-time dashboard refresh.",
      "🔗 Resilient Master Table & Pacing Matching: Replaced rigid canonical matching with an alias-resilient matching engine, seamlessly linking field names and designations (e.g. Vinay Prakash ↔ Vinay Kumar / LT in Muzaffarpur) without dropping to default 50.",
      "⏱️ Smart Month-End Reporting Cutoff: Enhanced the daily stealth cutoff to 11:00 AM IST on regular days, and extended the cutoff to 12:00 PM (Noon) on the 1st of every month for comprehensive month-end field reconciliation.",
      "🛡️ Zero-Leakage Privacy & Cost Protection: Preserved strict 7:00 PM evening deadline messaging in the frontline mobile app with zero leak of internal grace cutoffs, while keeping Database reads and writes at zero additional cost."
    ],
    details: [
      {
        tag: "Target Architecture",
        color: "indigo",
        text: "Dual-write synchronization guarantees targets are instantly accessible by month-scoped queries and historical fallback engines."
      },
      {
        tag: "Admin Suite UX",
        color: "teal",
        text: "Staff & PINs modal combines PIN reset, designation changes, and monthly target updates in one fast atomic operation."
      },
      {
        tag: "Data Integrity",
        color: "emerald",
        text: "Resilient name matching eliminates fallback drops in Detailed Master Table, Performance Cards, and Staff Pacing Radar."
      },
      {
        tag: "Reporting Grace",
        color: "amber",
        text: "Special 12:00 PM Noon closing grace on day 1 ensures all late month-end reports map accurately to the closing month."
      }
    ]
  },
  {
    version: "v2.8.5",
    date: "29 Sep 2026",
    title: "17-Indicator 33-Sheet District KPI Excel Engine, Render Anti-OOM Disk Spooling & Strict RBAC Download Security",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "📊 17-Indicator District KPI Excel Architecture: Extended the 33-sheet workbook generator across all sheets (Performance Sheet, Consolidated Sheet, and Daily Sheets 1st–31st) to support 3 new clinical indicators: Differentiated TB Care (DIFF TB), Preventive Therapy Treatment (TPT START), and Presumptive TPT (TPT PRESUMTIVE).",
      "🛡️ Render 512MB RAM Anti-OOM Engine: Completely eliminated in-memory bulk ZIP buffers by introducing disk-spooled temporary archive generation (tempfile.NamedTemporaryFile), 750ms queue pacing between district workbooks, and deterministic garbage collection (gc.collect()) under concurrency semaphores.",
      "🔒 Strict Sub-Admin RBAC Download Gates: Enforced district isolation security across all KPI endpoints (HTTP 403 Forbidden). Sub-admins can only download workbooks for their assigned districts, and bulk ZIP bundling is strictly restricted to multi-district coordinators and Super Admins.",
      "🚫 Anti-Double-Tap & Concurrency Guards: Replaced fragile window.open triggers with authenticated authFetch blob streaming inside try...finally blocks, locking download buttons (disabled, spinner, and loading text) until downloads complete to prevent duplicate server tasks.",
      "📑 Dynamic Formula & Shifted Cohort Preservation: Automatically shifted cohort breakdown columns (HIV, UDST, Contact Tracing) to columns 22–27 on the Performance Sheet and updated dynamic =SUM() formulas on the Grand Total row with zero template corruption.",
      "🏆 Statewide Top Treatment Coordinators (TC) Showcase: Integrated Top Treatment Coordinators into the Bihar Statewide Top Performers Studio, ranking TC staff on verified patient home visits with dedicated showcase cards, 5-tier WhatsApp broadcasts, and HD 1200x1850 6-panel poster canvas generation."
    ],
    details: [
      {
        tag: "KPI Architecture",
        color: "indigo",
        text: "Full 17-indicator clinical parity across 22 district workbooks, covering daily logs, left-wing patient cluster tracking, and right-wing staff breakdowns."
      },
      {
        tag: "Memory & Performance",
        color: "teal",
        text: "Disk-spooled zip generation and 750ms pacing keep Render RAM usage safely below 150MB during full statewide 22-district exports."
      },
      {
        tag: "Security & RBAC",
        color: "rose",
        text: "Backend and frontend authorization gates guarantee cross-district isolation and restrict heavy bulk exports to authorized state coordinators."
      },
      {
        tag: "UX Reliability",
        color: "emerald",
        text: "Blob-based stream downloads with anti-double-tap locking eliminate browser timeout glitches and redundant requests."
      },
      {
        tag: "Top Performers Studio",
        color: "amber",
        text: "Treatment Coordinators are recognized statewide based on direct patient household visits, completing the 5-cadre clinical recognition matrix."
      }
    ]
  },
  {
    version: "v2.8.4",
    date: "26 Sep 2026",
    title: "FO Profile Honors & Badges Showcase, HD Shareable Card Studio, 4-Role Statewide Leaderboard & Full-Width Layout",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🌟 Field Officer Profile Honors & Badges Showcase: Unlocked 4 dynamic clinical achievement badges (Target Achiever, Punctuality Streak, Cascade Champion, and Field Trail Blazer) recognizing field dedication across milestone tiers with zero performance overhead.",
      "📲 HD Shareable Achievement Card Studio: Frontline officers can now launch an interactive achievement card studio featuring live preview, 1080x1350 HD Canvas PNG download, and 1-click WhatsApp celebration messaging.",
      "🏆 Full-Width Admin Dashboard Restructure: Replaced cramped side-by-side analytics with a full-width Bihar Statewide Top Performers Studio at the top followed by a spacious full-width Daily Progression Trend chart below.",
      "🎖️ 4-Role Statewide Leaderboard & Poster Generator: Expanded top performers into 4 clinical disciplines—Districts (DC Target %), Field Officers & Hub Agents (with distinct amber badges), Lab Technicians (Tests), and SCT Agents (Sputum Collections)—with integrated 4-tier Canvas poster download and WhatsApp broadcasts.",
      "⚡ Dynamic Staff Designation Mapping & Cache Eviction: Integrated real-time designation lookups from staff directory with instant multi-cache invalidation upon role updates, seamlessly shifting staff between specialized leaderboard buckets.",
      "🏥 Official Doctors For You Branding: Unified visual branding with the official Doctors For You logo integrated across web app headers, admin navigation, login cards, PWA app icons, and favicons."
    ],
    details: [
      {
        tag: "FO Gamification",
        color: "amber",
        text: "Dynamic milestone badges reward top field performers, consistency streaks, clinical cascade completion, and travel diligence."
      },
      {
        tag: "Achievement Studio",
        color: "teal",
        text: "Client-side 1080x1350 canvas card generator enables officers to export crisp, branded recognition cards for team celebrations with 0% server load."
      },
      {
        tag: "Admin Layout",
        color: "indigo",
        text: "Full-width layout gives executive visibility to statewide top performers across all 4 frontline healthcare cadres and full 30-day progression trends."
      },
      {
        tag: "Branding & Cache",
        color: "emerald",
        text: "Official DFY identity across all viewports and instant leaderboard cache invalidation guarantee consistent, real-time reporting."
      }
    ]
  },
  {
    version: "v2.8.3",
    date: "25 Sep 2026",
    title: "Stealth 10 AM Cutoff Engine, Deactivated Staff Roster Defense, Master Cohort Docs & 100% Native Bento Flowcharts",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "⏰ Stealth 10:00 AM Reporting Cutoff & Next-Day Morning Radar Badge: Submissions completed before 10:00 AM IST are unconditionally attributed to yesterday (D-1), preventing early-morning catch-up entries from skewing current day attendance, and tagged with prominent '⏰ Next day morning HH:MM AM' badges in Attendance Radar.",
      "📊 Dual-Sheet Staff Attendance Excel Export with Morning Notes: Sheet 1 daily roster automatically flags next-day morning submissions in the remarks column ('Submitted next morning (HH:MM AM)') with zero server RAM spike.",
      "🛡️ Deactivated Staff Consonant-Collapsed Defense: Dual-layer normalization (consonant-collapsing regex replace(/(.)\\1+/g, '$1') and direct staffList status lookup) permanently shields Sitamarhi and all 22+ districts from inactive staff appearing in chronic defaulters due to phonetic name variations.",
      "📑 Master Table Documents Column Cohort Breakdown: Enriched Documents column with real-time Current Month vs Previous Month cohort split ('C:X | P:Y'), fully reactive to the 3-way cohort switch and multi-column sorting.",
      "🧩 100% Native Bento Visual Flowcharts: Overhauled all FO Help Guide chapters and Centralized Admin SOP modules into modern, responsive Bento Visual Flowcharts featuring sequence badges (1➔2➔3), SVG arrows, status chips, and zero-clutter tactical callouts."
    ],
    details: [
      {
        tag: "Attendance Engine",
        color: "amber",
        text: "Unconditional 10:00 AM IST cutoff guarantees that early-morning catch-up reports map to the previous day's duties with distinct next-day morning badges."
      },
      {
        tag: "Staff Lifecycle",
        color: "rose",
        text: "Consonant-collapsed key matching ensures soft-deleted and transferred officers never ghost into chronic defaulter streaks, regardless of spelling differences."
      },
      {
        tag: "Cohort Analytics",
        color: "indigo",
        text: "Documents section now separates new monthly notifications from backlog document collection, harmonized with Tests, HIV/DM, and Contact Tracing."
      },
      {
        tag: "Bento Visual SOPs",
        color: "teal",
        text: "Full bento conversion across FO mobile and Centralized Admin SOPs delivers visual, step-by-step operational clarity with zero cutoff leakage."
      }
    ]
  },
  {
    version: "v2.8.2",
    date: "25 Sep 2026",
    title: "Dual-Sheet Staff Attendance Export, Retroactive Admin Remarks, Direct Patient 1-Tap Calling & Visual Bento SOPs",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "📊 Dual-Sheet Staff Attendance (.xlsx) Workbook: Added executive attendance export featuring Sheet 1 (Consolidated Monthly Matrix with color-coded Present/Leave/Absent cells, totals & percentages) and Sheet 2 (Detailed Activity Log with doctor visits, patient interventions & travel KM), backed by a 1-second sequential queue preventing Render server spikes.",
      "✏️ Retroactive Admin Inspection Remarks & Overrides: State & Sub-Admins can now add supervisor remarks and modify attendance status (Present, Medical Leave, Casual Leave, Official Duty, Absent) for any past or current day directly from Attendance Radar, syncing instantly to Field Officer calendars.",
      "📞 Direct Patient Contact Integration & 1-Tap Calling: Enriched Nikshay Reconciler and Patient Journey Tracker with patient name, phone number, direct 1-tap dialer (tel: link), and copy-to-clipboard button across FO mobile and Admin dashboard views.",
      "📢 WhatsApp Bulletin Aggregation Hardening: Rebuilt daily attendance broadcast generator with canonical district matching and reactive preview, ensuring accurate district grouping and zero missing staff across spelling variations.",
      "🧩 Native Bento Visual Flowcharts: Integrated modern responsive Bento diagrams into FO Guide and Admin SOP illustrating the daily reporting lifecycle, patient calling journey, attendance color codes, and reconciler workflows.",
      "⏰ Form Submission Time IST Formatter: Fixed 12-hour AM/PM formatting for accurate duty timestamps."
    ],
    details: [
      {
        tag: "Staff Attendance Export",
        color: "emerald",
        text: "Dual-sheet Excel generation delivers a complete monthly matrix and granular activity audit with sequential queue pacing and zero memory spikes."
      },
      {
        tag: "Retroactive Remarks",
        color: "indigo",
        text: "Admins can attach inspection remarks and status overrides to past dates with live reflection in FO Profile calendar rosters."
      },
      {
        tag: "Direct Patient Connect",
        color: "teal",
        text: "1-tap phone dialer and quick-copy phone cards accelerate field follow-up calls and DBT bank account resolution."
      },
      {
        tag: "Visual Bento SOPs",
        color: "purple",
        text: "Interactive bento flowcharts provide clear visual operating procedures for field officers and administrative coordinators."
      }
    ]
  },
  {
    version: "v2.8.1",
    date: "23 Sep 2026",
    title: "Sub-Admin Sync Accuracy, PWA Cache Purge, Mobile Attendance Radar & FDC Medicine Rationing",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🔄 Bulletproof Sub-Admin Monthly Sync: Eliminated exact working_place index constraints in favor of date-range queries and in-memory canonical district resolution, guaranteeing zero dropped records across district spelling variations.",
      "🛡️ Guarded Statewide Disk Snapshots: Prevented Sub-Admin single-district queries from overwriting statewide disk backup caches, isolating district scopes completely.",
      "⚡ Zero-Stale PWA Cache Invalidation: Configured strict no-cache/no-store Cache-Control headers on Vercel for sw.js and index.html, with automatic registration update polling on load and visibilitychange.",
      "📱 Attendance Radar Mobile Ergonomics: Overhauled mobile radar modal with flex-col constraints, dynamic max-h-[85vh] viewport scaling, and touch-optimized tab scrolling, eliminating viewport clipping on Android/iOS.",
      "💊 FDC Medicine Rationing & Custom Strips: Added granular strip rationing controls and partial strip distribution support to accurately track TB blister packs down to individual tablets."
    ],
    details: [
      {
        tag: "Data Integrity",
        color: "teal",
        text: "Canonical district matching prevents record dropping and disk snapshot pollution for Sub-Admin district scopes."
      },
      {
        tag: "PWA Deployment",
        color: "emerald",
        text: "Direct cache bypassing and aggressive service worker update triggers ensure field workers instantly run the latest app code."
      },
      {
        tag: "Mobile UX",
        color: "purple",
        text: "Constrained layout structures prevent Attendance Radar modals from being pushed offscreen on smaller mobile viewports."
      },
      {
        tag: "Logistics",
        color: "indigo",
        text: "Enhanced FDC allocation mechanics support weight-banded and partial strip distribution without data loss."
      }
    ]
  },
  {
    version: "v2.8.0",
    date: "22 Sep 2026",
    title: "Attendance Radar Leaves, Staff Active/Inactive Lifecycle, FO Target Pacing Command Card & Declared Holidays Engine",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🌴 Attendance Radar 1-Click Leave Management: Added instant leave marking and restoration modal in Attendance Radar. Staff on leave are moved to a dedicated 'On Leave (N)' tab with purple badging and custom absence remarks.",
      "📱 WhatsApp Summary Leave Exclusion: Daily Attendance WhatsApp digest generator now excludes staff marked on leave from the 'Missing' section and categorizes them under a dedicated '🌴 Chhuti Par (On Leave)' block.",
      "👥 Staff Active/Inactive Lifecycle & Cutoff Isolation: Administrators can deactivate inactive/transferred staff with a single click. Deactivated staff are excluded from attendance rosters from their deactivation date forward, while fully preserving all historical reports, past monthly rollups, and audit trails.",
      "🔒 Hardened Inactive PIN Verification Lockout: Inactive staff accounts are strictly barred from logging in or submitting daily reports via /verify-pin, returning a clear Hindi advisory message.",
      "🎯 Field Officer Target Pacing Command Card: Re-engineered FO Profile tab with a modern glassmorphic Field Command Card featuring dual-track circular progress rings, working days countdown, remaining target volume, and daily run-rate velocity vs recovery velocity.",
      "🗓️ Dynamic Declared Holidays & Sunday Engine: Pacing engine accurately eliminates Sundays and syncs declared government holidays from the backend (/admin/pacing/settings), ensuring realistic daily run-rate targets.",
      "🛡️ Enterprise Sub-Admin RBAC Hardening: Cross-district isolation enforced across all leave marking, leave unmarking, and staff deactivation endpoints, preventing cross-district data tampering."
    ],
    details: [
      {
        tag: "Attendance & Leaves",
        color: "purple",
        text: "1-click leave tagging, dedicated On-Leave radar tab, and WhatsApp digest auto-exclusion keep attendance tracking clean and operational without falsely penalizing absent staff."
      },
      {
        tag: "Staff Lifecycle",
        color: "indigo",
        text: "Active/Inactive status toggling with precise date cutoff isolation (inactive_since) ensures historical integrity of past reports while decluttering current rosters."
      },
      {
        tag: "Performance Velocity",
        color: "emerald",
        text: "FO Command Card equips field workers with actionable pacing insights, run-rate velocity, and Sunday/holiday-adjusted target forecasting directly on mobile."
      },
      {
        tag: "Security & RBAC",
        color: "teal",
        text: "Strict Sub-Admin authorization gates and PIN lockout prevent unauthorized modifications and obsolete report submissions across all 22+ districts."
      }
    ]
  },
  {
    version: "v2.7.6",
    date: "21 Sep 2026",
    title: "Unified Health-Tech Modern UI, Sticky Category Pills, Direct Number Pad & Dynamic Future-Proofing",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🎨 Unified Health-Tech Design System: Harmonized all conflicting gradients across Header, Login Card, PWA Install Banner, and Modals into a sleek Emerald/Teal + Slate medical theme with soft rounded-2xl cards and frosted glass (backdrop-blur-md).",
      "🧭 Sticky Category Quick-Jumping Pills: Added a horizontal quick-scroll pill bar below the Live Session Tally HUD (👤 Patient, 🧪 Testing, 🏠 Visits, 💊 FDC / Logistics, ⭐ Special, 🩺 Doctors, 📝 Remarks) with auto-scroll and auto-accordion expansion.",
      "📱 Direct Numeric Touch Keypad: Enforced inputMode=\"numeric\" and pattern=\"[0-9]*\" across Patient ID, PIN, Weight, and Tracker inputs to directly open the large mobile dialpad.",
      "🔢 Smart 9-Digit Live Formatter & Badge: Real-time visual progress counter inside IdBucket ([ 7 / 9 digits ] ➔ [ ✓ Ready (9 Digits) ]) preventing manual digit counting.",
      "🛡️ Centralized Future-Proof Patient ID Architecture: Centralized VALID_PATIENT_ID_CONFIG ensuring 100% typo protection today while enabling 1-line app-wide migration when NTEP rolls out 10-digit IDs.",
      "📅 Dynamic IST Year Rollover Safety: Bound all calendar date computations to new Date().getFullYear() ensuring seamless Jan 1st rollovers without manual code updates.",
      "📖 Accurate Pending Interventions SOP: Updated FO Guide Topic 4 to accurately explain the Pending Interventions Action Center, 1-tap autofill, and WhatsApp export."
    ],
    details: [
      {
        tag: "Mobile Ergonomics",
        color: "teal",
        text: "Direct numeric dialpads and sticky category quick-jumping pills eliminate scrolling fatigue and keyboard mode switching for Field Officers in Bihar."
      },
      {
        tag: "Design System",
        color: "emerald",
        text: "Cohesive health-tech visual language featuring tactile button presses (active:scale-[0.98]), frosted glass cards, and removable tag chips."
      },
      {
        tag: "Future-Proofing",
        color: "indigo",
        text: "Centralized ID validation architecture and dynamic IST calendar math protect the platform from year boundary crashes and format migrations."
      }
    ]
  },
  {
    version: "v2.7.5",
    date: "21 Sep 2026",
    title: "Interactive Field Officer User Manual, Searchable Guide & Admin/Sub-Admin SOP Guide",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "📚 Comprehensive FO Field Manual: Transformed Tab 5 (Guide) into an interactive 7-topic manual with collapsible accordion cards and instant search filter.",
      "📝 Step-by-Step Reporting SOP: Clear instructions for daily field submission, WhatsApp multi-paste trick, and indicator distinctions.",
      "🚨 Duplicate Notification & Repeat Visit Guidance: Ground explanations of Red Strict Block modal vs Amber Repeat Visit confirmation modal.",
      "📶 Offline & Zero-Loss Sync Protocol: Complete guide on no-network submission, IndexedDB encryption, and auto-sync.",
      "⏱️ 24-Hour Self-Correction Manual: Step-by-step instructions on fixing typos in Profile tab before 24h admin lock.",
      "📘 Enhanced Admin & Sub-Admin SOP Guide: Added dedicated chapters on Duplicate Radar 1-Click Repair, 33-Sheet KPI Excel reports, and Super Admin vs Sub-Admin RBAC boundaries."
    ],
    details: [
      {
        tag: "FO Manual",
        color: "teal",
        text: "Interactive 7-topic accordion guide with instant search bar, field tips, and dosage charts in Hindi/Hinglish for effortless field reference."
      },
      {
        tag: "Admin SOP",
        color: "indigo",
        text: "Comprehensive operating procedures covering 1-click duplicate auto-repair, statewide KPI generation, and Sub-Admin cross-district isolation."
      }
    ]
  },
  {
    version: "v2.7.4",
    date: "21 Sep 2026",
    title: "Multi-Tier Duplicate Notification Prevention, Offline IndexedDB Registry, Interactive Modals & Sub-Admin RBAC 1-Click Repair Suite",
    badge: "Previous Stable",
    badgeColor: "slate",
    highlights: [
      "🛡️ Strict Duplicate Notification Prevention: TB Notifications are strictly unique per patient across the entire active treatment period (90 days). Repeat notifications for previously reported IDs are completely blocked.",
      "📴 Offline Local District Registry (IndexedDB): Pre-caches 90-day district notifications locally on mobile devices for instant 0ms offline duplicate detection in remote villages with zero connectivity.",
      "🚨 Red Strict Block Modal: Explains that TB notifications are unique to initial diagnosis and halts submission of repeat IDs in mobile reporting form.",
      "⚠️ Amber Interactive Confirmation Modal: Prompts Field Officers when adding repeat entries to other clinical indicators (Home Visits, FDC, DBT, Follow-up), requiring explicit confirmation before addition.",
      "🛡️ Server Ingestion Auto-Pruning: /submit-daily-report safely auto-prunes duplicate notification IDs from notification counters while keeping all other valid work (Visits, DBT, Remarks) completely intact.",
      "🧹 Sub-Admin RBAC 1-Click Auto-Repair Suite: Admin Duplicate Radar now features a 1-click repair tab that detects cross-date duplicate notifications and decrements inflated rollups atomically with strict cross-district isolation."
    ],
    details: [
      {
        tag: "Data Integrity",
        color: "rose",
        text: "Dual-layer prevention (offline client cache + server ingestion gate) ensures TB notifications can never be inflated by repeat submissions across dates or officers."
      },
      {
        tag: "Mobile Ergonomics",
        color: "amber",
        text: "Strict red blocking modal for notifications and amber confirmation modal for repeat clinical interventions prevent accidental data corruption in the field."
      },
      {
        tag: "Admin Suite",
        color: "emerald",
        text: "1-click duplicate notification inflation detection and atomic rollup repair suite in Duplicate Radar with strict Sub-Admin RBAC cross-district isolation."
      }
    ]
  },
  {
    version: "v2.7.3",
    date: "20 Sep 2026",
    title: "Executive Medical UI Design System Upgrade: Sticky Command Bar, 4-Card KPI Strip, Category Bands & FO Ergonomics",
    badge: "Stable Release",
    badgeColor: "slate",
    highlights: [
      "🎨 Medical Teal Design Tokens: Transformed color palette to DFY Medical Teal & Deep Emerald (#0f766e, #0d9488, #059669) for high visual clarity and professional health dashboard ergonomics.",
      "🧭 Top Sticky Command Bar: Replaced old top controls with a unified, sticky command bar featuring brand insignia, quick pill selectors, and full 1720px wide-screen real estate.",
      "📊 Executive 4-Card KPI Strip: Streamlined overview metrics into 4 balanced, executive summary cards (TB Notifications with target pacing, UDST Testing with yield bar, Clinical Cascade with cohort breakdown, and Field Travel with active staff pills).",
      "📑 Master Table Category Header Bands: Introduced 4 distinct color-coded header bands (Target & Volume, Core Clinical Cascade, Visits & Logistics, Special Indicators), sticky pinned district/officer column with shadow elevation, and dimmed zero-dashes (—) for noise-free data analysis.",
      "📱 Field Officer Mobile Form Ergonomics: Enhanced mobile form with 48px touch targets, outdoor sunlight contrast borders, flex-wrap chip tags with 1-tap delete, and high-contrast sticky submit button."
    ],
    details: [
      {
        tag: "Design System",
        color: "teal",
        text: "Introduced clinical design tokens, badge utilities, and command bar surfaces across both Admin Dashboard and FO Mobile Reporting."
      },
      {
        tag: "Admin Dashboard",
        color: "indigo",
        text: "Sticky top navigation, balanced 4-card KPI strip with tabular typography, and categorized master table with pinned column and zebra striping."
      },
      {
        tag: "Mobile Ergonomics",
        color: "emerald",
        text: "Preserved continuous single-list mobile flow with default-expanded sections, large thumb-friendly buckets, and 1-tap tag deletion."
      }
    ]
  },
  {
    version: "v2.7.2",
    date: "19 Sep 2026",
    title: "Detailed Master Table Target Column, 1-Click Back Navigation, Clinical Cohort Switch & KPI Performance Sheet Breakdown",
    badge: "Stable Release",
    badgeColor: "slate",
    highlights: [
      "🎯 Master Table Target Column: Replaced the KM column in Detailed Master Table with Target (District aggregated targets in Statewide view, and individual Field Officer targets in drill-down view) with full sort support.",
      "🔙 1-Click Back to All Districts Navigation: Added an immediate '← Back to All Districts' button in the Detailed Master Table header so managers can return to statewide view with a single tap.",
      "🔄 3-Way Cohort Switch (Current Month vs Previous Month Backlog): Added a cohort toggle switch (All Total, Current Month Cohort, Previous Month Backlog) for HIV/DM, UDST (Tests), and Contact Tracing to clearly separate new patient interventions from backlog follow-ups.",
      "📊 Target vs Achieved Chart Label: Added explicit high-contrast number labels directly on the target bar in Target vs Achievement & Performance studio for instant visual comparison alongside notifications.",
      "📑 Excel KPI Performance Sheet Breakdown: Added dedicated cohort breakdown columns in Tab 1 'Performance sheet' of the KPI Workbook for HIV & DM, UDST, and Contact Tracing."
    ],
    details: [
      {
        tag: "Detailed Master Table",
        color: "indigo",
        text: "Replaced KM with Target across District and FO views, added 1-click back navigation button, and introduced cohort toggle for HIV/DM, UDST, and Contact Tracing."
      },
      {
        tag: "Target vs Performance",
        color: "purple",
        text: "Target numbers are now visibly rendered on the monthly target bar in the performance bar chart with increased right margin."
      },
      {
        tag: "KPI Workbook Export",
        color: "emerald",
        text: "Tab 1 'Performance sheet' now features Columns 19-24 containing exact staff-wise breakdown between current month notified cohort and previous month backlog."
      }
    ]
  },
  {
    version: "v2.7.1",
    date: "19 Sep 2026",
    title: "1-Click District WhatsApp Performance Report, 24-Hour FO Missing ID Suite & Monthly Duplicate ID Warnings",
    badge: "Stable Release",
    badgeColor: "slate",
    highlights: [
      "📱 1-Click WhatsApp District Comprehensive Performance Report: Added manager-ready WhatsApp export with district totals and individual staff achievement percentages (targetAchievedPct) and status badges.",
      "➕ 24-Hour FO Edit Suite (Remarks-Only Report Fix): Added master '+ Add Missing Patient ID' button and Category selector in Date Inspector so officers can add IDs even if the initial submission contained only remarks.",
      "⚠️ Non-Blocking Monthly Duplicate ID Warning: Smart amber alerts notify Field Officers when an ID was previously submitted earlier in the month without obstructing the current submission.",
      "🧹 Dashboard KPI Card Refinement: Streamlined the TB Notifications KPI card to 'Notifications' and removed the 'Primary Target' sub-label.",
      "⚡ Form View Clutter Reduction: Removed the duplicate Pending Interventions card from the reporting form view to maintain a clean single-purpose layout alongside the dedicated ⚡ Pending dock tab."
    ],
    details: [
      {
        tag: "Admin Performance",
        color: "emerald",
        text: "District WhatsApp Performance Dispatch: Managers can now dispatch comprehensive district summaries including targets, notifications, tests, FDC, DBT, KM, and staff-by-staff target achievement percentages directly to WhatsApp in 1 click."
      },
      {
        tag: "FO Self-Correction",
        color: "indigo",
        text: "Missing ID Addition in 24h Window: Resolved edge case where remarks-only daily reports hid category containers. Officers can now add missing IDs with an intuitive category selector directly from their profile calendar."
      },
      {
        tag: "Data Quality",
        color: "amber",
        text: "Monthly Duplicate Warning: FO app checks current month reporting history and displays non-blocking alerts if an ID is re-reported in the same indicator, preventing accidental repeat submissions."
      }
    ]
  },
  {
    version: "v2.7.0",
    date: "19 Sep 2026",
    title: "Daily Notification Multi-District Tray Filter, FO Bottom Nav Dock, Patient Journey Tracker & Visual Help Guide",
    badge: "Stable Release",
    badgeColor: "slate",
    highlights: [
      "⚡ Dedicated Pending Interventions Hub: Added 5th bottom tab with real-time badge, patient search, 1-tap WhatsApp list dispatch, and 1-tap autofill into today's report.",
      "🎯 Multi-District Notification Tray Filter: Flexible district selection in Modal 0A supporting All Districts, single district, or multi-district custom chip decks with live instant search.",
      "📱 FO Modern 5-Tab Bottom Nav Dock: Redesigned FO mobile interface with a tactile bottom navigation dock (Report, Pending, Tracker, Profile, Guide) eliminating top header clutter.",
      "🔍 Live Patient Journey & Nikshay Reconciler Sync: FO lookup for 8/9-digit Nikshay IDs showing verified Reconciler ledger status (DBT, HIV/DM, UDST, Contact Tracing) and visit timeline.",
      "📖 Interactive Visual Help & Guide: 4-stage system flowchart graph explaining the end-to-end DFY TB MIS architecture, alongside NTEP Adult & Pediatric FDC dosage charts and 24-hr self-correction rules.",
      "🛡️ Sub-Admin District Guard & Zero-Overlap UI: Strict RBAC isolation ensuring Sub-Admins only filter allowed districts, and sticky submit bar repositioned above bottom nav dock."
    ],
    details: [
      {
        tag: "Admin Dashboard",
        color: "amber",
        text: "Multi-District Verification Tray: Added chip-based multi-district selection in Modal 0A with Select All and Clear controls, allowing State Admins and Sub-Admins to verify notification IDs across multiple districts in one view."
      },
      {
        tag: "FO Navigation",
        color: "indigo",
        text: "Modern Bottom Dock: Streamlined FO mobile experience by replacing top bar switches with a fixed bottom navigation dock providing seamless 1-tap switching between Reporting, Tracking, Profile, and Guide."
      },
      {
        tag: "Nikshay Integration",
        color: "emerald",
        text: "Reconciler Verification Status: Field Officers can now immediately verify whether reported patient data is synced and approved on Nikshay, reviewing DBT bank linkages and comorbidity tests in real-time."
      },
      {
        tag: "Guidance & Reference",
        color: "teal",
        text: "System Workflow Graph: Interactive 4-step flowchart showing how field data moves from Field Entry to Zero-Loss Sync, Nikshay Reconciler, and Patient Journey, accompanied by NTEP weight-band dosage reference tables."
      }
    ]
  },
  {
    version: "v2.6.0",
    date: "17 Sep 2026",
    title: "FO Mobile UI Enhancement Suite, Live Session HUD & IST Timezone Synchronization",
    badge: "Previous Release",
    badgeColor: "slate",
    highlights: [
      "📊 Live Session Mini-HUD: Sticky floating session tally displaying real-time ID count, TB notifications, FDC medicine, and doctor visits with bottom action bar summary.",
      "⚖️ FDC Quick Weight Chips: 1-Tap weight selection chips for adults and pediatrics with live visual Phase badges (IP/CP) and blister foil breakdown.",
      "💬 1-Tap WhatsApp Share: Direct WhatsApp sharing button on post-submission success modal and profile date inspector for instant DTO reporting.",
      "📅 7-Day Activity Roster: Interactive 7-day attendance strip with date inspector integration and target progress achievement ring.",
      "🕒 IST Timezone Alignment: Enforced Indian Standard Time (IST UTC+5:30) on reporting and attendance dates, eliminating UTC midnight rollbacks.",
      "🔢 Profile 8-Digit ID Edit: Extended FO self-service ID correction modal to support 8-digit legacy IDs for FDC and Outcome Assigned."
    ],
    details: [
      {
        tag: "FO Interface",
        color: "indigo",
        text: "Floating Mini-HUD & Sticky Bar: Field Officers can monitor live session tallies while scrolling the form, backed by an active summary above the review & submit button."
      },
      {
        tag: "FDC Smart Card",
        color: "teal",
        text: "Tactile Weight Selection: Added weight chips (30kg–80kg for adult, 6kg–35kg for pediatric) to quickly calculate dosages without opening the mobile keyboard."
      },
      {
        tag: "Communication",
        color: "emerald",
        text: "Direct WhatsApp Dispatch: Added 1-tap WhatsApp sharing link in post-submit modal and historical date inspector for effortless coordinator reporting."
      },
      {
        tag: "Core Backend & Timezone",
        color: "amber",
        text: "Zero UTC Date Drift: Fixed timezone drift across report submission, daily attendance, and profile streak calculation to guarantee 100% accurate calendar dates."
      }
    ]
  },
  {
    version: "v2.5.0",
    date: "17 Sep 2026",
    title: "TB FDC Medicine Distribution Studio, 8-Digit Legacy ID Clause & Staff Lifecycle Synchronization",
    badge: "Previous Release",
    badgeColor: "slate",
    highlights: [
      "💊 FDC Medicine Distribution Engine: Smart weight-band calculation for adult & pediatric TB regimens with automatic daily tablet and 28-day blister pack estimation.",
      "🔢 8-Digit Legacy ID Clause: Full ingestion support for 8-digit and 9-digit patient IDs in FDC (fdc_provided_ids) and Outcome Assigned (outcome_assigned_ids).",
      "📊 2-Sheet Medicine Consumption Studio: Live dashboard consumption viewer and concurrency-locked Excel report generation with zero RAM spike.",
      "👥 Staff Lifecycle Soft-Delete & Radar Sync: Officer deactivation preserves all historical data while guaranteeing zero defaulter ghosts on future dates.",
      "🏷️ Designation Management: Comprehensive staff role management (FO, DC, STS, TBHV, LT) with unified PIN and details editing."
    ],
    details: [
      {
        tag: "Feature",
        color: "indigo",
        text: "Inline Smart FDC Dosage Card: Embedded inside FO mobile reporting with live reactive dosage badge, adult/pediatric toggle, and weight-band calculation stored zero-cost in daily_field_reports."
      },
      {
        tag: "Data Ingestion",
        color: "amber",
        text: "8-Digit & 9-Digit ID Support: Added regex and length relaxation for legacy IDs in FDC and Outcome Assigned across mobile form, backend validation, feed modal, and edit day modal."
      },
      {
        tag: "Reporting & Export",
        color: "emerald",
        text: "Medicine Consumption Studio: 2-sheet Excel report protected by asyncio semaphore, with multi-district selection chip deck and sequential queue downloading (1000ms cooldown) for zero Render memory spikes."
      },
      {
        tag: "Staff Lifecycle & Attendance",
        color: "teal",
        text: "Date-Aware Attendance Roster: Soft-deleted staff are excluded from expected attendance roster after their deletion date, preventing chronic defaulter ghosting while preserving 100% historical records."
      },
      {
        tag: "Administration",
        color: "blue",
        text: "Staff Designation Suite: Added designation dropdowns, table badges, and combined Edit Staff Details modal for atomic role and PIN updates."
      }
    ]
  },
  {
    version: "v2.4.0",
    date: "16 Sep 2026",
    title: "Full Day Report Editor, 7-Day ID Modification Audit Radar & Sleek Glassmorphism UI",
    badge: "Previous Release",
    badgeColor: "slate",
    highlights: [
      "✏️ Admin Edit Day: Pre-populated full day report editing modal with KM, visited names, remarks & 19+ category ID buckets.",
      "🕒 7-Day ID History: Comprehensive audit radar tracking all Patient ID additions, edits, replacements, and deletions across the past 7 days.",
      "🚀 In-Dashboard Changelog: Live update history and release notes directly embedded in the dashboard top bar.",
      "✨ Modern Sleek UI: Frosted glassmorphism panels, tabular numeric alignment, and tactile feedback without extra external JS bundles."
    ],
    details: [
      {
        tag: "Feature",
        color: "indigo",
        text: "Full Day Report Editor: Added 'Edit Day' alongside 'Delete Day' in FO Dossier inspection. Allows full modification of KM, visited doctors/chemists, remarks, and patient IDs with atomic rollup recalculation."
      },
      {
        tag: "Audit & Security",
        color: "amber",
        text: "7-Day ID Modification Radar: Dedicated viewer with search and action filters (Delete, Replace, Add) tracking exact old vs new IDs and admin identity."
      },
      {
        tag: "UI / UX",
        color: "teal",
        text: "Glassmorphism Makeover: Antialiased Plus Jakarta Sans typography, sleek frosted cards, rounded-2xl search inputs, and responsive layout polish."
      }
    ]
  },
  {
    version: "v2.3.0",
    date: "15 Sep 2026",
    title: "Attendance Intelligence Radar & FO Master Alignment",
    badge: "Major Update",
    badgeColor: "indigo",
    highlights: [
      "⚡ Attendance Intelligence Radar: Zero-read derived attendance calculation directly from cached daily reports.",
      "🎯 Staff Directory Auto-Alignment: Canonicalized FO names matching staff directory to eliminate duplicate table rows.",
      "📊 Punctuality & Chronic Defaulters: 3-day and 5-day absent streak tracking with instant WhatsApp alert copy."
    ],
    details: [
      {
        tag: "Feature",
        color: "indigo",
        text: "Attendance Intelligence Radar with district-wise submission percentages, active working days, and streak analysis."
      },
      {
        tag: "Data Integrity",
        color: "emerald",
        text: "Multi-district name canonicalization and auto-linking preventing duplicate FO rows in the Master Table."
      }
    ]
  },
  {
    version: "v2.2.0",
    date: "12 Sep 2026",
    title: "Data Integrity Fortress & Cross-District Isolation",
    badge: "Security & Stability",
    badgeColor: "rose",
    highlights: [
      "🛡️ Strict District Isolation: Removed cross-district fallback vulnerabilities in feed and edit-id endpoints.",
      "🧟 Zombie Document Deletion Prevention: Multi-alias candidate document detection ensures zero orphan documents remain.",
      "🔒 Double-Tap Protection: Rollup update atomicity and debounced submission checks to prevent count inflation."
    ],
    details: [
      {
        tag: "Security",
        color: "rose",
        text: "Eliminated cross-district query fallbacks, ensuring writes strictly stay within the specified district."
      },
      {
        tag: "Data Integrity",
        color: "emerald",
        text: "Added multi-district rollback guards in rollup synchronization and cache invalidation."
      }
    ]
  },
  {
    version: "v2.1.0",
    date: "11 Sep 2026",
    title: "High-Speed Delta Sync & 90% Database Read Cut",
    badge: "Performance",
    badgeColor: "teal",
    highlights: [
      "⚡ Delta Sync Engine: Client checks server mutation timestamp before fetching, cutting read latency to under 100ms.",
      "🪦 Tombstone Deletion Tracking: Deleted reports propagate instantly to cached dashboard clients.",
      "💾 Multi-Tiered Memory Caching: In-memory monthly snapshots eliminate redundant Database queries."
    ],
    details: [
      {
        tag: "Performance",
        color: "teal",
        text: "Delta sync headers and memory cache cut database daily bill and read load by over 90%."
      }
    ]
  },
  {
    version: "v2.0.0",
    date: "10 Sep 2026",
    title: "Security Radar & Real-Time IP Geolocation",
    badge: "Security",
    badgeColor: "amber",
    highlights: [
      "🌍 IP Geolocation & ISP Intelligence: Real-time City, State, ISP, and device tracking for every admin login and data mutation.",
      "⏰ 12-Hour IST Audit Logging: Clean AM/PM timestamps on all admin activity records.",
      "🚫 Brute-Force Lockout: 10-minute automatic account lock upon repeated failed login attempts."
    ],
    details: [
      {
        tag: "Security",
        color: "amber",
        text: "Full administrative transparency with actor tracking, diff payloads, and IP intruder detection."
      }
    ]
  },
  {
    version: "v1.9.0",
    date: "08 Sep 2026",
    title: "Daily Notification Verification Tray & Nikshay 24-Col Excel Sync",
    badge: "Core Feature",
    badgeColor: "indigo",
    highlights: [
      "📋 Notification Verification Tray: Instant tabular view of all submitted patient IDs cross-checked against Nikshay portal dumps.",
      "📑 24-Column Excel Copy: One-click clipboard copy formatted for direct pasting into Nikshay reporting sheets.",
      "📘 Admin SOP Manual: Centralized operational manual embedded right into the dashboard."
    ],
    details: [
      {
        tag: "Core",
        color: "indigo",
        text: "Streamlined field officer verification and data ingestion with direct Nikshay export format."
      }
    ]
  }
];