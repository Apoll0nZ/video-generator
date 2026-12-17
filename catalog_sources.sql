-- 公式カタログなど、商品マスターの出典と画像候補を保持するテーブル。
-- 既存の products / product_page_urls は販売情報用のため、役割を分離する。
CREATE TABLE IF NOT EXISTS product_catalog_sources (
  source          text NOT NULL,
  source_key      text NOT NULL,
  product_id      bigint REFERENCES products,
  name            text NOT NULL,
  list_price      integer CHECK (list_price IS NULL OR list_price >= 0),
  catalog_url     text NOT NULL,
  image_url       text,
  active          boolean NOT NULL DEFAULT true,
  first_seen_at   timestamptz NOT NULL DEFAULT now(),
  last_seen_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (source, source_key)
);

CREATE INDEX IF NOT EXISTS product_catalog_sources_product_idx
  ON product_catalog_sources(product_id);

CREATE INDEX IF NOT EXISTS product_catalog_sources_image_idx
  ON product_catalog_sources(image_url) WHERE active AND image_url IS NOT NULL;
