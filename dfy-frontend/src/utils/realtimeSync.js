/**
 * Lightweight Dashboard Sync Utilities
 *
 * 1. `checkSyncVersionChanged`: Queries ~80-byte `/api/sync-version` endpoint
 *    before running full `dashboard-data` pulls during background 120s polling
 *    or window focus events. Eliminates wasted Uncached Egress when idle.
 * 2. `subscribeSupabaseRealtime`: Optional native browser WebSocket subscriber
 *    for Supabase Realtime (`postgres_changes`) when VITE_SUPABASE_URL,
 *    VITE_SUPABASE_ANON_KEY, and VITE_ENABLE_REALTIME === 'true' are set.
 *    Fails silently on 402/quota/network restrictions.
 */

const _seenRevisions = new Map();

export const resetSyncRevisionTracker = () => {
  _seenRevisions.clear();
};

export const fetchSyncRevision = async (apiBaseUrl, month = '', district = '') => {
  const params = new URLSearchParams();
  if (month) params.set('month', String(month));
  if (district && String(district).toLowerCase() !== 'all') {
    params.set('district', String(district));
  }
  const qs = params.toString();
  const url = `${apiBaseUrl}/api/sync-version${qs ? `?${qs}` : ''}`;

  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), 5000) : null;
  try {
    const res = await fetch(url, controller ? { signal: controller.signal } : undefined);
    if (!res.ok) return null;
    const json = await res.json();
    return json && typeof json.rev === 'number' ? json : null;
  } catch {
    return null;
  } finally {
    if (timer) clearTimeout(timer);
  }
};

export const primeSyncVersion = async (apiBaseUrl, month = '', district = '') => {
  const scopeKey = `${month || 'all'}::${district || 'all'}`;
  const info = await fetchSyncRevision(apiBaseUrl, month, district);
  if (info && typeof info.rev === 'number') {
    _seenRevisions.set(scopeKey, info.rev);
  }
  return info;
};

/**
 * Returns `true` if server sync revision increased (or if probe failed, fail-open).
 * Returns `false` if revision is unchanged since last check -> skip heavy fetchData().
 */
export const checkSyncVersionChanged = async (apiBaseUrl, month = '', district = '') => {
  const scopeKey = `${month || 'all'}::${district || 'all'}`;
  const info = await fetchSyncRevision(apiBaseUrl, month, district);
  if (!info || typeof info.rev !== 'number') {
    return true; // Fail-open if endpoint unreachable
  }
  const prevRev = _seenRevisions.get(scopeKey);
  _seenRevisions.set(scopeKey, info.rev);
  if (prevRev === undefined) {
    // First observation on this tab already ran initial mount fetchData; record baseline
    return false;
  }
  return info.rev !== prevRev;
};

/**
 * Optional zero-dependency Supabase Realtime Phoenix WebSocket channel listener.
 * Returns a cleanup function. Completely inert unless env flags are enabled.
 */
export const subscribeSupabaseRealtime = ({
  supabaseUrl,
  supabaseAnonKey,
  enabled = false,
  onDatabaseChange,
  debounceMs = 1500,
} = {}) => {
  if (!enabled || !supabaseUrl || !supabaseAnonKey || typeof WebSocket === 'undefined') {
    return () => {};
  }

  let closed = false;
  let ws = null;
  let hbTimer = null;
  let debounceTimer = null;
  let refCounter = 1;

  const cleanUrl = String(supabaseUrl).trim().replace(/\/+$/, '');
  const wsUrl = `${cleanUrl.replace(/^https:\/\//i, 'wss://').replace(/^http:\/\//i, 'ws://')}/realtime/v1/websocket?apikey=${encodeURIComponent(supabaseAnonKey)}&vsn=1.0.0`;

  const triggerDebounced = () => {
    if (closed || typeof onDatabaseChange !== 'function') return;
    if (debounceTimer) clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      if (!closed) onDatabaseChange();
    }, debounceMs);
  };

  try {
    ws = new WebSocket(wsUrl);
    ws.onopen = () => {
      if (closed || !ws) return;
      const ref = String(refCounter++);
      ws.send(
        JSON.stringify({
          topic: 'realtime:public:daily_field_reports',
          event: 'phx_join',
          payload: {
            config: {
              postgres_changes: [
                { event: '*', schema: 'public', table: 'daily_field_reports' },
              ],
            },
          },
          ref,
        }),
      );
      hbTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(
            JSON.stringify({
              topic: 'phoenix',
              event: 'heartbeat',
              payload: {},
              ref: String(refCounter++),
            }),
          );
        }
      }, 25000);
    };

    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg?.event === 'postgres_changes') {
          triggerDebounced();
        }
      } catch {
        // Ignore malformed frame
      }
    };

    ws.onerror = () => {
      // Silent fallback to /api/sync-version 120s polling
    };
  } catch {
    return () => {};
  }

  return () => {
    closed = true;
    if (hbTimer) clearInterval(hbTimer);
    if (debounceTimer) clearTimeout(debounceTimer);
    if (ws) {
      try {
        ws.close();
      } catch {
        // Ignore close error
      }
    }
  };
};
