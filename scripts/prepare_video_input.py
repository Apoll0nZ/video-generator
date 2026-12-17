"""Resolve the lean repository-dispatch event into a script from Neon."""
import datetime as dt
import json
import os
import re
from pathlib import Path

from pronunciation import load_dictionary, reading_for, narration, speech_text


NON_GUNPLA_RE = re.compile(
    r"ポケモン|プラコロ|プラノサウルス|ケロロ|仮面ライダー|KAMEN RIDER|NARUTO|ナルト|うずまき|"
    r"遊戯王|エクゾディア|EXODIA|オシリス|オベリスク|ラーの翼神竜",
    re.IGNORECASE,
)


def main():
    start = os.environ.get("VIDEO_PERIOD_START")
    end = os.environ.get("VIDEO_PERIOD_END")
    video_type = os.environ.get("VIDEO_TYPE", "weekly")
    if video_type not in {"weekly", "monthly"} or not start or not end:
        raise SystemExit("video_type, period_start and period_end are required")
    price_condition = "AND p.list_price > 0"
    # This job deliberately does not accept product rows from dispatch.
    try:
        import psycopg
    except ImportError as exc:
        raise SystemExit("psycopg is required to read Neon") from exc
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        cur.execute(f"""
            SELECT p.product_id, p.name, p.name_kana, p.grade, r.scheduled_month, r.release_date, r.kind, p.list_price,
                   COALESCE(d.body, ''), COALESCE(al.url, ppu.url, ''), a.s3_key
            FROM releases r JOIN products p ON p.product_id=r.product_id
            LEFT JOIN product_descriptions d ON d.product_id=p.product_id
            LEFT JOIN affiliate_links al ON al.product_id=p.product_id AND al.service='rakuten'
            LEFT JOIN product_page_urls ppu ON ppu.product_id=p.product_id AND ppu.active=true
            LEFT JOIN LATERAL (
              SELECT a.s3_key, a.asset_id
              FROM assets a
              WHERE a.product_id=p.product_id
                AND a.asset_type='product_image'
                AND a.active=true
                AND a.s3_key IS NOT NULL
              ORDER BY a.asset_id
              LIMIT 3
            ) a ON true
            WHERE r.status='scheduled'
              {price_condition}
              AND p.video_eligible = true
              AND ((%s = 'monthly' AND r.scheduled_month = date_trunc('month', %s::date)::date)
                OR (%s = 'weekly' AND r.release_date BETWEEN %s AND %s))
            ORDER BY COALESCE(r.release_date, r.scheduled_month), r.kind, p.name, a.asset_id
        """, (video_type, start, video_type, start, end))
        rows = cur.fetchall()
    dictionary = load_dictionary()
    sections = {}
    items_by_id = {}
    for product_id, name, kana, grade, scheduled_month, date, kind, price, body, url, image_key in rows:
        if NON_GUNPLA_RE.search(name or ""):
            continue
        display_kind = "再販" if kind == "restock" else "新商品"
        if video_type == "monthly":
            key = (display_kind,)
            section = sections.setdefault(key, {"date": start[:7], "kind": display_kind, "title": f"{int(start[5:7])}月の{display_kind}", "items": []})
        else:
            key = (str(date), display_kind)
            section = sections.setdefault(key, {"date": str(date), "kind": display_kind, "title": f"{date}の{display_kind}", "items": []})
        item = items_by_id.get(product_id)
        if item is None:
            reading = reading_for(name, kana or name, dictionary)
            display_price = price if price and price > 0 else None
            item = {"product_id": product_id, "name": name, "reading": reading, "reading_source": "base_dictionary" if name in dictionary else ("database" if kana else "fallback"), "grade": grade, "price": display_price, "narration": narration(name, display_price, body, dictionary), "caption": name, "images": [], "url": url, "description": ({"text": body, "reading": speech_text(body, dictionary)} if body else None)}
            items_by_id[product_id] = item
            section["items"].append(item)
        if image_key and image_key not in item["images"]:
            item["images"].append(image_key)
    # Keep products without a downloaded image in the video instead of
    # silently rendering a blank scene. The placeholder is bundled in assets.
    for item in items_by_id.values():
        if not item["images"]:
            item["images"] = ["noimage.jpeg"]
            item["image_source"] = "noimage"
    restock_count = sum(len(section["items"]) for section in sections.values() if section["kind"] in {"再販", "再入荷"})
    new_count = sum(len(section["items"]) for section in sections.values() if section["kind"] in {"新商品", "新入荷"})
    if video_type == "monthly":
        intro_text = f"{start[:4]}年{int(start[5:7])}月のガンプラ販売情報です。再入荷は{restock_count}点、新商品は{new_count}点です。"
    else:
        intro_text = f"{start[:4]}年{int(start[5:7])}月{int(start[8:10])}日から、{int(end[5:7])}月{int(end[8:10])}日までのガンプラ販売情報です。再入荷は{restock_count}点、新商品は{new_count}点です。"
    intro = {"narration": intro_text}
    script = {"schema_version": 1, "video_type": video_type, "period_start": start, "period_end": end, "intro": intro, "sections": list(sections.values()), "outro": {"narration": "最後までご覧いただきありがとうございました。チャンネル登録もお願いします。"}}
    Path("data").mkdir(exist_ok=True)
    Path("data/script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
