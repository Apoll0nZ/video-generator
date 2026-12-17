-- Apply once before deploying the AI classification Lambda.
ALTER TABLE products
  ADD COLUMN IF NOT EXISTS video_eligible boolean NOT NULL DEFAULT true;
