# 動画生成

`script.json` を入力に、週間ガンプラ動画・サムネイル・概要欄を生成するプロジェクトです。

仕様の原本は、親ディレクトリの [`../video_spec.md`](../video_spec.md) と、入力見本の [`../script_sample.json`](../script_sample.json) です。

想定コマンド:

```bash
python -m renderer script.json --out out/
```

## S3素材

動画素材はGitに置かず、GitHub Actionsの実行時にS3から取得します。既定のS3プレフィックスは
`gundam/video-assets/` です。

```text
s3://BUCKET/gundam/video-assets/
  bgm.mp3
  start.mp4
  revival.mp4
  newarrive.mp4
  ending.mp4
  background.jpeg
```

GitHubリポジトリのSecretsに `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`,
`S3_BUCKET`, `S3_ASSET_PREFIX` を登録し、Actionsを手動実行します。AWSキーはログへ出力せず、動画素材プレフィックスの読み取り権限だけを付与してください。

## 音声

`data/audio/` にナレーション音声を置き、`intro.wav`、`outro.wav`、または各itemの
`audio_file` で指定します。音声の実時間から商品画像の切り替え時間を計算します。

```bash
python -m renderer data/script.json --out out --assets assets --audio data/audio
```

現在のrendererは、台本を検証して `out/render_plan.json` を生成する段階です。S3素材と音声を揃えた後、同じプランをFFmpegの実レンダリングへ接続します。

このディレクトリは独立した Git リポジトリとして管理します。
