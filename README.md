## ローカル発音辞書補完

発音辞書の一括補完はGitHub Actionsや通常のLambdaには含めず、必要なときだけローカルから実行します。

```bash
cd /Users/zapoll0n/Documents/app/gundam/video-generator
python3 -m pip install 'psycopg[binary]'
export NEON_DATABASE_URL='Neonの接続文字列'
export DEEPSEEK_API_KEY='DeepSeek APIキー'
export DEEPSEEK_MODEL='deepseek-flash'
python3 scripts/backfill_pronunciations.py
```

`products.name_kana` が空の商品だけを40件ずつ補完してNeonへ保存します。既存の読み方は上書きしません。通常の動画生成では保存済みの読み方を優先し、未登録の商品だけLambda内で一時的にAI補完します。

## 固定商品辞書

`data/base_dictionary.csv` は取得元サイトから収集した商品名の固定発音辞書です。GitHub ActionsのVOICEVOX起動後に自動登録され、台本の商品名に適用されます。辞書の更新はローカルで生成したCSVをこのファイルへ置き換えてコミットします。

## YouTube概要欄のdry-run

概要欄はNeonの商品情報と楽天市場商品検索APIの在庫確認から生成します。Actionsには商品データを渡さず、`video_type`、`period_start`、`period_end` だけをdispatchします。

```bash
pip install -r requirements.txt
python scripts/build_description.py --input data/script.json --products-json tests/products.json --dry-run
```

`out/description.txt` と `out/description_report.json` を確認してからuploadを有効化してください。楽天APIの認証情報は `RAKUTEN_APPLICATION_ID`、`RAKUTEN_ACCESS_KEY`、`RAKUTEN_AFFILIATE_ID`、DB接続文字列は `DATABASE_URL` に置き、ログには出力しません。

楽天APIの認証情報が未設定の場合もbuildは継続します。この場合、在庫確認できない商品ごとのリンクは掲載せず、`config/description.yml` の固定アフィリエイトリンクとブログ誘導だけを概要欄へ入れ、`description_report.json` に `stock_check_unconfigured` として記録します。認証情報を設定済みなのにAPIが全件unknownを返した場合は、本物の障害を見逃さないためbuildを停止します。商品ごとのリンクを手動確認で掲載する場合は、別途手動確認済みデータを入力する仕組みにします。

## YouTube upload

先に `youtube_uploads.sql` をNeonで適用してください。GitHub Secretsに `YOUTUBE_CLIENT_ID`、`YOUTUBE_CLIENT_SECRET`、`YOUTUBE_REFRESH_TOKEN`、`DATABASE_URL` を登録し、Repository Variablesの `YOUTUBE_PRIVACY` に `private`（初期推奨）、`unlisted`、または `public` を設定します。

`workflow_dispatch` の `dry_run=false` の場合だけuploadジョブが実行されます。OAuth tokenはファイル保存せず、refresh tokenから実行時にCredentialsを組み立てます。`uploading`状態が残った場合は自動再投稿せず、YouTube Studioを確認してください。
