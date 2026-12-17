"""Import the official BANDAI SPIRITS Gunpla catalog into the product master.

The catalog is deliberately kept separate from schedule collection.  Running this
command is idempotent and does not delete or alter releases.
"""
from __future__ import annotations

import argparse
import os
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

import psycopg

BASE = "https://www.bandaispirits.co.jp/products/search/result.php"
SOURCE = "bandai_spirits_gunpla"
PRICE_RE = re.compile(r"([0-9][0-9,]*)\s*円")


class CatalogParser(HTMLParser):
    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.items: list[dict[str, str | int | None]] = []
        self._images: list[dict[str, str | None]] = []
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = dict(attrs)
        if tag == "img" and data.get("alt") and data.get("src"):
            self._images.append({
                "name": data["alt"].strip(),
                "image_url": urljoin(self.page_url, data["src"]),
                "index": str(len(self._text)),
            })

    def handle_data(self, data: str) -> None:
        value = " ".join(data.split())
        if value:
            self._text.append(value)

    def finish(self) -> list[dict[str, str | int | None]]:
        # Listing images have the product name in alt and are the stable image
        # source even when the product detail link is not exposed in the HTML.
        seen: set[str] = set()
        for image in self._images:
            name = str(image["name"] or "").strip()
            if not name or name in seen:
                continue
            if name in {"logo", "検索"}:
                continue
            seen.add(name)
            index = int(str(image["index"]))
            nearby = " ".join(self._text[index:index + 8])
            price_match = PRICE_RE.search(nearby)
            price = int(price_match.group(1).replace(",", "")) if price_match else None
            key = str(image["image_url"])
            self.items.append({"source_key": key, "name": name,
                               "image_url": key, "list_price": price,
                               "catalog_url": self.page_url})
        return self.items


def fetch(url: str) -> str:
    request = Request(url, headers={"User-Agent": "gundam-catalog-import/1.0"})
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", "replace")


def page_url(page: int, count: int) -> str:
    return BASE + "?" + urlencode({"category": "1", "dsp_cnt": count,
                                    "order": "desc", "paging": page,
                                    "sort": "salesdate"})


def import_page(conn, items: list[dict[str, str | int | None]], dry_run: bool) -> int:
    if dry_run:
        return len(items)
    with conn.cursor() as cur:
        for item in items:
            cur.execute("""
                INSERT INTO products(name, list_price, video_eligible)
                VALUES (%s, %s, true)
                ON CONFLICT DO NOTHING
            """, (item["name"], item["list_price"]))
            cur.execute("SELECT product_id FROM products WHERE name=%s ORDER BY product_id LIMIT 1",
                        (item["name"],))
            product_id = cur.fetchone()[0]
            cur.execute("""
                INSERT INTO product_catalog_sources
                  (source, source_key, product_id, name, list_price, catalog_url, image_url)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (source, source_key) DO UPDATE SET
                  product_id=EXCLUDED.product_id, name=EXCLUDED.name,
                  list_price=EXCLUDED.list_price, catalog_url=EXCLUDED.catalog_url,
                  image_url=EXCLUDED.image_url, active=true, last_seen_at=now()
            """, (SOURCE, item["source_key"], product_id, item["name"],
                   item["list_price"], item["catalog_url"], item["image_url"]))
    conn.commit()
    return len(items)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-pages", type=int, default=192)
    parser.add_argument("--count", type=int, choices=(20, 40, 60), default=60)
    parser.add_argument("--sleep", type=float, default=0.3)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    conn = None if args.dry_run else psycopg.connect(os.environ["DATABASE_URL"])
    total = 0
    try:
        for page in range(1, args.max_pages + 1):
            url = page_url(page, args.count)
            parser_obj = CatalogParser(url)
            parser_obj.feed(fetch(url))
            items = parser_obj.finish()
            if not items:
                break
            total += import_page(conn, items, args.dry_run)
            print({"page": page, "items": len(items), "total": total})
            time.sleep(args.sleep)
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    main()
