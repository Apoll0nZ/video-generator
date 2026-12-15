CREATE TABLE IF NOT EXISTS youtube_uploads (
  video_key text PRIMARY KEY,
  status text NOT NULL CHECK (status IN ('uploading', 'uploaded', 'done', 'failed')),
  video_id text,
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE products ADD COLUMN IF NOT EXISTS rakuten_item_code text;
