#!/usr/bin/env bash
set -euo pipefail

: "${S3_BUCKET:?S3_BUCKET is required}"
S3_ASSET_PREFIX="${S3_ASSET_PREFIX:-gundam/video-assets}"
ASSET_DIR="${ASSET_DIR:-assets}"

mkdir -p "$ASSET_DIR"
aws s3 sync "s3://${S3_BUCKET}/${S3_ASSET_PREFIX}/" "$ASSET_DIR/" \
  --exclude '*' \
  --include 'bgm.mp3' \
  --include 'start.mp4' \
  --include 'revival.mp4' \
  --include 'newarrive.mp4' \
  --include 'ending.mp4' \
  --include 'background.jpeg' \
  --include 'thumbnail_bg.png' \
  --only-show-errors
