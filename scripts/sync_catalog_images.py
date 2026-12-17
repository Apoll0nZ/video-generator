"""Download official catalog images to S3 and register them in assets.

This is an explicit, resumable job. It only handles rows imported by
import_bandai_catalog.py and never replaces an existing product image.
"""
from __future__ import annotations

import argparse
import hashlib
import mimetypes
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

import psycopg


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--prefix", default=os.environ.get("PRODUCT_IMAGE_PREFIX", "gundam/product-images"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    bucket = os.environ["S3_BUCKET"]
    conn = psycopg.connect(os.environ["DATABASE_URL"])
    done = failed = 0
    try:
        with conn.cursor() as cur:
            cur.execute("""
                WITH candidates AS (
                  SELECT c.product_id, c.image_url, p.name,
                         row_number() OVER (
                           PARTITION BY c.product_id ORDER BY c.source_key
                         ) AS image_number
                  FROM product_catalog_sources c
                  JOIN products p ON p.product_id=c.product_id
                  WHERE c.source='bandai_spirits_gunpla' AND c.active
                    AND c.image_url IS NOT NULL
                    AND NOT EXISTS (
                      SELECT 1 FROM assets a
                      WHERE a.product_id=c.product_id
                        AND a.asset_type='product_image'
                        AND a.active AND a.source_url=c.image_url
                    )
                )
                SELECT product_id, image_url, name
                FROM candidates
                WHERE image_number <= 3
                ORDER BY product_id, image_number
                LIMIT %s
            """, (args.limit,))
            rows = cur.fetchall()
        for product_id, image_url, name in rows:
            try:
                request = Request(image_url, headers={"User-Agent": "gundam-catalog-image-sync/1.0"})
                with urlopen(request, timeout=30) as response:
                    data = response.read()
                    mime = response.headers.get_content_type()
                suffix = mimetypes.guess_extension(mime) or Path(image_url).suffix or ".jpg"
                digest = hashlib.sha256(data).hexdigest()
                key = f"{args.prefix.rstrip('/')}/{product_id}-{digest[:16]}{suffix}"
                if not args.dry_run:
                    with tempfile.NamedTemporaryFile(suffix=suffix) as temp:
                        temp.write(data)
                        temp.flush()
                        subprocess.run(["aws", "s3", "cp", temp.name, f"s3://{bucket}/{key}",
                                        "--only-show-errors"], check=True)
                    with conn.cursor() as cur:
                        cur.execute("""
                            UPDATE assets SET active=false
                            WHERE product_id=%s AND asset_type='product_image' AND active
                              AND source_url IS NOT DISTINCT FROM %s
                        """, (product_id, image_url))
                        cur.execute("""
                            INSERT INTO assets(asset_type, source_url, s3_key, fetched_at,
                                               mime_type, sha256, product_id)
                            VALUES ('product_image', %s, %s, now(), %s, %s, %s)
                            ON CONFLICT (s3_key) DO UPDATE SET
                              source_url=EXCLUDED.source_url,
                              fetched_at=EXCLUDED.fetched_at,
                              mime_type=EXCLUDED.mime_type,
                              sha256=EXCLUDED.sha256,
                              product_id=EXCLUDED.product_id,
                              active=true
                        """, (image_url, key, mime, digest, product_id))
                    conn.commit()
                done += 1
                print({"product_id": product_id, "name": name, "s3_key": key})
            except Exception as exc:
                # A failed INSERT/COMMIT aborts the current PostgreSQL
                # transaction. Roll it back before processing the next image;
                # otherwise every remaining row fails with "current
                # transaction is aborted".
                if not args.dry_run:
                    conn.rollback()
                failed += 1
                print({"product_id": product_id, "name": name, "error": str(exc)})
    finally:
        conn.close()
    print({"downloaded": done, "failed": failed})


if __name__ == "__main__":
    main()
