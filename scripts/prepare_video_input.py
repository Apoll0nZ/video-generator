"""Resolve the lean repository-dispatch event into a script from Neon."""
import datetime as dt
import json
import os
from pathlib import Path


def main():
    start = os.environ.get("VIDEO_PERIOD_START")
    end = os.environ.get("VIDEO_PERIOD_END")
    video_type = os.environ.get("VIDEO_TYPE", "weekly")
    if video_type not in {"weekly", "monthly"} or not start or not end:
        raise SystemExit("video_type, period_start and period_end are required")
    # This job deliberately does not accept product rows from dispatch.
    try:
        import psycopg
    except ImportError as exc:
        raise SystemExit("psycopg is required to read Neon") from exc
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT p.product_id, p.name, p.name_kana, p.grade, r.release_date, r.kind, p.list_price,
                   COALESCE(d.body, ''), COALESCE(al.url, ppu.url, ''), a.s3_key
            FROM releases r JOIN products p ON p.product_id=r.product_id
            LEFT JOIN product_descriptions d ON d.product_id=p.product_id
            LEFT JOIN affiliate_links al ON al.product_id=p.product_id AND al.service='rakuten'
            LEFT JOIN product_page_urls ppu ON ppu.product_id=p.product_id AND ppu.active=true
            LEFT JOIN assets a ON a.product_id=p.product_id AND a.asset_type='product_image' AND a.active=true AND a.s3_key IS NOT NULL
            WHERE r.release_date BETWEEN %s AND %s AND r.status='scheduled'
            ORDER BY r.release_date, r.kind, p.name, a.asset_id
        """, (start, end))
        rows = cur.fetchall()
    sections = {}
    items_by_id = {}
    for product_id, name, kana, grade, date, kind, price, body, url, image_key in rows:
        key = (str(date), "再販" if kind == "restock" else "新商品")
        section = sections.setdefault(key, {"date": str(date), "kind": key[1], "title": f"{date}の{key[1]}", "items": []})
        item = items_by_id.get(product_id)
        if item is None:
            item = {"product_id": product_id, "name": name, "reading": kana or name, "grade": grade, "price": price or 0, "narration": f"{kana or name}、価格は{price or 0:,}円です。", "caption": name, "images": [], "url": url, "description": {"text": body} if body else None}
            items_by_id[product_id] = item
            section["items"].append(item)
        if image_key and image_key not in item["images"]:
            item["images"].append(image_key)
    script = {"schema_version": 1, "video_type": video_type, "period_start": start, "period_end": end, "intro": {"narration": f"{start}から{end}までのガンプラ販売情報です。"}, "sections": list(sections.values()), "outro": {"narration": "最後までご覧いただきありがとうございました。"}}
    Path("data").mkdir(exist_ok=True)
    Path("data/script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
