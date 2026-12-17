# 商品マスター取り込み

公式BANDAI SPIRITSカタログを商品マスターへ追加する手順です。販売予定(`releases`)は変更しません。

1. Neonで[`catalog_sources.sql`](catalog_sources.sql)を一度実行する。
2. `DATABASE_URL`を設定して `python scripts/import_bandai_catalog.py --max-pages 192` を実行する。
3. AWS認証情報と`S3_BUCKET`を設定して `python scripts/sync_catalog_images.py --limit 500` を繰り返す。

初回確認時は、1ページだけ取得する `--max-pages 1 --dry-run` と、画像処理の `--limit 5 --dry-run` を使えます。再実行しても同じ公式画像は重複登録されません。
