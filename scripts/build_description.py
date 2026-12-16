"""Build a byte-limited YouTube description and an auditable inclusion report."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

try:
    from .rakuten_stock import RakutenStockClient, first_item
except ImportError:
    from rakuten_stock import RakutenStockClient, first_item


def load_config(path):
    if yaml is None:
        raise SystemExit("PyYAML is required: pip install -r requirements.txt")
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def clean(value):
    return str(value or "").replace("<", "").replace(">", "").strip()


def period_label(start, end, video_type="weekly"):
    if video_type == "monthly":
        parsed = dt.date.fromisoformat(start)
        return f"{parsed.year}年{parsed.month}月"
    return f"{dt.date.fromisoformat(start).month}/{dt.date.fromisoformat(start).day}〜{dt.date.fromisoformat(end).month}/{dt.date.fromisoformat(end).day}"


def product_period_label(product, script):
    if script.get("video_type") == "monthly":
        parsed = dt.date.fromisoformat(script["period_start"])
        return f"{parsed.year}年{parsed.month}月発売予定"
    return clean(product.get("release_date"))


def checked_at_label(value):
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return f"{parsed.year}年{parsed.month}月{parsed.day}日"
    except ValueError:
        return str(value).split("T", 1)[0]


def timecode(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def toc_for(script, audio_dir):
    points = [("0:00", "オープニング")]
    elapsed = duration(audio_dir / "intro.wav")
    for i, section in enumerate(script.get("sections", [])):
        start = elapsed
        for j, _ in enumerate(section.get("items", [])):
            elapsed += duration(audio_dir / f"section_{i:02d}_item_{j:03d}.wav")
        if elapsed - start >= 10 or len(points) < 3:
            points.append((timecode(start), clean(section.get("title") or f"{section.get('kind', '販売情報')}")))
    if len(points) < 3:
        points.append((timecode(max(elapsed, 10)), "商品紹介"))
    return "\n".join(f"{stamp} {title}" for stamp, title in points[:])


def duration(path):
    if not path.exists():
        return 0.0
    try:
        import wave
        with wave.open(str(path), "rb") as wav:
            return wav.getnframes() / wav.getframerate()
    except (OSError, wave.Error):
        return 0.0


def load_input(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def db_products(conn, start, end, video_type="weekly"):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT p.product_id, p.name, p.jan, p.list_price, r.scheduled_month, r.release_date, r.kind,
                   COALESCE(al.url, ppu.url), p.rakuten_item_code
            FROM releases r JOIN products p ON p.product_id=r.product_id
            LEFT JOIN affiliate_links al ON al.product_id=p.product_id AND al.service='rakuten'
            LEFT JOIN product_page_urls ppu ON ppu.product_id=p.product_id AND ppu.active=true
            WHERE r.status='scheduled'
              AND ((%s = 'monthly' AND r.scheduled_month = date_trunc('month', %s::date)::date)
                OR (%s = 'weekly' AND r.release_date BETWEEN %s AND %s))
            ORDER BY COALESCE(r.release_date, r.scheduled_month), r.kind, p.name
        """, (video_type, start, video_type, start, end))
        rows = cur.fetchall()
    return [{"product_id": r[0], "name": r[1], "jan": r[2], "price": r[3], "scheduled_month": str(r[4]), "release_date": str(r[5]) if r[5] else None, "kind": "再販" if r[6] == "restock" else "新商品", "url": r[7], "item_code": r[8]} for r in rows]


def build(script, products, config, client, checked_at, *, stock_check_configured=True):
    report = {"checked_at": checked_at, "included": [], "excluded": [], "warnings": []}
    accepted = []
    multiplier = float(config.get("price_multiplier", 1.1))
    for product in products:
        if client is None:
            report["excluded"].append({**product, "reason": "stock_check_unconfigured"})
            continue
        result = client.search(item_code=product.get("item_code"), jan=product.get("jan"), keyword=product.get("name"))
        item = first_item(result)
        if result["status"] == "unknown":
            report["excluded"].append({**product, "reason": "api_error", "detail": result.get("reason")})
            continue
        if result["status"] != "available":
            report["excluded"].append({**product, "reason": "out_of_stock"})
            continue
        price = item.get("itemPrice") if item else None
        if product.get("price") is None or price is None or float(price) > float(product["price"]) * multiplier:
            report["excluded"].append({**product, "reason": "price_over_limit" if price is not None else "unknown_price", "rakuten_price": price})
            continue
        row = {**product, "url": item.get("itemUrl") or product.get("url"), "rakuten_price": price}
        if not row["url"]:
            report["excluded"].append({**product, "reason": "missing_url"})
            continue
        accepted.append(row)
        report["included"].append(row)

    if products and stock_check_configured and not accepted and all(x.get("reason") == "api_error" for x in report["excluded"]):
        raise RuntimeError("all Rakuten stock checks returned unknown; refusing to publish")
    if products and not stock_check_configured:
        report["warnings"].append("rakuten_credentials_unconfigured_product_links_omitted")
    start, end = script["period_start"], script["period_end"]
    highlight = (script.get("intro") or {}).get("highlight")
    if script.get("video_type", "weekly") == "monthly":
        title = f"【ガンプラ】{period_label(start, end, 'monthly')}販売情報"
    else:
        title = f"【ガンプラ】{period_label(start, end)}の新商品・再販まとめ"
    if highlight:
        candidate = f"{title}｜注目は{highlight}"
        title = candidate if len(candidate) <= 100 else title
    fixed_links = "\n".join(f"{x['label']}: {x['url']}" for x in config.get("fixed_links", []))
    products_text = "\n".join(f"【{p.get('kind', '販売情報')}] {clean(p['name'])}｜{f'{p['price']:,}円' if p.get('price') is not None else '価格不明'}｜{product_period_label(p, script)}\n{p['url']}" for p in accepted)
    if not products_text:
        products_text = "掲載可能な商品はありません。最新の一覧はブログをご確認ください。"
        report["warnings"].append("no_products_included")
    values = {"advertisement": config["advertisement"], "associate_disclosure": config.get("associate_disclosure", ""), "fixed_links": fixed_links, "toc": toc_for(script, Path(os.environ.get("AUDIO_DIR", "data/audio"))), "products": products_text, "checked_at": checked_at_label(checked_at), "x_url": "", "blog_url": "", "credits": config.get("credits", ""), "hashtags": " ".join(config.get("hashtags", []))}
    template = Path(os.environ.get("DESCRIPTION_TEMPLATE", "templates/description.txt")).read_text(encoding="utf-8")
    fixed = template
    for key, value in values.items():
        fixed = fixed.replace("{{ " + key + " }}", clean(value))
    # Product lines are appended atomically, preserving the URL and UTF-8 byte limit.
    base_values = {**values, "products": products_text if not accepted else ""}
    text = template
    for key, value in base_values.items():
        text = text.replace("{{ " + key + " }}", clean(value))
    max_bytes = int(config.get("max_bytes", 5000))
    for product in accepted:
        price_label = f"{product['price']:,}円" if product.get('price') is not None else "価格不明"
        line = f"【{product.get('kind', '販売情報')}] {clean(product['name'])}｜{price_label}｜{product_period_label(product, script)}\n{product['url']}\n"
        candidate = text.replace("\n\n■注意事項", "\n" + line + "\n■注意事項")
        if len(candidate.encode()) <= max_bytes:
            text = candidate
        else:
            report["excluded"].append({**product, "reason": "description_byte_limit"})
    if len(text.encode()) > max_bytes:
        raise RuntimeError(f"description exceeds {max_bytes} bytes even without products")
    return title, text, report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="script.json")
    parser.add_argument("--output", default="out/description.txt")
    parser.add_argument("--report", default="out/description_report.json")
    parser.add_argument("--config", default="config/description.yml")
    parser.add_argument("--products-json")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-rakuten", action="store_true", help="Continue without product-level Rakuten stock links")
    args = parser.parse_args()
    script = load_input(args.input)
    config = load_config(args.config)
    products = json.loads(Path(args.products_json).read_text(encoding="utf-8")) if args.products_json else []
    if not products:
        try:
            import psycopg
            with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
                products = db_products(conn, script["period_start"], script["period_end"], script.get("video_type", "weekly"))
        except (KeyError, ImportError):
            raise SystemExit("DATABASE_URL/psycopg is required unless --products-json is supplied")
    rakuten_values = [os.environ.get("RAKUTEN_APPLICATION_ID"), os.environ.get("RAKUTEN_ACCESS_KEY"), os.environ.get("RAKUTEN_AFFILIATE_ID")]
    stock_check_configured = all(rakuten_values) and not args.no_rakuten
    client = RakutenStockClient(*rakuten_values[:2], rakuten_values[2]) if stock_check_configured else None
    if not stock_check_configured:
        print("Rakuten credentials are not configured; product-level links will be omitted", file=sys.stderr)
    checked_at = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="minutes")
    title, text, report = build(script, products, config, client, checked_at, stock_check_configured=stock_check_configured)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(text, encoding="utf-8")
    Path(args.report).write_text(json.dumps({"title": title, **report}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"title": title, "bytes": len(text.encode()), "included": len(report["included"]), "excluded": len(report["excluded"]), "dry_run": args.dry_run}, ensure_ascii=False))


if __name__ == "__main__":
    main()
