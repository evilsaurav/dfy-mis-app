-- Secret-free migration: Enable pg_cron + pg_net and schedule exact 12:00 AM IST daily backup.
-- Prerequisite: Store secret named 'dfy_backup_cron_secret' in Supabase Vault once via SQL/UI:
--   SELECT vault.create_secret('<BACKUP_CRON_SECRET>', 'dfy_backup_cron_secret', 'Render /admin/backup/trigger-cron secret');

CREATE EXTENSION IF NOT EXISTS pg_cron;
CREATE EXTENSION IF NOT EXISTS pg_net;

-- 1. Wake Render backend 3 minutes before midnight IST (18:27 UTC = 11:57 PM IST)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM cron.job WHERE jobname = 'dfy-mis-wake-render') THEN
    PERFORM cron.unschedule('dfy-mis-wake-render');
  END IF;
END $$;

SELECT cron.schedule(
  'dfy-mis-wake-render',
  '27 18 * * *',
  $$
  SELECT net.http_get(
    url := 'https://dfy-mis-app.onrender.com/health',
    timeout_milliseconds := 60000
  );
  $$
);

-- 2. Trigger automated daily backup at exact 12:00 AM IST (18:30 UTC)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM cron.job WHERE jobname = 'dfy-mis-daily-backup') THEN
    PERFORM cron.unschedule('dfy-mis-daily-backup');
  END IF;
END $$;

SELECT cron.schedule(
  'dfy-mis-daily-backup',
  '30 18 * * *',
  $$
  SELECT net.http_post(
    url := 'https://dfy-mis-app.onrender.com/admin/backup/trigger-cron',
    body := '{"source":"supabase_pg_cron"}'::jsonb,
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'X-Backup-Cron-Secret', (SELECT decrypted_secret FROM vault.decrypted_secrets WHERE name = 'dfy_backup_cron_secret' LIMIT 1)
    ),
    timeout_milliseconds := 180000
  );
  $$
);
