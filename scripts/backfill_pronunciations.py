"""One-off/batch baseline pronunciation backfill for the Neon products table."""
import json
import os
import re
import urllib.request

import psycopg


def parse_json(content):
    return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.I))


def ask_deepseek(names):
    prompt = (
        "ガンプラ商品名をVOICEVOX用の自然なカタカナ読みへ変換してください。"
        "型番・英字・記号も読み上げ用に変換し、商品名は変更しないでください。"
        "JSON配列だけを返してください。形式は"
        "[{\"surface\":\"元の商品名\",\"pronunciation\":\"読み\"}]です。\n"
        + "\n".join(names)
    )
    payload = {"model": os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"), "temperature": 0,
               "messages": [{"role": "system", "content": "Return valid JSON only."},
                            {"role": "user", "content": prompt}]}
    request = urllib.request.Request(
        os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}",
                 "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.loads(response.read().decode("utf-8"))
    return parse_json(result["choices"][0]["message"]["content"])


def main():
    batch_size = int(os.environ.get("PRONUNCIATION_BATCH_SIZE", "40"))
    total = 0
    with psycopg.connect(os.environ["NEON_DATABASE_URL"]) as conn:
        while True:
            with conn.cursor() as cur:
                cur.execute("SELECT name FROM products WHERE name_kana IS NULL OR name_kana='' "
                            "ORDER BY product_id LIMIT %s", (batch_size,))
                names = [row[0] for row in cur.fetchall()]
            if not names:
                break
            result = ask_deepseek(names)
            updated = 0
            with conn.cursor() as cur:
                for item in result:
                    surface = str(item.get("surface", ""))
                    pronunciation = str(item.get("pronunciation", "")).strip()
                    if surface in names and pronunciation:
                        cur.execute("UPDATE products SET name_kana=%s WHERE name=%s "
                                    "AND (name_kana IS NULL OR name_kana='')",
                                    (pronunciation, surface))
                        updated += cur.rowcount
            conn.commit()
            total += updated
            print(json.dumps({"batch": len(names), "updated": updated, "total": total}, ensure_ascii=False), flush=True)
            if updated == 0:
                raise SystemExit("No readings were updated; stopping to avoid an infinite loop")
    print(json.dumps({"completed": True, "total_updated": total}, ensure_ascii=False))


if __name__ == "__main__":
    main()
