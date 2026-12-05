import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  saveFoCascadeCache,
  getFoCascadeCache,
  FO_CASCADE_CACHE_TTL_MS,
} from '../dfy-frontend/src/offlineQueue.js';

import {
  resetSyncRevisionTracker,
  primeSyncVersion,
  checkSyncVersionChanged,
  subscribeSupabaseRealtime,
} from '../dfy-frontend/src/utils/realtimeSync.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

async function runTests() {
  // 1. FO 2-hour Cascade Alerts Cache
  const sampleAlerts = [{ patient_id: '100234', pending_services: ['HIV Testing'] }];
  const sampleSummary = { total_pending_patients: 1, pending_hiv: 1 };
  saveFoCascadeCache('Gaya', 'Raju Kumar', sampleAlerts, sampleSummary);

  const cachedFresh = getFoCascadeCache('gaya', 'raju kumar');
  assert.ok(cachedFresh, 'Cascade cache should be retrievable with normalized key');
  assert.equal(cachedFresh.isFresh, true, 'Freshly saved cache must be marked isFresh=true');
  assert.equal(cachedFresh.alerts.length, 1);
  assert.equal(cachedFresh.summary.pending_hiv, 1);

  // Stale detection when maxAgeMs = 0
  const cachedStale = getFoCascadeCache('Gaya', 'Raju Kumar', 0);
  assert.equal(cachedStale.isFresh, false, 'Zero maxAgeMs must mark cache stale');
  assert.equal(FO_CASCADE_CACHE_TTL_MS, 2 * 60 * 60 * 1000);

  // 2. Sync-version polling guard
  resetSyncRevisionTracker();
  let mockRev = 5;
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (url) => {
    assert.ok(String(url).includes('/api/sync-version'), 'Must query lightweight sync-version endpoint');
    return {
      ok: true,
      json: async () => ({ rev: mockRev, month_rev: 2 }),
    };
  };

  try {
    await primeSyncVersion('http://localhost:8000', '2026-12');
    const unchanged = await checkSyncVersionChanged('http://localhost:8000', '2026-12');
    assert.equal(unchanged, false, 'Unchanged rev must skip heavy dashboard-data fetch');

    mockRev = 6;
    const changed = await checkSyncVersionChanged('http://localhost:8000', '2026-12');
    assert.equal(changed, true, 'Incremented rev must trigger dashboard-data refresh');

    // Fail-open when fetch errors
    globalThis.fetch = async () => {
      throw new Error('Network unavailable');
    };
    const failOpen = await checkSyncVersionChanged('http://localhost:8000', '2026-12');
    assert.equal(failOpen, true, 'Probe errors must fail-open to avoid stale dashboards');
  } finally {
    globalThis.fetch = origFetch;
  }

  // Disabled Realtime subscription must cleanly return a no-op cleanup
  const cleanup = subscribeSupabaseRealtime({ enabled: false });
  assert.equal(typeof cleanup, 'function');
  cleanup();

  // 3. Structural & TDZ checks on AdminDashboard.jsx & App.jsx
  const adminSrc = fs.readFileSync(path.join(ROOT_DIR, 'dfy-frontend/src/AdminDashboard.jsx'), 'utf8');
  assert.ok(adminSrc.includes('120000'), 'AdminDashboard polling interval must be bumped to 120000ms');
  assert.ok(!adminSrc.includes('}, 45000);'), 'Legacy 45000ms aggressive polling interval must be removed');
  assert.ok(adminSrc.includes('checkSyncVersionChanged('), 'AdminDashboard must gate polling behind sync-version');

  const fetchDataDeclIdx = adminSrc.indexOf('const fetchData =');
  const syncEffectIdx = adminSrc.indexOf('primeSyncVersion(API_BASE_URL, month)');
  assert.ok(fetchDataDeclIdx > -1 && syncEffectIdx > fetchDataDeclIdx, 'TDZ guard: fetchData must be declared lexically before polling useEffect');

  const appSrc = fs.readFileSync(path.join(ROOT_DIR, 'dfy-frontend/src/App.jsx'), 'utf8');
  assert.ok(appSrc.includes('saveFoCascadeCache(') && appSrc.includes('getFoCascadeCache('), 'App.jsx must use FO cascade cache');
  assert.ok(appSrc.includes('fetchFoCascadeAlerts(formData.working_place, formData.fo_name, true)'), 'Manual refresh and post-submit must pass force=true');

  // 4. Zero-OOM & True +1 Delta Sync invariants in useAdminModals.js & AdminDashboard.jsx
  const modalsSrc = fs.readFileSync(path.join(ROOT_DIR, 'dfy-frontend/src/hooks/useAdminModals.js'), 'utf8');
  assert.ok(modalsSrc.includes('setCachedDashboardData'), 'useAdminModals.js must import setCachedDashboardData');
  assert.ok(modalsSrc.includes('const persistLocalDashboardCache ='), 'useAdminModals.js must define persistLocalDashboardCache');
  assert.ok(modalsSrc.includes('...category_ids'), 'Edit-day optimistic patch must merge updated category_ids');
  assert.ok(
    (modalsSrc.match(/persistLocalDashboardCache\(/g) || []).length >= 2,
    'Delete-day and Edit-day must persist patched IndexedDB cache'
  );
  const fetchTrueMatches = modalsSrc.match(/fetchData\(true\)/g) || [];
  assert.equal(fetchTrueMatches.length, 1, 'Only handleExecuteRestore may call full-wipe fetchData(true)');
  assert.ok(modalsSrc.includes('fetchData(false)'), 'useAdminModals must invoke incremental DELTA fetchData(false)');

  assert.ok(adminSrc.includes('330 * 60000'), 'AdminDashboard.jsx fallback syncStamp must use IST offset (+05:30) rather than raw UTC');

  const vercelCfg = JSON.parse(fs.readFileSync(path.join(ROOT_DIR, 'dfy-frontend/vercel.json'), 'utf8'));
  const assetsRule = (vercelCfg.headers || []).find((h) => h.source === '/assets/(.*)');
  assert.ok(assetsRule, 'vercel.json must configure immutable edge caching for /assets/(.*)');
  assert.ok(
    (assetsRule.headers || []).some((hdr) => /immutable/i.test(hdr.value)),
    'vercel.json /assets/(.*) rule must specify immutable Cache-Control'
  );

  console.log('ALL_FRONTEND_EGRESS_TESTS_PASSED');
}

runTests().catch((err) => {
  console.error(err);
  process.exit(1);
});
