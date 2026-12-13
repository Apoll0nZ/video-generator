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
