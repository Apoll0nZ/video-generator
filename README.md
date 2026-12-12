# 動画生成

`script.json` を入力に、週間ガンプラ動画・サムネイル・概要欄を生成するプロジェクトです。

仕様の原本は、親ディレクトリの [`../video_spec.md`](../video_spec.md) と、入力見本の [`../script_sample.json`](../script_sample.json) です。

想定コマンド:

```bash
python -m renderer script.json --out out/
```

このディレクトリは独立した Git リポジトリとして管理します。
