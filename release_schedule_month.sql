-- Run once in Neon before deploying the collector changes.
ALTER TABLE releases
  ADD COLUMN IF NOT EXISTS scheduled_month date;

UPDATE releases
SET scheduled_month = COALESCE(scheduled_month, date_trunc('month', release_date)::date, original_month);

ALTER TABLE releases
  ALTER COLUMN scheduled_month SET NOT NULL;

CREATE INDEX IF NOT EXISTS releases_scheduled_month_idx
  ON releases(scheduled_month, status, kind);
